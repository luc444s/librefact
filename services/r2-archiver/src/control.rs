use std::sync::{Arc, Mutex};

use axum::{
    extract::State,
    http::StatusCode,
    response::{IntoResponse, Response},
    routing::{get, post},
    Json, Router,
};
use chrono::{DateTime, Utc};
use serde::{Deserialize, Serialize};
use serde_json::json;
use sqlx::PgPool;
use tracing::{error, info};

use crate::backfill::{run_backfill_for_tenant, BackfillSummary};
use crate::s3::S3Client;
use crate::storage::Storage;

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct BackfillStatus {
    pub status: String,
    pub started_at: Option<DateTime<Utc>>,
    pub finished_at: Option<DateTime<Utc>>,
    pub summary: Option<BackfillSummary>,
    pub error_code: Option<String>,
    pub message: Option<String>,
}

impl Default for BackfillStatus {
    fn default() -> Self {
        Self {
            status: "IDLE".to_string(),
            started_at: None,
            finished_at: None,
            summary: None,
            error_code: None,
            message: None,
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct BackfillController {
    state: Arc<Mutex<BackfillStatus>>,
}

impl BackfillController {
    pub fn new() -> Self {
        Self::default()
    }

    fn lock(&self) -> std::sync::MutexGuard<'_, BackfillStatus> {
        self.state
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    pub fn snapshot(&self) -> BackfillStatus {
        self.lock().clone()
    }

    pub fn try_start(&self) -> bool {
        let mut state = self.lock();
        if state.status == "RUNNING" {
            return false;
        }
        *state = BackfillStatus {
            status: "RUNNING".to_string(),
            started_at: Some(Utc::now()),
            finished_at: None,
            summary: None,
            error_code: None,
            message: None,
        };
        true
    }

    pub fn complete(&self, summary: BackfillSummary) {
        let mut state = self.lock();
        state.status = "COMPLETED".to_string();
        state.finished_at = Some(Utc::now());
        state.summary = Some(summary);
        state.error_code = None;
        state.message = None;
    }

    pub fn fail(&self, error_code: impl Into<String>, message: impl Into<String>) {
        let mut state = self.lock();
        state.status = "FAILED".to_string();
        state.finished_at = Some(Utc::now());
        state.summary = None;
        state.error_code = Some(error_code.into());
        state.message = Some(message.into());
    }
}

#[derive(Clone)]
pub struct ControlState {
    pool: PgPool,
    storage: Storage,
    max_attempts: i32,
    store: Arc<S3Client>,
    backfill: BackfillController,
}

impl ControlState {
    pub fn new(
        pool: PgPool,
        storage: Storage,
        max_attempts: i32,
        store: Arc<S3Client>,
    ) -> Self {
        Self {
            pool,
            storage,
            max_attempts,
            store,
            backfill: BackfillController::new(),
        }
    }

    pub fn backfill_controller(&self) -> &BackfillController {
        &self.backfill
    }

    pub fn pool(&self) -> &PgPool {
        &self.pool
    }
}

pub fn routes() -> Router<ControlState> {
    Router::new()
        .route("/admin/check-connection", post(check_connection))
        .route("/admin/backfill", post(start_backfill))
        .route("/admin/backfill/status", get(backfill_status))
}

#[derive(Debug, Deserialize)]
struct BackfillRequest {
    tenant_id: Option<String>,
}

async fn check_connection(State(state): State<ControlState>) -> Response {
    let result = state.store.check_bucket_connection().await;
    info!(
        event = "r2_connection_check",
        ok = result.ok,
        latency_ms = result.latency_ms,
        error_code = result.error_code.as_deref().unwrap_or(""),
        "r2_connection_check"
    );
    (StatusCode::OK, Json(result)).into_response()
}

async fn start_backfill(
    State(state): State<ControlState>,
    Json(payload): Json<BackfillRequest>,
) -> Response {
    let tenant_id = payload
        .tenant_id
        .unwrap_or_default()
        .trim()
        .to_string();
    if tenant_id.is_empty() {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({
                "code": "INVALID_TENANT_ID",
                "message": "tenant_id es obligatorio"
            })),
        )
            .into_response();
    }
    if !state.backfill.try_start() {
        return (
            StatusCode::CONFLICT,
            Json(json!({
                "code": "BACKFILL_IN_PROGRESS",
                "message": "Ya hay un backfill en curso"
            })),
        )
            .into_response();
    }

    info!(
        event = "r2_manual_backfill",
        tenant_id = %tenant_id,
        status = "RUNNING",
        "r2_manual_backfill"
    );

    let pool = state.pool.clone();
    let storage = state.storage.clone();
    let max_attempts = state.max_attempts;
    let controller = state.backfill.clone();
    tokio::spawn(async move {
        match run_backfill_for_tenant(&pool, &storage, max_attempts, Some(&tenant_id)).await {
            Ok(summary) => {
                info!(
                    event = "r2_manual_backfill",
                    tenant_id = %tenant_id,
                    status = "COMPLETED",
                    scanned = summary.scanned,
                    queued = summary.queued,
                    skipped = summary.skipped,
                    "r2_manual_backfill"
                );
                controller.complete(summary);
            }
            Err(_) => {
                error!(
                    event = "r2_manual_backfill",
                    tenant_id = %tenant_id,
                    status = "FAILED",
                    error_code = "BACKFILL_FAILED",
                    "r2_manual_backfill"
                );
                controller.fail("BACKFILL_FAILED", "No se pudo completar el backfill");
            }
        }
    });

    (
        StatusCode::ACCEPTED,
        Json(json!({ "status": "RUNNING" })),
    )
        .into_response()
}

async fn backfill_status(State(state): State<ControlState>) -> Response {
    (StatusCode::OK, Json(state.backfill.snapshot())).into_response()
}
