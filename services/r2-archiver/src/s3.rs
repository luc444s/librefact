use std::collections::BTreeMap;
use std::time::{Duration, Instant};

use async_trait::async_trait;
use chrono::{DateTime, Utc};
use hmac::{Hmac, Mac};
use reqwest::header::{HeaderMap, HeaderName, HeaderValue, ETAG};
use reqwest::StatusCode;
use serde::Serialize;
use sha2::{Digest, Sha256};
use url::Url;

type HmacSha256 = Hmac<Sha256>;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum StoreErrorKind {
    Transient,
    Permanent,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct StoreError {
    pub kind: StoreErrorKind,
    pub code: &'static str,
    pub message: String,
}

impl std::fmt::Display for StoreError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(formatter, "{}: {}", self.code, self.message)
    }
}

impl std::error::Error for StoreError {}

impl StoreError {
    pub fn transient(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            kind: StoreErrorKind::Transient,
            code,
            message: message.into(),
        }
    }

    pub fn permanent(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            kind: StoreErrorKind::Permanent,
            code,
            message: message.into(),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ObjectHead {
    pub size: u64,
    pub source_sha256: Option<String>,
    pub etag: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PutOutcome {
    pub etag: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize)]
pub struct ConnectionCheck {
    pub ok: bool,
    pub checked_at: DateTime<Utc>,
    pub latency_ms: Option<u64>,
    pub error_code: Option<String>,
    pub message: Option<String>,
}

impl ConnectionCheck {
    fn success(checked_at: DateTime<Utc>, latency_ms: u64) -> Self {
        Self {
            ok: true,
            checked_at,
            latency_ms: Some(latency_ms),
            error_code: None,
            message: None,
        }
    }

    fn failure(checked_at: DateTime<Utc>, code: &str, message: &str) -> Self {
        Self {
            ok: false,
            checked_at,
            latency_ms: None,
            error_code: Some(code.to_string()),
            message: Some(message.to_string()),
        }
    }
}

#[async_trait]
pub trait ObjectStore: Send + Sync {
    async fn head(&self, key: &str) -> Result<Option<ObjectHead>, StoreError>;
    async fn put(
        &self,
        key: &str,
        bytes: &[u8],
        content_type: &str,
        metadata: &BTreeMap<String, String>,
    ) -> Result<PutOutcome, StoreError>;
}

#[derive(Clone)]
pub struct S3Client {
    endpoint: String,
    bucket: String,
    region: String,
    access_key_id: String,
    secret_access_key: String,
    client: reqwest::Client,
}

impl S3Client {
    pub fn new(
        endpoint: &str,
        bucket: &str,
        region: &str,
        access_key_id: &str,
        secret_access_key: &str,
    ) -> Result<Self, StoreError> {
        let client = reqwest::Client::builder()
            .timeout(Duration::from_secs(30))
            .build()
            .map_err(|_| StoreError::permanent("S3_CLIENT", "no se pudo crear cliente HTTP"))?;
        Ok(Self {
            endpoint: endpoint.trim_end_matches('/').to_string(),
            bucket: bucket.to_string(),
            region: region.to_string(),
            access_key_id: access_key_id.to_string(),
            secret_access_key: secret_access_key.to_string(),
            client,
        })
    }

    pub async fn check_bucket_connection(&self) -> ConnectionCheck {
        let started = Instant::now();
        let encoded_bucket = encode_uri_segment(&self.bucket);
        let canonical_uri = format!("/{encoded_bucket}");
        let url = format!("{}{}", self.endpoint, canonical_uri);
        let headers = self.signed_headers(
            "HEAD",
            &canonical_uri,
            &BTreeMap::new(),
            &sha256_hex(b""),
            Utc::now(),
        );
        let mut header_map = HeaderMap::new();
        for (name, value) in headers {
            let Ok(header_name) = HeaderName::from_bytes(name.as_bytes()) else {
                return ConnectionCheck::failure(
                    Utc::now(),
                    "R2_SIGN_ERROR",
                    "No se pudo firmar la solicitud a R2",
                );
            };
            let Ok(header_value) = HeaderValue::from_str(&value) else {
                return ConnectionCheck::failure(
                    Utc::now(),
                    "R2_SIGN_ERROR",
                    "No se pudo firmar la solicitud a R2",
                );
            };
            header_map.insert(header_name, header_value);
        }
        let response = self
            .client
            .head(url)
            .headers(header_map)
            .timeout(Duration::from_secs(5))
            .send()
            .await;
        let checked_at = Utc::now();
        match response {
            Ok(response) => {
                let status = response.status();
                if status.is_success() {
                    let latency_ms = started.elapsed().as_millis() as u64;
                    return ConnectionCheck::success(checked_at, latency_ms);
                }
                match status.as_u16() {
                    401 | 403 => ConnectionCheck::failure(
                        checked_at,
                        "R2_UNAUTHORIZED",
                        "Credenciales R2 rechazadas",
                    ),
                    404 => {
                        ConnectionCheck::failure(checked_at, "R2_NOT_FOUND", "Bucket R2 no encontrado")
                    }
                    code => {
                        let error_code = format!("R2_HTTP_{code}");
                        let message = format!("R2 respondió HTTP {code}");
                        ConnectionCheck::failure(checked_at, &error_code, &message)
                    }
                }
            }
            Err(error) if error.is_timeout() => ConnectionCheck::failure(
                checked_at,
                "R2_TIMEOUT",
                "Tiempo de espera agotado al contactar R2",
            ),
            Err(_) => ConnectionCheck::failure(
                checked_at,
                "R2_UNREACHABLE",
                "No se pudo contactar el servicio R2",
            ),
        }
    }

    #[allow(dead_code)]
    fn object_url(&self, key: &str) -> String {
        let encoded_key = encode_object_key(key);
        let encoded_bucket = encode_uri_segment(&self.bucket);
        format!("{}/{}/{}", self.endpoint, encoded_bucket, encoded_key)
    }

    fn host_header(&self) -> String {
        match Url::parse(&self.endpoint) {
            Ok(url) => match (url.host_str(), url.port()) {
                (Some(host), Some(port)) => format!("{host}:{port}"),
                (Some(host), None) => host.to_string(),
                _ => String::new(),
            },
            Err(_) => String::new(),
        }
    }

    fn signed_headers(
        &self,
        method: &str,
        canonical_uri: &str,
        extra: &BTreeMap<String, String>,
        payload_hash: &str,
        now: DateTime<Utc>,
    ) -> BTreeMap<String, String> {
        let mut headers = extra.clone();
        headers.insert("host".to_string(), self.host_header());
        headers.insert("x-amz-content-sha256".to_string(), payload_hash.to_string());
        headers.insert(
            "x-amz-date".to_string(),
            now.format("%Y%m%dT%H%M%SZ").to_string(),
        );
        let lower: BTreeMap<String, String> = headers
            .into_iter()
            .map(|(name, value)| (name.to_ascii_lowercase(), value.trim().to_string()))
            .collect();
        let canonical_headers = lower
            .iter()
            .map(|(name, value)| format!("{name}:{value}\n"))
            .collect::<String>();
        let signed_headers = lower
            .keys()
            .cloned()
            .collect::<Vec<String>>()
            .join(";");
        let canonical_request = format!(
            "{method}\n{canonical_uri}\n\n{canonical_headers}\n{signed_headers}\n{payload_hash}"
        );
        let date = now.format("%Y%m%d").to_string();
        let scope = format!("{date}/{}/s3/aws4_request", self.region);
        let string_to_sign = format!(
            "AWS4-HMAC-SHA256\n{}\n{scope}\n{}",
            now.format("%Y%m%dT%H%M%SZ"),
            sha256_hex(canonical_request.as_bytes())
        );
        let signing_key = signing_key(&self.secret_access_key, &date, &self.region, "s3");
        let signature = hex::encode(hmac_sha256(&signing_key, string_to_sign.as_bytes()));
        let authorization = format!(
            "AWS4-HMAC-SHA256 Credential={}/{scope}, SignedHeaders={signed_headers}, Signature={signature}",
            self.access_key_id
        );
        let mut result = lower;
        result.remove("host");
        result.insert("authorization".to_string(), authorization);
        result
    }

    async fn send(
        &self,
        method: &str,
        key: &str,
        body: Option<(&[u8], &str, &BTreeMap<String, String>)>,
    ) -> Result<reqwest::Response, StoreError> {
        let encoded_key = encode_object_key(key);
        let encoded_bucket = encode_uri_segment(&self.bucket);
        let canonical_uri = format!("/{encoded_bucket}/{encoded_key}");
        let url = format!("{}{}", self.endpoint, canonical_uri);
        let payload = body.map(|(bytes, _, _)| bytes).unwrap_or(&[]);
        let payload_hash = sha256_hex(payload);
        let mut extra = BTreeMap::new();
        if let Some((_, content_type, metadata)) = body {
            extra.insert("content-type".to_string(), content_type.to_string());
            for (name, value) in metadata {
                extra.insert(format!("x-amz-meta-{name}"), value.to_string());
            }
        }
        let headers = self.signed_headers(method, &canonical_uri, &extra, &payload_hash, Utc::now());
        let mut header_map = HeaderMap::new();
        for (name, value) in headers {
            let header_name = HeaderName::from_bytes(name.as_bytes())
                .map_err(|_| StoreError::permanent("S3_SIGN", "header invalido"))?;
            let header_value = HeaderValue::from_str(&value)
                .map_err(|_| StoreError::permanent("S3_SIGN", "valor de header invalido"))?;
            header_map.insert(header_name, header_value);
        }
        let method = reqwest::Method::from_bytes(method.as_bytes())
            .map_err(|_| StoreError::permanent("S3_METHOD", "metodo invalido"))?;
        let mut request = self.client.request(method.clone(), url).headers(header_map);
        if let Some((bytes, _, _)) = body {
            request = request.body(bytes.to_vec());
        }
        let response = request.send().await.map_err(|error| {
            if error.is_timeout() {
                StoreError::transient("S3_TIMEOUT", "timeout de red")
            } else {
                StoreError::transient("S3_TRANSPORT", "error de red")
            }
        })?;
        let status = response.status();
        if status.is_success() {
            return Ok(response);
        }
        if status == StatusCode::NOT_FOUND && method == reqwest::Method::HEAD {
            return Ok(response);
        }
        if status == StatusCode::TOO_MANY_REQUESTS || status.is_server_error() {
            return Err(StoreError::transient("S3_TRANSIENT", format!("HTTP {}", status.as_u16())));
        }
        Err(StoreError::permanent("S3_PERMANENT", format!("HTTP {}", status.as_u16())))
    }
}

#[async_trait]
impl ObjectStore for S3Client {
    async fn head(&self, key: &str) -> Result<Option<ObjectHead>, StoreError> {
        let response = self.send("HEAD", key, None).await?;
        if response.status() == StatusCode::NOT_FOUND {
            return Ok(None);
        }
        let size = response
            .headers()
            .get(reqwest::header::CONTENT_LENGTH)
            .and_then(|value| value.to_str().ok())
            .and_then(|value| value.parse::<u64>().ok())
            .unwrap_or(0);
        let source_sha256 = header_string(response.headers(), "x-amz-meta-source-sha256");
        let etag = header_string(response.headers(), ETAG.as_str()).map(|v| v.trim_matches('"').to_string());
        Ok(Some(ObjectHead {
            size,
            source_sha256,
            etag,
        }))
    }

    async fn put(
        &self,
        key: &str,
        bytes: &[u8],
        content_type: &str,
        metadata: &BTreeMap<String, String>,
    ) -> Result<PutOutcome, StoreError> {
        let response = self.send("PUT", key, Some((bytes, content_type, metadata))).await?;
        let etag = header_string(response.headers(), ETAG.as_str())
            .map(|value| value.trim_matches('"').to_string());
        Ok(PutOutcome { etag })
    }
}

fn header_string(headers: &HeaderMap, name: &str) -> Option<String> {
    headers
        .get(name)
        .and_then(|value| value.to_str().ok())
        .map(|value| value.to_string())
}

fn hmac_sha256(key: &[u8], data: &[u8]) -> Vec<u8> {
    let mut mac = HmacSha256::new_from_slice(key).expect("HMAC accepts any key");
    mac.update(data);
    mac.finalize().into_bytes().to_vec()
}

fn signing_key(secret: &str, date: &str, region: &str, service: &str) -> Vec<u8> {
    let k_secret = format!("AWS4{secret}");
    let k_date = hmac_sha256(k_secret.as_bytes(), date.as_bytes());
    let k_region = hmac_sha256(&k_date, region.as_bytes());
    let k_service = hmac_sha256(&k_region, service.as_bytes());
    hmac_sha256(&k_service, b"aws4_request")
}

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

fn encode_uri_segment(segment: &str) -> String {
    let mut encoded = String::new();
    for byte in segment.as_bytes() {
        let ch = *byte as char;
        if ch.is_ascii_alphanumeric() || matches!(ch, '-' | '_' | '.' | '~') {
            encoded.push(ch);
        } else {
            encoded.push_str(&format!("%{byte:02X}"));
        }
    }
    encoded
}

pub fn encode_object_key(key: &str) -> String {
    key.split('/')
        .map(encode_uri_segment)
        .collect::<Vec<String>>()
        .join("/")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn object_key_segments_are_safely_encoded() {
        assert_eq!(
            encode_object_key("tutofact/tenant-a/F001 1/a+b.pdf"),
            "tutofact/tenant-a/F001%201/a%2Bb.pdf"
        );
    }

    #[test]
    fn signed_headers_include_metadata_and_never_expose_secret() {
        let client = S3Client::new(
            "https://acc.r2.cloudflarestorage.com",
            "bucket",
            "auto",
            "access-key",
            "super-secret",
        )
        .unwrap();
        let mut extra = BTreeMap::new();
        extra.insert("content-type".to_string(), "application/pdf".to_string());
        extra.insert("x-amz-meta-source-sha256".to_string(), "abc".to_string());
        let now = DateTime::parse_from_rfc3339("2026-12-30T12:00:00Z")
            .unwrap()
            .with_timezone(&Utc);
        let headers = client.signed_headers(
            "PUT",
            "/bucket/tutofact/a.pdf",
            &extra,
            &sha256_hex(b"%PDF-"),
            now,
        );
        let auth = headers.get("authorization").unwrap();
        assert!(auth.starts_with("AWS4-HMAC-SHA256 Credential=access-key/20261230/auto/s3/aws4_request"));
        assert!(auth.contains("SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date;x-amz-meta-source-sha256"));
        assert!(!auth.contains("super-secret"));
        assert_eq!(headers.get("x-amz-meta-source-sha256").unwrap(), "abc");
    }

    #[test]
    fn object_url_is_path_style() {
        let client = S3Client::new(
            "https://acc.r2.cloudflarestorage.com/",
            "my-bucket",
            "auto",
            "a",
            "b",
        )
        .unwrap();
        assert_eq!(
            client.object_url("tutofact/x/file.pdf"),
            "https://acc.r2.cloudflarestorage.com/my-bucket/tutofact/x/file.pdf"
        );
    }
}
