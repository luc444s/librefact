use std::process::ExitCode;
use std::sync::Arc;

use r2_archiver::backfill::run_backfill;
use r2_archiver::config::{Config, ConfigError};
use r2_archiver::control::ControlState;
use r2_archiver::health;
use r2_archiver::queue::{self, ArchiveQueue};
use r2_archiver::s3::S3Client;
use r2_archiver::storage::Storage;
use r2_archiver::worker::{wait_for_shutdown_signal, ArchiveWorker, Shutdown};
use thiserror::Error;
use tracing::{error, info};
use tracing_subscriber::EnvFilter;

#[derive(Debug, Error)]
enum StartupError {
    #[error("{0}")]
    Config(#[from] ConfigError),
    #[error("no se pudo conectar a PostgreSQL: {0}")]
    Database(#[from] sqlx::Error),
    #[error("no se pudo construir el cliente S3: {0}")]
    Store(#[from] r2_archiver::s3::StoreError),
    #[error("{0}")]
    Worker(#[from] r2_archiver::worker::WorkerError),
}

#[tokio::main]
async fn main() -> ExitCode {
    init_tracing();
    match run().await {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            error!(error = %error, "r2_archiver_failed");
            ExitCode::FAILURE
        }
    }
}

async fn run() -> Result<(), StartupError> {
    let config = Config::from_env()?;
    config.validate()?;
    if !config.enabled {
        info!(event = "r2_archiver_disabled", "r2_archiver_disabled");
        return Ok(());
    }

    let backfill_mode = std::env::args().skip(1).any(|arg| arg == "backfill");
    let pool = queue::connect(&config.normalized_database_url(), 8).await?;
    let storage_root = std::env::var("LIBREFACT_R2_STORAGE_ROOT")
        .ok()
        .filter(|value| !value.trim().is_empty())
        .unwrap_or_else(|| ".".to_string());
    let storage = Storage::new(storage_root);

    if backfill_mode {
        let summary = run_backfill(&pool, &storage, config.max_attempts).await?;
        info!(
            scanned = summary.scanned,
            queued = summary.queued,
            skipped = summary.skipped,
            "r2_backfill_completed"
        );
        return Ok(());
    }

    let store = Arc::new(S3Client::new(
        &config.endpoint,
        &config.bucket,
        &config.region,
        &config.access_key_id,
        &config.secret_access_key,
    )?);
    let health_bind = config.health_bind.clone();
    let control_state = ControlState::new(
        pool.clone(),
        storage.clone(),
        config.max_attempts,
        store.clone(),
    );
    let health_task = tokio::spawn(async move {
        if let Err(error) = health::serve_with_control(&health_bind, control_state).await {
            error!(error = %error, "r2_archiver_health_server_failed");
        }
    });

    let queue = Arc::new(ArchiveQueue::new(pool, config.lease_seconds));
    let worker_id = format!(
        "{}-{}-{}",
        std::env::var("HOSTNAME").unwrap_or_else(|_| "r2-archiver".to_string()),
        std::process::id(),
        uuid::Uuid::new_v4()
    );
    let worker = ArchiveWorker::new(config, queue, store, storage, worker_id);
    let (shutdown, handle) = Shutdown::new();
    tokio::spawn(async move {
        wait_for_shutdown_signal().await;
        info!("r2_archiver_signal_received");
        handle.trigger();
    });
    let result = worker.run(shutdown).await;
    health_task.abort();
    result?;
    Ok(())
}

fn init_tracing() {
    let filter = EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| EnvFilter::new("r2_archiver=info"));
    tracing_subscriber::fmt()
        .with_env_filter(filter)
        .json()
        .init();
}
