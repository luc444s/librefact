use std::process::ExitCode;

use sunat_worker::client::WorkerClient;
use sunat_worker::config::{Config, ConfigError};
use sunat_worker::queue::{self, WorkerQueue};
use sunat_worker::runner::{wait_for_shutdown_signal, Runner, Shutdown};
use thiserror::Error;
use tracing::{error, info};
use tracing_subscriber::EnvFilter;

#[derive(Debug, Error)]
enum StartupError {
    #[error("{0}")]
    Config(#[from] ConfigError),
    #[error("no se pudo conectar a PostgreSQL: {0}")]
    Database(#[from] sqlx::Error),
    #[error("no se pudo construir el cliente HTTP: {0}")]
    Http(#[from] reqwest::Error),
    #[error("{0}")]
    Worker(#[from] sunat_worker::runner::WorkerError),
}

#[tokio::main]
async fn main() -> ExitCode {
    init_tracing();
    match run().await {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            error!(error = %error, "sunat_worker_failed");
            ExitCode::FAILURE
        }
    }
}

async fn run() -> Result<(), StartupError> {
    let config = Config::from_env()?;
    config.validate()?;
    let pool = queue::connect(&config.normalized_database_url(), config.database_pool_size).await?;
    let queue = WorkerQueue::new(pool, config.lease_seconds);
    let health_pool = queue.pool().clone();
    let health_bind = config.health_bind.clone();
    tokio::spawn(async move {
        if let Err(error) = sunat_worker::health::serve(health_pool, &health_bind).await {
            error!(error = %error, "sunat_worker_health_server_failed");
        }
    });
    let client = WorkerClient::new(
        &config.api_base_url,
        &config.worker_token,
        &config.instance_id,
        std::time::Duration::from_secs(config.http_timeout_seconds.max(1)),
    )?;
    let (shutdown, handle) = Shutdown::new();
    tokio::spawn(async move {
        wait_for_shutdown_signal().await;
        info!("sunat_worker_signal_received");
        handle.trigger();
    });

    let runner = Runner::new(config, std::sync::Arc::new(queue), client);
    runner.run(shutdown).await?;
    Ok(())
}

fn init_tracing() {
    let filter =
        EnvFilter::try_from_default_env().unwrap_or_else(|_| EnvFilter::new("sunat_worker=info"));
    tracing_subscriber::fmt()
        .with_env_filter(filter)
        .json()
        .init();
}
