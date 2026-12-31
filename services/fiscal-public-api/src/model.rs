use async_trait::async_trait;
use thiserror::Error;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SearchQuery {
    pub ruc: String,
    pub document_type: String,
    pub document_type_label: &'static str,
    pub series: String,
    pub number: i32,
    pub total_cents: i64,
}

impl SearchQuery {
    pub fn total_string(&self) -> String {
        format_cents(self.total_cents)
    }
}

pub fn format_cents(cents: i64) -> String {
    format!("{}.{:02}", cents / 100, (cents % 100).abs())
}

pub fn document_type_label(code: &str) -> Option<&'static str> {
    match code {
        "01" => Some("Factura"),
        "03" => Some("Boleta"),
        "07" => Some("Nota de crédito"),
        "08" => Some("Nota de débito"),
        _ => None,
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SearchResult {
    pub document_type: String,
    pub document_type_label: &'static str,
    pub series: String,
    pub number: i32,
    pub total: String,
    pub pdf_token: String,
    pub xml_token: Option<String>,
    pub cdr_token: Option<String>,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum RepoError {
    #[error("repositorio no disponible")]
    Unavailable,
}

#[async_trait]
pub trait SearchRepository: Send + Sync {
    async fn search(&self, query: &SearchQuery) -> Result<Option<SearchResult>, RepoError>;
    async fn ping(&self) -> Result<(), RepoError>;
}


#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RecaptchaDecision {
    Allowed,
    Rejected,
}

#[derive(Debug, Error, PartialEq, Eq)]
pub enum RecaptchaError {
    #[error("verificador reCAPTCHA no disponible")]
    Unavailable,
}

#[async_trait]
pub trait RecaptchaVerifier: Send + Sync {
    async fn verify(
        &self,
        token: &str,
        remote_ip: Option<&str>,
    ) -> Result<RecaptchaDecision, RecaptchaError>;
}
