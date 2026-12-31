use std::collections::HashMap;
use std::sync::Arc;

use axum::extract::{Query, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::get;
use axum::{Json, Router};
use serde::Serialize;

use crate::model::{RecaptchaDecision, SearchRepository, SearchResult};
use crate::urls::build_artifact_url;
use crate::validation::validate_search_params;

#[derive(Clone)]
pub struct AppState {
    pub repo: Arc<dyn SearchRepository>,
    pub recaptcha: Arc<dyn crate::model::RecaptchaVerifier>,
    pub recaptcha_site_key: String,
    pub public_base_url: String,
}

impl AppState {
    pub fn new(
        repo: Arc<dyn SearchRepository>,
        recaptcha: Arc<dyn crate::model::RecaptchaVerifier>,
        recaptcha_site_key: String,
        public_base_url: String,
    ) -> Self {
        Self {
            repo,
            recaptcha,
            recaptcha_site_key,
            public_base_url,
        }
    }
}

#[derive(Serialize)]
struct ErrorBody {
    code: &'static str,
    message: String,
}

#[derive(Serialize)]
struct ConfigResponse {
    recaptcha_site_key: String,
}

#[derive(Serialize)]
struct SearchResponse {
    document_type: String,
    document_type_label: &'static str,
    series: String,
    number: i32,
    total: String,
    pdf_url: String,
    xml_url: Option<String>,
    cdr_url: Option<String>,
}

pub fn build_router(state: AppState) -> Router {
    Router::new()
        .route("/live", get(live))
        .route("/ready", get(ready))
        .route("/api/v1/public/fiscal/config", get(config))
        .route("/api/v1/public/fiscal/search", get(search))
        .with_state(state)
        .layer(middleware::from_fn(no_store))
}

async fn no_store(request: axum::extract::Request, next: Next) -> Response {
    let mut response = next.run(request).await;
    response
        .headers_mut()
        .insert(header::CACHE_CONTROL, HeaderValue::from_static("no-store"));
    response
}

async fn live() -> Response {
    (StatusCode::OK, "ok").into_response()
}

async fn ready(State(state): State<AppState>) -> Response {
    match state.repo.ping().await {
        Ok(()) => (StatusCode::OK, "ready").into_response(),
        Err(_) => {
            tracing::warn!(event = "fiscal_public_ready_failed");
            (StatusCode::SERVICE_UNAVAILABLE, "not ready").into_response()
        }
    }
}

async fn config(State(state): State<AppState>) -> Response {
    (
        StatusCode::OK,
        Json(ConfigResponse {
            recaptcha_site_key: state.recaptcha_site_key.clone(),
        }),
    )
        .into_response()
}

fn forwarded_client_ip(headers: &HeaderMap) -> Option<String> {
    for name in ["x-forwarded-for", "x-real-ip"] {
        if let Some(value) = headers.get(name).and_then(|value| value.to_str().ok()) {
            if let Some(first) = value.split(',').next().map(str::trim) {
                if !first.is_empty() {
                    return Some(first.to_string());
                }
            }
        }
    }
    None
}

async fn search(
    State(state): State<AppState>,
    headers: HeaderMap,
    Query(params): Query<HashMap<String, String>>,
) -> Response {
    let query = match validate_search_params(&params) {
        Ok(query) => query,
        Err(message) => return invalid_query_response(message),
    };

    let recaptcha_token = headers
        .get("x-recaptcha-token")
        .and_then(|value| value.to_str().ok())
        .map(str::trim)
        .filter(|value| !value.is_empty());
    let Some(recaptcha_token) = recaptcha_token else {
        return error_response(
            StatusCode::BAD_REQUEST,
            "RECAPTCHA_REQUIRED",
            "La verificación reCAPTCHA es obligatoria",
        );
    };
    let remote_ip = forwarded_client_ip(&headers);
    match state
        .recaptcha
        .verify(recaptcha_token, remote_ip.as_deref())
        .await
    {
        Ok(RecaptchaDecision::Allowed) => {}
        Ok(RecaptchaDecision::Rejected) => {
            return error_response(
                StatusCode::FORBIDDEN,
                "RECAPTCHA_FAILED",
                "No se pudo verificar la solicitud",
            );
        }
        Err(_) => {
            tracing::warn!(event = "fiscal_public_recaptcha_unavailable");
            return error_response(
                StatusCode::SERVICE_UNAVAILABLE,
                "RECAPTCHA_UNAVAILABLE",
                "Servicio no disponible",
            );
        }
    }

    let result = match state.repo.search(&query).await {
        Ok(result) => result,
        Err(_) => {
            tracing::error!(event = "fiscal_public_search_unavailable");
            return error_response(
                StatusCode::SERVICE_UNAVAILABLE,
                "SERVICE_UNAVAILABLE",
                "Servicio no disponible",
            );
        }
    };

    let Some(result) = result else {
        return not_found_response();
    };

    let Some(pdf_url) = build_artifact_url(&state.public_base_url, &result.pdf_token) else {
        tracing::warn!(event = "fiscal_public_invalid_pdf_token");
        return not_found_response();
    };

    let body = search_response(result, pdf_url, &state.public_base_url);
    (StatusCode::OK, Json(body)).into_response()
}

fn search_response(result: SearchResult, pdf_url: String, base: &str) -> SearchResponse {
    let xml_url = result
        .xml_token
        .as_deref()
        .and_then(|token| build_artifact_url(base, token));
    let cdr_url = result
        .cdr_token
        .as_deref()
        .and_then(|token| build_artifact_url(base, token));
    SearchResponse {
        document_type: result.document_type,
        document_type_label: result.document_type_label,
        series: result.series,
        number: result.number,
        total: result.total,
        pdf_url,
        xml_url,
        cdr_url,
    }
}

fn invalid_query_response(message: String) -> Response {
    let body = ErrorBody {
        code: "INVALID_QUERY",
        message,
    };
    (StatusCode::BAD_REQUEST, Json(body)).into_response()
}

fn not_found_response() -> Response {
    error_response(
        StatusCode::NOT_FOUND,
        "DOCUMENT_NOT_FOUND",
        "Comprobante no encontrado",
    )
}

fn error_response(status: StatusCode, code: &'static str, message: &str) -> Response {
    (
        status,
        Json(ErrorBody {
            code,
            message: message.to_string(),
        }),
    )
        .into_response()
}
