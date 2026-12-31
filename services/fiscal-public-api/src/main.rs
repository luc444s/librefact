use std::process::ExitCode;
use std::sync::Arc;
use std::time::Duration;

use fiscal_public_api::config::{Config, ConfigError};
use fiscal_public_api::recaptcha::HttpRecaptchaVerifier;
use fiscal_public_api::repository::PostgresSearchRepository;
use fiscal_public_api::router::{build_router, AppState};
use sqlx::postgres::PgPoolOptions;
use thiserror::Error;
use tokio::net::TcpListener;
use tracing::{error, info};
use tracing_subscriber::EnvFilter;

#[derive(Debug, Error)]
enum StartupError {
    #[error("{0}")]
    Config(#[from] ConfigError),
    #[error("no se pudo configurar el pool de PostgreSQL")]
    Database,
    #[error("no se pudo configurar el verificador reCAPTCHA")]
    Recaptcha,
    #[error("no se pudo enlazar la direccion de escucha")]
    Bind(#[from] std::io::Error),
}

#[tokio::main]
async fn main() -> ExitCode {
    init_tracing();
    match run().await {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            error!(error = %error, "fiscal_public_api_failed");
            ExitCode::FAILURE
        }
    }
}

async fn run() -> Result<(), StartupError> {
    let config = Config::from_env()?;
    let pool = PgPoolOptions::new()
        .max_connections(5)
        .acquire_timeout(Duration::from_secs(3))
        .connect_lazy(&config.normalized_database_url())
        .map_err(|_| StartupError::Database)?;
    let repo = Arc::new(PostgresSearchRepository::new(pool));
    let recaptcha = Arc::new(
        HttpRecaptchaVerifier::new(
            config.recaptcha_secret_key.clone(),
            config.recaptcha_min_score,
        )
        .map_err(|_| StartupError::Recaptcha)?,
    );
    let state = AppState::new(
        repo,
        recaptcha,
        config.recaptcha_site_key.clone(),
        config.public_base_url.clone(),
    );
    let app = build_router(state);

    let listener = TcpListener::bind(&config.bind).await?;
    info!(bind = %config.bind, "fiscal_public_api_listening");
    axum::serve(listener, app)
        .with_graceful_shutdown(wait_for_shutdown_signal())
        .await?;
    Ok(())
}

async fn wait_for_shutdown_signal() {
    let ctrl_c = async {
        let _ = tokio::signal::ctrl_c().await;
    };
    #[cfg(unix)]
    let terminate = async {
        if let Ok(mut signal) =
            tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
        {
            signal.recv().await;
        }
    };
    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();
    tokio::select! {
        _ = ctrl_c => {}
        _ = terminate => {}
    }
}

fn init_tracing() {
    let filter = EnvFilter::try_from_default_env()
        .unwrap_or_else(|_| EnvFilter::new("fiscal_public_api=info"));
    tracing_subscriber::fmt()
        .with_env_filter(filter)
        .json()
        .init();
}
