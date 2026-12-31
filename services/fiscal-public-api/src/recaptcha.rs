use std::time::Duration;

use async_trait::async_trait;
use reqwest::Client;
use serde::Deserialize;

use crate::model::{RecaptchaDecision, RecaptchaError, RecaptchaVerifier};

pub const RECAPTCHA_ACTION: &str = "fiscal_lookup";
const DEFAULT_VERIFY_URL: &str = "https://www.google.com/recaptcha/api/siteverify";

pub struct HttpRecaptchaVerifier {
    client: Client,
    secret_key: String,
    verify_url: String,
    min_score: f64,
}

impl HttpRecaptchaVerifier {
    pub fn new(secret_key: String, min_score: f64) -> Result<Self, RecaptchaError> {
        let client = Client::builder()
            .timeout(Duration::from_secs(5))
            .build()
            .map_err(|_| RecaptchaError::Unavailable)?;
        Ok(Self {
            client,
            secret_key,
            verify_url: DEFAULT_VERIFY_URL.to_string(),
            min_score,
        })
    }

    pub fn with_verify_url(
        secret_key: String,
        min_score: f64,
        verify_url: String,
    ) -> Result<Self, RecaptchaError> {
        let mut verifier = Self::new(secret_key, min_score)?;
        verifier.verify_url = verify_url;
        Ok(verifier)
    }
}

#[derive(Debug, Deserialize)]
struct SiteVerifyResponse {
    #[serde(default)]
    success: bool,
    #[serde(default)]
    score: Option<f64>,
    #[serde(default)]
    action: Option<String>,
}

pub fn evaluate_siteverify(
    success: bool,
    action: Option<&str>,
    score: Option<f64>,
    min_score: f64,
) -> RecaptchaDecision {
    let allowed = success
        && action == Some(RECAPTCHA_ACTION)
        && score
            .filter(|value| value.is_finite())
            .is_some_and(|value| value >= min_score);
    if allowed {
        RecaptchaDecision::Allowed
    } else {
        RecaptchaDecision::Rejected
    }
}

#[async_trait]
impl RecaptchaVerifier for HttpRecaptchaVerifier {
    async fn verify(
        &self,
        token: &str,
        remote_ip: Option<&str>,
    ) -> Result<RecaptchaDecision, RecaptchaError> {
        let body = {
            let mut form = url::form_urlencoded::Serializer::new(String::new());
            form.append_pair("secret", &self.secret_key)
                .append_pair("response", token);
            if let Some(ip) = remote_ip {
                form.append_pair("remoteip", ip);
            }
            form.finish()
        };
        let response = self
            .client
            .post(&self.verify_url)
            .header(
                reqwest::header::CONTENT_TYPE,
                "application/x-www-form-urlencoded",
            )
            .body(body)
            .send()
            .await
            .map_err(|_| RecaptchaError::Unavailable)?;
        if !response.status().is_success() {
            return Err(RecaptchaError::Unavailable);
        }
        let payload: SiteVerifyResponse = response
            .json()
            .await
            .map_err(|_| RecaptchaError::Unavailable)?;
        Ok(evaluate_siteverify(
            payload.success,
            payload.action.as_deref(),
            payload.score,
            self.min_score,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_successful_v3_response_with_action_and_score() {
        assert_eq!(
            evaluate_siteverify(true, Some("fiscal_lookup"), Some(0.5), 0.5),
            RecaptchaDecision::Allowed
        );
        assert_eq!(
            evaluate_siteverify(true, Some("fiscal_lookup"), Some(0.9), 0.5),
            RecaptchaDecision::Allowed
        );
    }

    #[test]
    fn rejects_failed_low_score_or_wrong_action_responses() {
        for (success, action, score) in [
            (false, Some("fiscal_lookup"), Some(0.9)),
            (true, Some("fiscal_lookup"), Some(0.49)),
            (true, Some("other_action"), Some(0.9)),
            (true, None, Some(0.9)),
            (true, Some("fiscal_lookup"), None),
            (true, Some("fiscal_lookup"), Some(f64::NAN)),
        ] {
            assert_eq!(
                evaluate_siteverify(success, action, score, 0.5),
                RecaptchaDecision::Rejected
            );
        }
    }

    #[tokio::test]
    async fn posts_form_and_verifies_against_configured_endpoint() {
        use axum::{routing::post, Router};
        use tokio::net::TcpListener;

        let app = Router::new().route(
            "/siteverify",
            post(|body: String| async move {
                if body.contains("secret=test-secret")
                    && body.contains("response=test-token")
                    && body.contains("remoteip=203.0.113.5")
                {
                    axum::Json(serde_json::json!({
                        "success": true,
                        "score": 0.8,
                        "action": "fiscal_lookup"
                    }))
                } else {
                    axum::Json(serde_json::json!({ "success": false }))
                }
            }),
        );
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        tokio::spawn(async move {
            axum::serve(listener, app).await.unwrap();
        });

        let verifier = HttpRecaptchaVerifier::with_verify_url(
            "test-secret".to_string(),
            0.5,
            format!("http://{address}/siteverify"),
        )
        .unwrap();
        assert_eq!(
            verifier.verify("test-token", Some("203.0.113.5")).await,
            Ok(RecaptchaDecision::Allowed)
        );
        assert_eq!(
            verifier.verify("wrong-token", Some("203.0.113.5")).await,
            Ok(RecaptchaDecision::Rejected)
        );
    }
}
