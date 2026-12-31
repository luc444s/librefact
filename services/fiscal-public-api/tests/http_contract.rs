use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Arc;

use async_trait::async_trait;
use axum::Router;
use fiscal_public_api::model::{
    RecaptchaDecision, RecaptchaError, RecaptchaVerifier, RepoError, SearchQuery, SearchRepository,
    SearchResult,
};
use fiscal_public_api::router::{build_router, AppState};
use reqwest::{Client, StatusCode};
use tokio::net::TcpListener;

const BASE: &str = "https://fiscal.systutor.com";
const SITE_KEY: &str = "test-recaptcha-site-key";
const PDF_TOKEN: &str = "7f2c9a4e81b63d205ac894f16e7b302d";
const XML_TOKEN: &str = "8f2c9a4e81b63d205ac894f16e7b302e";
const CDR_TOKEN: &str = "9f2c9a4e81b63d205ac894f16e7b302f";

#[derive(Clone)]
enum Mode {
    Found(SearchResult),
    NotFound,
    Error,
}

#[derive(Clone)]
enum RecaptchaMode {
    Allowed,
    Rejected,
    Error,
}

struct FakeRepo {
    mode: Mode,
    calls: Arc<AtomicUsize>,
    ping_ok: bool,
}

#[async_trait]
impl SearchRepository for FakeRepo {
    async fn search(&self, _query: &SearchQuery) -> Result<Option<SearchResult>, RepoError> {
        self.calls.fetch_add(1, Ordering::SeqCst);
        match &self.mode {
            Mode::Found(result) => Ok(Some(result.clone())),
            Mode::NotFound => Ok(None),
            Mode::Error => Err(RepoError::Unavailable),
        }
    }

    async fn ping(&self) -> Result<(), RepoError> {
        if self.ping_ok {
            Ok(())
        } else {
            Err(RepoError::Unavailable)
        }
    }
}

struct FakeRecaptcha {
    mode: RecaptchaMode,
    calls: Arc<AtomicUsize>,
}

#[async_trait]
impl RecaptchaVerifier for FakeRecaptcha {
    async fn verify(
        &self,
        token: &str,
        _remote_ip: Option<&str>,
    ) -> Result<RecaptchaDecision, RecaptchaError> {
        self.calls.fetch_add(1, Ordering::SeqCst);
        if token != "valid-recaptcha-token" {
            return Ok(RecaptchaDecision::Rejected);
        }
        match self.mode {
            RecaptchaMode::Allowed => Ok(RecaptchaDecision::Allowed),
            RecaptchaMode::Rejected => Ok(RecaptchaDecision::Rejected),
            RecaptchaMode::Error => Err(RecaptchaError::Unavailable),
        }
    }
}

struct Harness {
    base_url: String,
    calls: Arc<AtomicUsize>,
    recaptcha_calls: Arc<AtomicUsize>,
}

impl Harness {
    async fn spawn(mode: Mode, ping_ok: bool) -> Self {
        Self::spawn_with_recaptcha(mode, ping_ok, RecaptchaMode::Allowed).await
    }

    async fn spawn_with_recaptcha(
        mode: Mode,
        ping_ok: bool,
        recaptcha_mode: RecaptchaMode,
    ) -> Self {
        let calls = Arc::new(AtomicUsize::new(0));
        let recaptcha_calls = Arc::new(AtomicUsize::new(0));
        let repo = Arc::new(FakeRepo {
            mode,
            calls: calls.clone(),
            ping_ok,
        });
        let recaptcha = Arc::new(FakeRecaptcha {
            mode: recaptcha_mode,
            calls: recaptcha_calls.clone(),
        });
        let app: Router = build_router(AppState::new(
            repo,
            recaptcha,
            SITE_KEY.to_string(),
            BASE.to_string(),
        ));
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        tokio::spawn(async move {
            axum::serve(listener, app).await.unwrap();
        });
        Self {
            base_url: format!("http://{address}"),
            calls,
            recaptcha_calls,
        }
    }
}

fn result(xml: Option<&str>, cdr: Option<&str>) -> SearchResult {
    SearchResult {
        document_type: "01".to_string(),
        document_type_label: "Factura",
        series: "F001".to_string(),
        number: 123,
        total: "118.00".to_string(),
        pdf_token: PDF_TOKEN.to_string(),
        xml_token: xml.map(str::to_string),
        cdr_token: cdr.map(str::to_string),
    }
}

fn valid_query() -> &'static str {
    "ruc=20608856197&tipo=01&serie=f001&numero=123&total=118.00"
}

async fn search_request(harness: &Harness, token: Option<&str>) -> reqwest::Response {
    let mut request = Client::new().get(format!(
        "{}/api/v1/public/fiscal/search?{}",
        harness.base_url,
        valid_query()
    ));
    if let Some(token) = token {
        request = request.header("X-Recaptcha-Token", token);
    }
    request.send().await.unwrap()
}

#[tokio::test]
async fn config_exposes_recaptcha_site_key_without_store() {
    let harness = Harness::spawn(Mode::NotFound, true).await;
    let response = Client::new()
        .get(format!("{}/api/v1/public/fiscal/config", harness.base_url))
        .send()
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::OK);
    assert_eq!(response.headers()["cache-control"], "no-store");
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["recaptcha_site_key"], SITE_KEY);
    assert!(body.get("secret").is_none());
}

#[tokio::test]
async fn search_success_returns_three_safe_links() {
    let harness = Harness::spawn(
        Mode::Found(result(Some(XML_TOKEN), Some(CDR_TOKEN))),
        true,
    )
    .await;
    let response = search_request(&harness, Some("valid-recaptcha-token")).await;
    assert_eq!(response.status(), StatusCode::OK);
    assert_eq!(response.headers()["cache-control"], "no-store");
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["document_type"], "01");
    assert_eq!(body["document_type_label"], "Factura");
    assert_eq!(body["series"], "F001");
    assert_eq!(body["number"], 123);
    assert_eq!(body["total"], "118.00");
    assert_eq!(body["pdf_url"], format!("{BASE}/d/{PDF_TOKEN}"));
    assert_eq!(body["xml_url"], format!("{BASE}/d/{XML_TOKEN}"));
    assert_eq!(body["cdr_url"], format!("{BASE}/d/{CDR_TOKEN}"));
    let text = body.to_string();
    for forbidden in ["tenant_id", "entity_id", "source_path", "bucket", "object_key"] {
        assert!(!text.contains(forbidden));
    }
    assert_eq!(harness.recaptcha_calls.load(Ordering::SeqCst), 1);
}

#[tokio::test]
async fn search_success_returns_null_missing_artifacts() {
    let harness = Harness::spawn(Mode::Found(result(None, None)), true).await;
    let response = search_request(&harness, Some("valid-recaptcha-token")).await;
    assert_eq!(response.status(), StatusCode::OK);
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["pdf_url"], format!("{BASE}/d/{PDF_TOKEN}"));
    assert!(body["xml_url"].is_null());
    assert!(body["cdr_url"].is_null());
}

#[tokio::test]
async fn search_not_found_returns_uniform_404() {
    let harness = Harness::spawn(Mode::NotFound, true).await;
    let response = search_request(&harness, Some("valid-recaptcha-token")).await;
    assert_eq!(response.status(), StatusCode::NOT_FOUND);
    assert_eq!(response.headers()["cache-control"], "no-store");
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["code"], "DOCUMENT_NOT_FOUND");
    assert_eq!(body["message"], "Comprobante no encontrado");
}

#[tokio::test]
async fn missing_recaptcha_token_returns_400_without_searching() {
    let harness = Harness::spawn(Mode::Found(result(None, None)), true).await;
    let response = search_request(&harness, None).await;
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["code"], "RECAPTCHA_REQUIRED");
    assert_eq!(harness.calls.load(Ordering::SeqCst), 0);
    assert_eq!(harness.recaptcha_calls.load(Ordering::SeqCst), 0);
}

#[tokio::test]
async fn rejected_recaptcha_returns_403_without_searching() {
    let harness = Harness::spawn_with_recaptcha(
        Mode::Found(result(None, None)),
        true,
        RecaptchaMode::Rejected,
    )
    .await;
    let response = search_request(&harness, Some("valid-recaptcha-token")).await;
    assert_eq!(response.status(), StatusCode::FORBIDDEN);
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["code"], "RECAPTCHA_FAILED");
    assert_eq!(harness.calls.load(Ordering::SeqCst), 0);

    let invalid_token = search_request(&harness, Some("wrong-token")).await;
    assert_eq!(invalid_token.status(), StatusCode::FORBIDDEN);
}

#[tokio::test]
async fn unavailable_recaptcha_returns_503_without_searching() {
    let harness = Harness::spawn_with_recaptcha(
        Mode::Found(result(None, None)),
        true,
        RecaptchaMode::Error,
    )
    .await;
    let response = search_request(&harness, Some("valid-recaptcha-token")).await;
    assert_eq!(response.status(), StatusCode::SERVICE_UNAVAILABLE);
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["code"], "RECAPTCHA_UNAVAILABLE");
    assert_eq!(harness.calls.load(Ordering::SeqCst), 0);
}

#[tokio::test]
async fn invalid_query_returns_400_without_touching_repository() {
    let harness = Harness::spawn(Mode::Found(result(None, None)), true).await;
    let response = Client::new()
        .get(format!(
            "{}/api/v1/public/fiscal/search?ruc=123&tipo=01&serie=F001&numero=1&total=1.00",
            harness.base_url
        ))
        .send()
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::BAD_REQUEST);
    assert_eq!(response.headers()["cache-control"], "no-store");
    let body: serde_json::Value = response.json().await.unwrap();
    assert_eq!(body["code"], "INVALID_QUERY");
    assert!(body["message"].is_string());
    assert_eq!(harness.calls.load(Ordering::SeqCst), 0);
    assert_eq!(harness.recaptcha_calls.load(Ordering::SeqCst), 0);
}

#[tokio::test]
async fn repository_error_returns_sanitized_503() {
    let harness = Harness::spawn(Mode::Error, true).await;
    let response = search_request(&harness, Some("valid-recaptcha-token")).await;
    assert_eq!(response.status(), StatusCode::SERVICE_UNAVAILABLE);
    assert_eq!(response.headers()["cache-control"], "no-store");
    let text = response.text().await.unwrap();
    let body: serde_json::Value = serde_json::from_str(&text).unwrap();
    assert_eq!(body["code"], "SERVICE_UNAVAILABLE");
    assert_eq!(body["message"], "Servicio no disponible");
    assert!(!text.to_lowercase().contains("postgres"));
}

#[tokio::test]
async fn health_endpoints_report_liveness_and_readiness() {
    let live = Harness::spawn(Mode::NotFound, true).await;
    let response = Client::new()
        .get(format!("{}/live", live.base_url))
        .send()
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::OK);

    let response = Client::new()
        .get(format!("{}/ready", live.base_url))
        .send()
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::OK);

    let unready = Harness::spawn(Mode::NotFound, false).await;
    let response = Client::new()
        .get(format!("{}/ready", unready.base_url))
        .send()
        .await
        .unwrap();
    assert_eq!(response.status(), StatusCode::SERVICE_UNAVAILABLE);
}
