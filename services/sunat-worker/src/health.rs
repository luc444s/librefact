use axum::{extract::State, http::StatusCode, response::IntoResponse, routing::get, Router};
use sqlx::PgPool;

#[derive(Clone)]
struct HealthState {
    pool: PgPool,
}

pub async fn serve(pool: PgPool, bind: &str) -> Result<(), std::io::Error> {
    let app = Router::new()
        .route("/live", get(|| async { StatusCode::OK }))
        .route("/ready", get(ready))
        .route("/metrics", get(metrics))
        .with_state(HealthState { pool });
    let listener = tokio::net::TcpListener::bind(bind).await?;
    axum::serve(listener, app).await
}

async fn ready(State(state): State<HealthState>) -> impl IntoResponse {
    match sqlx::query_scalar::<_, i32>("SELECT 1 FROM fiscal_jobs LIMIT 1")
        .fetch_optional(&state.pool)
        .await
    {
        Ok(_) => (StatusCode::OK, "ready"),
        Err(_) => (StatusCode::SERVICE_UNAVAILABLE, "database unavailable"),
    }
}

async fn metrics(State(state): State<HealthState>) -> impl IntoResponse {
    let rows = sqlx::query_as::<_, (String, String, String, i64)>("SELECT job_type, status, environment, count(*) FROM fiscal_jobs GROUP BY job_type, status, environment").fetch_all(&state.pool).await;
    match rows {
        Ok(rows) => {
            let mut output = String::from("# HELP sunat_worker_jobs Fiscal jobs by safe dimensions\n# TYPE sunat_worker_jobs gauge\n");
            for (kind, status, environment, count) in rows {
                output.push_str(&format!("sunat_worker_jobs{{job_type=\"{kind}\",status=\"{status}\",environment=\"{environment}\"}} {count}\n"));
            }
            output.push_str(&format!(
                "sunat_worker_sqlx_pool_size {}\nsunat_worker_sqlx_pool_idle {}\n",
                state.pool.size(),
                state.pool.num_idle()
            ));
            (StatusCode::OK, output)
        }
        Err(_) => (
            StatusCode::SERVICE_UNAVAILABLE,
            "metrics unavailable\n".to_string(),
        ),
    }
}
