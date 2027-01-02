use std::time::Duration;

use reqwest::StatusCode;
use serde::{Deserialize, Serialize};
use thiserror::Error;

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Completed,
    Retry,
    ManualReview,
    Cancelled,
}

#[derive(Clone, Debug, Deserialize)]
pub struct ExecuteResponse {
    pub job_id: String,
    pub outcome: Outcome,
    #[serde(default)]
    pub reason_code: Option<String>,
    #[serde(default)]
    pub retry_after_seconds: Option<u64>,
}

#[derive(Clone, Debug, Deserialize)]
pub struct SweepResponse {
    pub enqueued: u64,
}

#[derive(Clone, Debug, Deserialize)]
pub struct RetryPreTransportResponse {
    pub retried: u64,
    pub failed: u64,
}

#[derive(Debug, Error)]
pub enum ClientError {
    #[error("fallo de transporte hacia la API interna: {0}")]
    Transport(#[from] reqwest::Error),
    #[error("la API interna respondio HTTP {status}: {body}")]
    Http { status: u16, body: String },
    #[error("outcome fiscal invalido: {0}")]
    InvalidOutcome(String),
}

impl ClientError {
    pub fn status(&self) -> Option<u16> {
        match self {
            Self::Http { status, .. } => Some(*status),
            _ => None,
        }
    }

    pub fn is_lease_conflict(&self) -> bool {
        self.status() == Some(StatusCode::CONFLICT.as_u16())
    }
}

#[derive(Clone)]
pub struct WorkerClient {
    http: reqwest::Client,
    base_url: String,
    worker_token: String,
    instance_id: String,
}

impl WorkerClient {
    pub fn new(
        base_url: &str,
        worker_token: &str,
        instance_id: &str,
        timeout: Duration,
    ) -> Result<Self, reqwest::Error> {
        let http = reqwest::Client::builder()
            .timeout(timeout)
            .connect_timeout(timeout)
            .build()?;
        Ok(Self {
            http,
            base_url: base_url.trim_end_matches('/').to_string(),
            worker_token: worker_token.to_string(),
            instance_id: instance_id.to_string(),
        })
    }

    pub async fn execute(&self, job_id: &str) -> Result<ExecuteResponse, ClientError> {
        let url = format!("{}/internal/fiscal-jobs/{}/execute", self.base_url, job_id);
        let response = self
            .http
            .post(url)
            .header("X-Fiscal-Worker-Token", &self.worker_token)
            .header("X-Fiscal-Worker-Instance", &self.instance_id)
            .send()
            .await?;
        let status = response.status();
        let body = response.text().await?;
        if !status.is_success() {
            return Err(ClientError::Http {
                status: status.as_u16(),
                body: sanitize_body(&body),
            });
        }
        let parsed: ExecuteResponse =
            serde_json::from_str(&body).map_err(|_| ClientError::InvalidOutcome(body))?;
        Ok(parsed)
    }

    pub async fn sweep(&self) -> Result<SweepResponse, ClientError> {
        let url = format!("{}/internal/fiscal-jobs/sweep", self.base_url);
        let response = self
            .http
            .post(url)
            .header("X-Fiscal-Worker-Token", &self.worker_token)
            .send()
            .await?;
        let status = response.status();
        let body = response.text().await?;
        if !status.is_success() {
            return Err(ClientError::Http {
                status: status.as_u16(),
                body: sanitize_body(&body),
            });
        }
        serde_json::from_str(&body).map_err(|_| ClientError::InvalidOutcome(body))
    }

    pub async fn retry_pre_transport(
        &self,
    ) -> Result<RetryPreTransportResponse, ClientError> {
        let url = format!(
            "{}/internal/fiscal-jobs/retry-pre-transport",
            self.base_url
        );
        let response = self
            .http
            .post(url)
            .header("X-Fiscal-Worker-Token", &self.worker_token)
            .send()
            .await?;
        let status = response.status();
        let body = response.text().await?;
        if !status.is_success() {
            return Err(ClientError::Http {
                status: status.as_u16(),
                body: sanitize_body(&body),
            });
        }
        serde_json::from_str(&body).map_err(|_| ClientError::InvalidOutcome(body))
    }
}

fn sanitize_body(body: &str) -> String {
    body.replace('\n', " ").chars().take(300).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_all_allowed_outcomes() {
        for (payload, expected) in [
            (
                r#"{"job_id":"j","outcome":"completed","reason_code":"SUNAT_ACCEPTED"}"#,
                Outcome::Completed,
            ),
            (r#"{"job_id":"j","outcome":"retry"}"#, Outcome::Retry),
            (
                r#"{"job_id":"j","outcome":"manual_review"}"#,
                Outcome::ManualReview,
            ),
            (
                r#"{"job_id":"j","outcome":"cancelled"}"#,
                Outcome::Cancelled,
            ),
        ] {
            let response: ExecuteResponse = serde_json::from_str(payload).unwrap();
            assert_eq!(response.outcome, expected);
        }
    }

    #[test]
    fn rejects_unknown_outcome() {
        let parsed: Result<ExecuteResponse, _> =
            serde_json::from_str(r#"{"job_id":"j","outcome":"emitted"}"#);
        assert!(parsed.is_err());
    }

    #[test]
    fn parses_retry_pre_transport_response() {
        let parsed: RetryPreTransportResponse =
            serde_json::from_str(r#"{"retried":3,"failed":1}"#).unwrap();
        assert_eq!(parsed.retried, 3);
        assert_eq!(parsed.failed, 1);

        let parsed: RetryPreTransportResponse =
            serde_json::from_str(r#"{"retried":0,"failed":0}"#).unwrap();
        assert_eq!(parsed.retried, 0);
        assert_eq!(parsed.failed, 0);

        let invalid: Result<RetryPreTransportResponse, _> = serde_json::from_str(r#"{"retried":1}"#);
        assert!(invalid.is_err());
    }
}
