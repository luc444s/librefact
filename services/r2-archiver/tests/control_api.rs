use std::sync::Arc;

use axum::{http::StatusCode, routing::{get, head}, Router};
use r2_archiver::control::{self, ControlState};
use r2_archiver::s3::S3Client;
use r2_archiver::storage::Storage;
use sqlx::postgres::PgPoolOptions;
use tokio::net::TcpListener;

async fn spawn_router(app: Router) -> String {
    let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = listener.local_addr().unwrap();
    tokio::spawn(async move {
        axum::serve(listener, app).await.unwrap();
    });
    format!("http://{address}")
}

fn lazy_pool() -> sqlx::PgPool {
    PgPoolOptions::new()
        .max_connections(1)
        .connect_lazy("postgres://postgres:postgres@127.0.0.1:1/postgres")
        .unwrap()
}

fn control_router(r2_base_url: String) -> Router {
    let store = Arc::new(
        S3Client::new(&r2_base_url, "test-bucket", "auto", "access-key", "secret-key").unwrap(),
    );
    let storage = Storage::new(std::env::temp_dir().join("r2-control-test"));
    let state = ControlState::new(lazy_pool(), storage, 8, store);
    Router::new()
        .route("/live", get(|| async { StatusCode::OK }))
        .merge(control::routes())
        .with_state(state)
}

#[tokio::test]
async fn check_connection_reports_success_and_sanitized_failures() {
    for (status, expected_code) in [
        (StatusCode::OK, None),
        (StatusCode::UNAUTHORIZED, Some("R2_UNAUTHORIZED")),
        (StatusCode::NOT_FOUND, Some("R2_NOT_FOUND")),
        (StatusCode::INTERNAL_SERVER_ERROR, Some("R2_HTTP_500")),
    ] {
        let r2_url = spawn_router(
            Router::new().route(
                "/{bucket}",
                head(move || async move { status }),
            ),
        )
        .await;
        let control_url = spawn_router(control_router(r2_url.clone())).await;
        let response = reqwest::Client::new()
            .post(format!("{control_url}/admin/check-connection"))
            .send()
            .await
            .unwrap();
        assert_eq!(response.status(), StatusCode::OK);
        let text = response.text().await.unwrap();
        let body: serde_json::Value = serde_json::from_str(&text).unwrap();
        assert_eq!(body["ok"].as_bool(), Some(expected_code.is_none()));
        assert_eq!(body["error_code"].as_str(), expected_code);
        if let Some(code) = expected_code {
            assert_eq!(body["latency_ms"], serde_json::Value::Null);
            assert_eq!(code, body["error_code"].as_str().unwrap());
        } else {
            assert!(body["latency_ms"].is_number());
        }
        for sensitive in ["access-key", "secret-key", "test-bucket", &r2_url] {
            assert!(!text.contains(sensitive), "response leaked sensitive value");
        }
    }
}

#[tokio::test]
async fn control_backfill_validates_tenant_and_reports_idle_status() {
    let control_url = spawn_router(control_router("http://127.0.0.1:1".to_string())).await;
    let client = reqwest::Client::new();

    let live = client
        .get(format!("{control_url}/live"))
        .send()
        .await
        .unwrap();
    assert_eq!(live.status(), StatusCode::OK);

    let status_response = client
        .get(format!("{control_url}/admin/backfill/status"))
        .send()
        .await
        .unwrap();
    assert_eq!(status_response.status(), StatusCode::OK);
    let status: serde_json::Value =
        serde_json::from_str(&status_response.text().await.unwrap()).unwrap();
    assert_eq!(status["status"], "IDLE");
    assert!(status["summary"].is_null());

    let invalid = client
        .post(format!("{control_url}/admin/backfill"))
        .header("content-type", "application/json")
        .body(r#"{"tenant_id":"   "}"#)
        .send()
        .await
        .unwrap();
    assert_eq!(invalid.status(), StatusCode::BAD_REQUEST);
    let invalid_body: serde_json::Value =
        serde_json::from_str(&invalid.text().await.unwrap()).unwrap();
    assert_eq!(invalid_body["code"], "INVALID_TENANT_ID");

    let missing = client
        .post(format!("{control_url}/admin/backfill"))
        .header("content-type", "application/json")
        .body(r#"{}"#)
        .send()
        .await
        .unwrap();
    assert_eq!(missing.status(), StatusCode::BAD_REQUEST);
}
