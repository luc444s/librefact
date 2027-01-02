use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use thiserror::Error;
use tokio::sync::{watch, OwnedSemaphorePermit, Semaphore};
use tokio::task::JoinSet;
use tracing::{error, info, warn};

use crate::backoff::{exponential_delay, gre_processing_delay, with_jitter};
use crate::client::{ExecuteResponse, Outcome, WorkerClient};
use crate::config::Config;
use crate::queue::{FiscalJob, WorkerQueue};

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

struct IdentityLimiter {
    limit: usize,
    semaphores: Mutex<HashMap<String, Arc<Semaphore>>>,
}

impl IdentityLimiter {
    fn new(limit: usize) -> Self {
        Self {
            limit: limit.max(1),
            semaphores: Mutex::new(HashMap::new()),
        }
    }

    async fn acquire(&self, identity: &str) -> OwnedSemaphorePermit {
        let semaphore = {
            let mut map = self
                .semaphores
                .lock()
                .expect("identity limiter mutex poisoned");
            map.entry(identity.to_string())
                .or_insert_with(|| Arc::new(Semaphore::new(self.limit)))
                .clone()
        };
        semaphore
            .acquire_owned()
            .await
            .expect("identity semaphore closed")
    }
}

pub struct Runner {
    config: Config,
    queue: Arc<WorkerQueue>,
    client: WorkerClient,
    limiter: Arc<IdentityLimiter>,
    semaphore: Arc<Semaphore>,
}

impl Runner {
    pub fn new(config: Config, queue: Arc<WorkerQueue>, client: WorkerClient) -> Self {
        let semaphore = Arc::new(Semaphore::new(config.concurrency));
        let limiter = Arc::new(IdentityLimiter::new(config.identity_concurrency));
        Self {
            config,
            queue,
            client,
            limiter,
            semaphore,
        }
    }

    pub async fn run(self, mut shutdown: Shutdown) -> Result<(), WorkerError> {
        info!(
            instance_id = %self.config.instance_id,
            concurrency = self.config.concurrency,
            batch_size = self.config.batch_size,
            lease_seconds = self.config.lease_seconds,
            "sunat_worker_started"
        );

        let mut tasks: JoinSet<()> = JoinSet::new();
        let reaper = tokio::spawn(reaper_loop(
            self.queue.clone(),
            self.config.reaper_interval_seconds,
            shutdown.clone(),
        ));
        let sweeper = tokio::spawn(sweeper_loop(
            self.client.clone(),
            self.config.sweeper_interval_seconds,
            shutdown.clone(),
        ));

        loop {
            while let Some(result) = tasks.try_join_next() {
                if let Err(error) = result {
                    error!(error = %error, "fiscal_job_task_failed");
                }
            }
            if shutdown.is_signaled() {
                break;
            }
            if !self.config.claims_enabled {
                tokio::select! {
                    _ = shutdown.wait() => break,
                    _ = tokio::time::sleep(poll_interval(&self.config)) => {}
                }
                continue;
            }

            let mut permits = Vec::new();
            let wanted = self.config.batch_size.min(self.config.concurrency);
            for _ in 0..wanted {
                match self.semaphore.clone().try_acquire_owned() {
                    Ok(permit) => permits.push(permit),
                    Err(_) => break,
                }
            }
            if permits.is_empty() {
                let permit = tokio::select! {
                    _ = shutdown.wait() => break,
                    permit = self.semaphore.clone().acquire_owned() => {
                        permit.expect("global semaphore closed")
                    }
                };
                permits.push(permit);
            }

            let jobs = match self
                .queue
                .claim(&self.config.instance_id, permits.len() as i64)
                .await
            {
                Ok(jobs) => jobs,
                Err(error) => {
                    error!(error = %error, "fiscal_claim_failed");
                    drop(permits);
                    tokio::select! {
                        _ = shutdown.wait() => break,
                        _ = tokio::time::sleep(poll_interval(&self.config)) => {}
                    }
                    continue;
                }
            };

            if jobs.is_empty() {
                drop(permits);
                tokio::select! {
                    _ = shutdown.wait() => break,
                    _ = tokio::time::sleep(poll_interval(&self.config)) => {}
                }
                continue;
            }

            if shutdown.is_signaled() {
                for job in &jobs {
                    let _ = self
                        .queue
                        .release_claim(&job.id, &self.config.instance_id, "SHUTDOWN")
                        .await;
                }
                drop(permits);
                break;
            }

            for job in jobs {
                let permit = permits.pop().expect("permit reserved for claimed job");
                let queue = self.queue.clone();
                let client = self.client.clone();
                let config = self.config.clone();
                let limiter = self.limiter.clone();
                tasks.spawn(async move {
                    let _permit = permit;
                    if let Err(error) = process_job(queue, client, config, limiter, job).await {
                        error!(error = %error, "fiscal_job_processing_failed");
                    }
                });
            }
            drop(permits);
        }

        info!("sunat_worker_stopping_claims");
        let grace = Duration::from_secs(self.config.shutdown_grace_seconds);
        wait_for_tasks(&mut tasks, grace).await;
        reaper.abort();
        sweeper.abort();
        let _ = reaper.await;
        let _ = sweeper.await;
        info!("sunat_worker_stopped");
        Ok(())
    }
}

async fn wait_for_tasks(tasks: &mut JoinSet<()>, grace: Duration) {
    let deadline = tokio::time::sleep(grace);
    tokio::pin!(deadline);
    loop {
        tokio::select! {
            _ = &mut deadline => {
                warn!(remaining = tasks.len(), "fiscal_jobs_left_for_lease_recovery");
                tasks.abort_all();
                while tasks.join_next().await.is_some() {}
                break;
            }
            result = tasks.join_next() => {
                match result {
                    Some(Ok(())) => {}
                    Some(Err(error)) => error!(error = %error, "fiscal_job_task_failed"),
                    None => break,
                }
            }
        }
    }
}

fn poll_interval(config: &Config) -> Duration {
    Duration::from_millis(config.poll_interval_ms.max(10))
}

fn jittered_delay(base_seconds: u64) -> u64 {
    use rand::SeedableRng;
    let mut rng = rand::rngs::StdRng::from_entropy();
    with_jitter(base_seconds, &mut rng, 0.2)
}

async fn process_job(
    queue: Arc<WorkerQueue>,
    client: WorkerClient,
    config: Config,
    limiter: Arc<IdentityLimiter>,
    job: FiscalJob,
) -> Result<(), WorkerError> {
    let identity = job.identity();
    let _local_permit = limiter.acquire(&identity).await;

    let mut advisory_lock = match queue.try_identity_lock(&identity).await {
        Ok(Some(lock)) => lock,
        Ok(None) => {
            warn!(
                job_id = %job.id,
                tenant_id = %job.tenant_id,
                identity = %identity,
                "fiscal_identity_busy_release_claim"
            );
            let _ = queue
                .release_claim(&job.id, &config.instance_id, "IDENTITY_BUSY")
                .await;
            return Ok(());
        }
        Err(error) => return Err(error.into()),
    };

    let document_id = job
        .payload_json
        .get("document_id")
        .or_else(|| job.payload_json.get("note_id"))
        .and_then(|value| value.as_str())
        .unwrap_or("");
    info!(
        job_id = %job.id,
        document_id = %document_id,
        tenant_id = %job.tenant_id,
        environment = %job.environment,
        job_type = %job.job_type,
        attempt = job.attempt_count,
        correlation_id = ?job.correlation_id,
        instance_id = %config.instance_id,
        "fiscal_job_started"
    );

    let heartbeat = tokio::spawn(heartbeat_loop(
        queue.clone(),
        job.id.clone(),
        config.instance_id.clone(),
        config.heartbeat_seconds,
    ));

    let result = client.execute(&job.id).await;
    heartbeat.abort();
    let _ = heartbeat.await;

    let apply_result = match result {
        Ok(response) => apply_response(&queue, &job, &config, response).await,
        Err(error) if error.is_lease_conflict() => {
            warn!(
                job_id = %job.id,
                tenant_id = %job.tenant_id,
                error = %error,
                "fiscal_job_lease_conflict_wait_for_reaper"
            );
            Ok(())
        }
        Err(error) => {
            let delay = jittered_delay(exponential_delay(
                job.attempt_count,
                config.max_backoff_seconds,
            ));
            warn!(
                job_id = %job.id,
                tenant_id = %job.tenant_id,
                error = %error,
                retry_after_seconds = delay,
                "fiscal_executor_unavailable"
            );
            let _ = queue
                .retry(
                    &job.id,
                    &config.instance_id,
                    delay,
                    "FISCAL_EXECUTOR_UNAVAILABLE",
                    Some(&error.to_string()),
                )
                .await;
            Ok(())
        }
    };

    if let Err(error) = advisory_lock.release().await {
        error!(error = %error, job_id = %job.id, "advisory_lock_release_failed");
    }
    info!(
        job_id = %job.id,
        tenant_id = %job.tenant_id,
        instance_id = %config.instance_id,
        "fiscal_job_finished"
    );
    apply_result
}

async fn apply_response(
    queue: &WorkerQueue,
    job: &FiscalJob,
    config: &Config,
    response: ExecuteResponse,
) -> Result<(), WorkerError> {
    if response.job_id != job.id {
        let _ = queue
            .manual_review(
                &job.id,
                &config.instance_id,
                "JOB_ID_MISMATCH",
                Some("El executor respondio por otro job."),
            )
            .await?;
        return Ok(());
    }

    let reason = response.reason_code.as_deref();
    match response.outcome {
        Outcome::Completed => {
            queue.complete(&job.id, &config.instance_id, reason).await?;
        }
        Outcome::ManualReview => {
            queue
                .manual_review(
                    &job.id,
                    &config.instance_id,
                    reason.unwrap_or("MANUAL_REVIEW"),
                    None,
                )
                .await?;
        }
        Outcome::Cancelled => {
            queue
                .cancel(&job.id, &config.instance_id, reason.unwrap_or("CANCELLED"))
                .await?;
        }
        Outcome::Retry => {
            let delay = match response.retry_after_seconds {
                Some(seconds) => seconds.min(config.max_backoff_seconds).max(1),
                None if reason == Some("SUNAT_PROCESSING") => {
                    gre_processing_delay(job.attempt_count, config.max_backoff_seconds)
                }
                None => jittered_delay(exponential_delay(
                    job.attempt_count,
                    config.max_backoff_seconds,
                )),
            };
            let status = queue
                .retry(
                    &job.id,
                    &config.instance_id,
                    delay,
                    reason.unwrap_or("RETRY"),
                    None,
                )
                .await?;
            if status.as_deref() == Some("MANUAL_REVIEW") {
                warn!(
                    job_id = %job.id,
                    tenant_id = %job.tenant_id,
                    reason_code = reason.unwrap_or("RETRY"),
                    "fiscal_job_exhausted_moved_to_manual_review"
                );
            }
        }
    }
    Ok(())
}

async fn heartbeat_loop(
    queue: Arc<WorkerQueue>,
    job_id: String,
    instance_id: String,
    interval_seconds: u64,
) {
    let interval = Duration::from_secs(interval_seconds.max(1));
    loop {
        tokio::time::sleep(interval).await;
        match queue.heartbeat(&job_id, &instance_id).await {
            Ok(true) => {}
            Ok(false) => {
                warn!(
                    job_id = %job_id,
                    instance_id = %instance_id,
                    "fiscal_lease_heartbeat_lost"
                );
                break;
            }
            Err(error) => {
                warn!(
                    job_id = %job_id,
                    instance_id = %instance_id,
                    error = %error,
                    "fiscal_lease_heartbeat_failed"
                );
            }
        }
    }
}

async fn reaper_loop(queue: Arc<WorkerQueue>, interval_seconds: u64, mut shutdown: Shutdown) {
    let mut interval = tokio::time::interval(Duration::from_secs(interval_seconds.max(1)));
    interval.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
    loop {
        tokio::select! {
            _ = shutdown.wait() => break,
            _ = interval.tick() => {
                match queue.recover_expired_leases(100).await {
                    Ok(0) => {}
                    Ok(count) => warn!(count, "fiscal_leases_recovered"),
                    Err(error) => error!(error = %error, "fiscal_lease_recovery_failed"),
                }
            }
        }
    }
}

async fn sweeper_loop(client: WorkerClient, interval_seconds: u64, mut shutdown: Shutdown) {
    let mut interval = tokio::time::interval(Duration::from_secs(interval_seconds.max(1)));
    interval.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
    loop {
        tokio::select! {
            _ = shutdown.wait() => break,
            _ = interval.tick() => {
                sweeper_tick(&client).await;
            }
        }
    }
}

async fn sweeper_tick(client: &WorkerClient) {
    match client.sweep().await {
        Ok(response) if response.enqueued > 0 => {
            info!(enqueued = response.enqueued, "gre_sweeper_enqueued_jobs");
        }
        Ok(_) => {}
        Err(error) => warn!(error = %error, "gre_sweeper_failed"),
    }
    match client.retry_pre_transport().await {
        Ok(response) => {
            if response.retried > 0 || response.failed > 0 {
                info!(
                    retried = response.retried,
                    failed = response.failed,
                    "fiscal_pretransport_retried"
                );
            }
        }
        Err(error) => warn!(error = %error, "fiscal_pretransport_retry_failed"),
    }
}

pub async fn wait_for_shutdown_signal() {
    #[cfg(unix)]
    {
        let mut terminate =
            match tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()) {
                Ok(signal) => signal,
                Err(error) => {
                    warn!(error = %error, "sigterm_listener_unavailable");
                    let _ = tokio::signal::ctrl_c().await;
                    return;
                }
            };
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

#[cfg(test)]
mod tests {
    use super::*;
    use rand::rngs::StdRng;
    use rand::SeedableRng;

    #[tokio::test]
    async fn shutdown_wait_is_deterministic() {
        let (mut shutdown, handle) = Shutdown::new();
        assert!(!shutdown.is_signaled());
        handle.trigger();
        assert!(shutdown.is_signaled());
        tokio::time::timeout(Duration::from_millis(50), shutdown.wait())
            .await
            .expect("shutdown wait must resolve immediately");
    }

    #[tokio::test]
    async fn shutdown_grace_aborts_remaining_tasks() {
        let mut tasks = JoinSet::new();
        tasks.spawn(async {
            tokio::time::sleep(Duration::from_secs(30)).await;
        });
        let started = std::time::Instant::now();
        wait_for_tasks(&mut tasks, Duration::from_millis(50)).await;
        assert!(started.elapsed() < Duration::from_secs(2));
        assert!(tasks.is_empty());
    }

    #[test]
    fn transient_backoff_has_jitter_inside_cap() {
        let mut rng = StdRng::seed_from_u64(7);
        let delay = with_jitter(exponential_delay(3, 60), &mut rng, 0.2);
        assert!((16..=24).contains(&delay));
    }

    #[tokio::test]
    async fn sweeper_tick_calls_pretransport_after_sweep_and_tolerates_http_error() {
        use std::io::{Read, Write};
        use std::net::TcpListener;

        let listener = TcpListener::bind("127.0.0.1:0").expect("bind mock api");
        let address = listener.local_addr().expect("mock api address");
        let server = std::thread::spawn(move || {
            let mut requests = Vec::new();
            for response in [
                (200, r#"{"enqueued":0}"#),
                (503, r#"{"detail":{"code":"FISCAL_WORKER_TOKEN_NOT_CONFIGURED"}}"#),
            ] {
                let (mut stream, _) = listener.accept().expect("accept request");
                let mut buffer = [0u8; 4096];
                let read = stream.read(&mut buffer).unwrap_or(0);
                requests.push(String::from_utf8_lossy(&buffer[..read]).to_string());
                let body = response.1;
                write!(
                    stream,
                    "HTTP/1.1 {} Test\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                    response.0,
                    body.len(),
                    body
                )
                .expect("write mock response");
            }
            requests
        });

        let client = WorkerClient::new(
            &format!("http://{address}"),
            "worker-secret",
            "instance-1",
            Duration::from_secs(2),
        )
        .expect("worker client");
        sweeper_tick(&client).await;

        let requests = server.join().expect("mock server thread");
        assert_eq!(requests.len(), 2);
        assert!(requests[0].starts_with("POST /internal/fiscal-jobs/sweep "));
        assert!(requests[1].starts_with("POST /internal/fiscal-jobs/retry-pre-transport "));
        assert!(requests
            .iter()
            .all(|request| request
                .to_lowercase()
                .contains("x-fiscal-worker-token: worker-secret")));
    }
}
