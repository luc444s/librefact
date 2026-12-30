use std::sync::Arc;
use std::time::Duration;

use thiserror::Error;
use tokio::sync::{watch, Semaphore};
use tokio::task::JoinSet;
use tracing::{error, info, warn};

use crate::backoff::retry_delay_seconds;
use crate::config::Config;
use crate::model::{ArchiveRow, ArchivedInfo};
use crate::pipeline::{process_artifact_async, FailureKind, ProcessingFailure};
use crate::queue::ArchiveQueue;
use crate::s3::ObjectStore;
use crate::storage::Storage;

#[derive(Debug, Error)]
pub enum WorkerError {
    #[error("error de base de datos: {0}")]
    Database(#[from] sqlx::Error),
    #[error("error de runtime: {0}")]
    Join(#[from] tokio::task::JoinError),
}

#[derive(Clone)]
pub struct Shutdown {
    receiver: watch::Receiver<bool>,
}

pub struct ShutdownHandle {
    sender: watch::Sender<bool>,
}

impl Shutdown {
    pub fn new() -> (Self, ShutdownHandle) {
        let (sender, receiver) = watch::channel(false);
        (Self { receiver }, ShutdownHandle { sender })
    }

    pub fn is_signaled(&self) -> bool {
        *self.receiver.borrow()
    }

    pub async fn wait(&mut self) {
        if self.is_signaled() {
            return;
        }
        while self.receiver.changed().await.is_ok() {
            if self.is_signaled() {
                return;
            }
        }
    }
}

impl ShutdownHandle {
    pub fn trigger(&self) {
        let _ = self.sender.send(true);
    }
}

pub struct ArchiveWorker {
    config: Config,
    queue: Arc<ArchiveQueue>,
    store: Arc<dyn ObjectStore>,
    storage: Storage,
    worker_id: String,
    semaphore: Arc<Semaphore>,
}

impl ArchiveWorker {
    pub fn new(
        config: Config,
        queue: Arc<ArchiveQueue>,
        store: Arc<dyn ObjectStore>,
        storage: Storage,
        worker_id: String,
    ) -> Self {
        let semaphore = Arc::new(Semaphore::new(config.concurrency.max(1)));
        Self {
            config,
            queue,
            store,
            storage,
            worker_id,
            semaphore,
        }
    }

    pub async fn run(self, mut shutdown: Shutdown) -> Result<(), WorkerError> {
        info!(
            worker_id = %self.worker_id,
            concurrency = self.config.concurrency,
            lease_seconds = self.config.lease_seconds,
            poll_interval_ms = self.config.poll_interval_ms,
            max_attempts = self.config.max_attempts,
            "r2_archiver_started"
        );
        let mut tasks: JoinSet<()> = JoinSet::new();
        loop {
            while let Some(result) = tasks.try_join_next() {
                if let Err(error) = result {
                    error!(error = %error, "r2_archiver_task_failed");
                }
            }
            if shutdown.is_signaled() {
                break;
            }
            if let Err(error) = self.queue.recover_expired_leases(50).await {
                warn!(error = %error, "r2_archiver_reaper_failed");
            }
            let available = self.semaphore.available_permits();
            if available == 0 {
                tokio::select! {
                    _ = shutdown.wait() => break,
                    _ = tokio::time::sleep(poll_duration(&self.config)) => {}
                }
                continue;
            }
            let rows = match self.queue.claim(&self.worker_id, available as i64).await {
                Ok(rows) => rows,
                Err(error) => {
                    warn!(error = %error, "r2_archiver_claim_failed");
                    tokio::select! {
                        _ = shutdown.wait() => break,
                        _ = tokio::time::sleep(poll_duration(&self.config)) => {}
                    }
                    continue;
                }
            };
            if rows.is_empty() {
                tokio::select! {
                    _ = shutdown.wait() => break,
                    _ = tokio::time::sleep(poll_duration(&self.config)) => {}
                }
                continue;
            }
            for row in rows {
                let permit = self
                    .semaphore
                    .clone()
                    .acquire_owned()
                    .await
                    .expect("semaphore closed");
                let queue = self.queue.clone();
                let store = self.store.clone();
                let storage = self.storage.clone();
                let config = self.config.clone();
                let worker_id = self.worker_id.clone();
                tasks.spawn(async move {
                    let _permit = permit;
                    process_row(queue, store, storage, config, worker_id, row).await;
                });
            }
        }
        while let Some(result) = tasks.join_next().await {
            if let Err(error) = result {
                error!(error = %error, "r2_archiver_task_failed");
            }
        }
        info!(worker_id = %self.worker_id, "r2_archiver_stopped");
        Ok(())
    }
}

fn poll_duration(config: &Config) -> Duration {
    Duration::from_millis(config.poll_interval_ms.max(1))
}

async fn process_row(
    queue: Arc<ArchiveQueue>,
    store: Arc<dyn ObjectStore>,
    storage: Storage,
    config: Config,
    worker_id: String,
    row: ArchiveRow,
) {
    let heartbeat_interval = Duration::from_secs(((config.lease_seconds / 3).max(1)) as u64);
    let heartbeat_queue = queue.clone();
    let heartbeat_id = row.id.clone();
    let heartbeat_worker = worker_id.clone();
    let heartbeat = tokio::spawn(async move {
        loop {
            tokio::time::sleep(heartbeat_interval).await;
            match heartbeat_queue.heartbeat(&heartbeat_id, &heartbeat_worker).await {
                Ok(true) => {}
                Ok(false) => break,
                Err(_) => break,
            }
        }
    });

    let outcome = match queue.tenant_slug(&row.tenant_id).await {
        Ok(Some(slug)) => {
            process_artifact_async(&storage, &config, &row, &slug, store.as_ref()).await
        }
        Ok(None) => Err(ProcessingFailure::permanent(
            "TENANT_NOT_FOUND",
            "tenant no encontrado",
        )),
        Err(_) => Err(ProcessingFailure::transient(
            "DATABASE_ERROR",
            "no se pudo resolver el tenant",
        )),
    };
    heartbeat.abort();

    match outcome {
        Ok(info) => match queue.mark_archived(&row.id, &worker_id, &info).await {
            Ok(true) => log_archived(&row, &info),
            Ok(false) => warn!(
                archive_id = %row.id,
                tenant_id = %row.tenant_id,
                issuer_ruc = %row.issuer_ruc,
                artifact_kind = %row.artifact_kind,
                object_key = %info.object_key,
                status = "LEASE_LOST",
                "r2_archived_update_skipped"
            ),
            Err(error) => error!(
                archive_id = %row.id,
                error = %error,
                "r2_archived_persist_failed"
            ),
        },
        Err(failure) => handle_failure(&queue, &worker_id, &row, failure).await,
    }
}

async fn handle_failure(
    queue: &ArchiveQueue,
    worker_id: &str,
    row: &ArchiveRow,
    failure: ProcessingFailure,
) {
    match failure.kind {
        FailureKind::Permanent => {
            let _ = queue
                .mark_permanent_failure(&row.id, worker_id, failure.code, &failure.message)
                .await;
            warn!(
                archive_id = %row.id,
                tenant_id = %row.tenant_id,
                issuer_ruc = %row.issuer_ruc,
                artifact_kind = %row.artifact_kind,
                object_key = %row.object_key.clone().unwrap_or_default(),
                status = "FAILED",
                error_code = failure.code,
                error_message = %failure.message,
                "r2_archiver_failed"
            );
        }
        FailureKind::Transient => {
            let delay = retry_delay_seconds(row.attempt_count);
            match queue
                .mark_retry(row, worker_id, failure.code, &failure.message, delay)
                .await
            {
                Ok(Some(status)) => warn!(
                    archive_id = %row.id,
                    tenant_id = %row.tenant_id,
                    issuer_ruc = %row.issuer_ruc,
                    artifact_kind = %row.artifact_kind,
                    object_key = %row.object_key.clone().unwrap_or_default(),
                    status = %status,
                    error_code = failure.code,
                    retry_delay_seconds = delay,
                    "r2_archiver_retry_scheduled"
                ),
                Ok(None) => warn!(
                    archive_id = %row.id,
                    status = "LEASE_LOST",
                    "r2_archiver_retry_skipped"
                ),
                Err(error) => error!(
                    archive_id = %row.id,
                    error = %error,
                    "r2_archiver_retry_persist_failed"
                ),
            }
        }
    }
}

fn log_archived(row: &ArchiveRow, info: &ArchivedInfo) {
    info!(
        archive_id = %row.id,
        tenant_id = %row.tenant_id,
        issuer_ruc = %row.issuer_ruc,
        artifact_kind = %row.artifact_kind,
        object_key = %info.object_key,
        status = "ARCHIVED",
        archived_size = info.archived_size,
        "r2_archiver_archived"
    );
}

pub async fn wait_for_shutdown_signal() {
    #[cfg(unix)]
    {
        let mut terminate =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
                .expect("signal handler registration");
        tokio::select! {
            _ = tokio::signal::ctrl_c() => {}
            _ = terminate.recv() => {}
        }
    }
    #[cfg(not(unix))]
    {
        let _ = tokio::signal::ctrl_c().await;
    }
}
