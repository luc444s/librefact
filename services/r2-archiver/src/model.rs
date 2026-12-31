use chrono::{DateTime, Utc};
use sqlx::FromRow;

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum ArtifactKind {
    Pdf,
    Xml,
    Cdr,
}

impl ArtifactKind {
    pub fn parse(value: &str) -> Option<Self> {
        match value.trim().to_ascii_uppercase().as_str() {
            "PDF" => Some(Self::Pdf),
            "XML" => Some(Self::Xml),
            "CDR" => Some(Self::Cdr),
            _ => None,
        }
    }

    pub fn as_str(self) -> &'static str {
        match self {
            Self::Pdf => "PDF",
            Self::Xml => "XML",
            Self::Cdr => "CDR",
        }
    }

    pub fn key_segment(self) -> &'static str {
        match self {
            Self::Pdf => "pdf",
            Self::Xml => "xml",
            Self::Cdr => "cdr",
        }
    }

    pub fn extension(self) -> &'static str {
        match self {
            Self::Pdf => "pdf",
            Self::Xml => "xml",
            Self::Cdr => "cdr.xml",
        }
    }
}

#[derive(Clone, Debug, FromRow)]
pub struct ArchiveRow {
    pub id: String,
    pub public_token: String,
    pub tenant_id: String,
    pub entity_type: String,
    pub entity_id: String,
    pub environment: String,
    pub issuer_ruc: String,
    pub document_type: String,
    pub series: String,
    pub number: i32,
    pub artifact_kind: String,
    pub source_path: String,
    pub source_hash: String,
    pub source_size: i64,
    pub status: String,
    pub attempt_count: i32,
    pub max_attempts: i32,
    pub available_at: DateTime<Utc>,
    pub locked_by: Option<String>,
    pub locked_until: Option<DateTime<Utc>>,
    pub bucket: Option<String>,
    pub object_key: Option<String>,
    pub etag: Option<String>,
    pub archived_size: Option<i64>,
    pub archived_at: Option<DateTime<Utc>>,
    pub last_error_code: Option<String>,
    pub last_error_message: Option<String>,
    pub created_at: DateTime<Utc>,
    pub updated_at: DateTime<Utc>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ArchivedInfo {
    pub bucket: String,
    pub object_key: String,
    pub etag: Option<String>,
    pub archived_size: i64,
}
