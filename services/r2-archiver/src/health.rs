use axum::{extract::State, http::StatusCode, response::IntoResponse, routing::get, Router};
use sqlx::PgPool;

use crate::control::{self, ControlState};

#[derive(Clone)]
struct HealthState {
    pool: PgPool,
}

pub async fn serve(pool: PgPool, bind: &str) -> Result<(), std::io::Error> {
    let app = Router::new()
        .route("/live", get(|| async { StatusCode::OK }))
        .route("/ready", get(ready))
        .with_state(HealthState { pool });
    let listener = tokio::net::TcpListener::bind(bind).await?;
    axum::serve(listener, app).await
}

pub async fn serve_with_control(
    bind: &str,
    control_state: ControlState,
) -> Result<(), std::io::Error> {
    let app = Router::new()
        .route("/live", get(|| async { StatusCode::OK }))
        .route("/ready", get(ready_with_control))
        .merge(control::routes())
        .with_state(control_state);
    let listener = tokio::net::TcpListener::bind(bind).await?;
    axum::serve(listener, app).await
}

async fn ready(State(state): State<HealthState>) -> impl IntoResponse {
    readiness(&state.pool).await
}

async fn ready_with_control(State(state): State<ControlState>) -> impl IntoResponse {
    readiness(state.pool()).await
}

async fn readiness(pool: &PgPool) -> (StatusCode, &'static str) {
    match sqlx::query_scalar::<_, i32>("SELECT 1")
        .fetch_one(pool)
        .await
    {
        Ok(_) => (StatusCode::OK, "ready"),
        Err(_) => (StatusCode::SERVICE_UNAVAILABLE, "database unavailable"),
    }
}
