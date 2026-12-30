use std::collections::BTreeMap;

use thiserror::Error;

use crate::config::Config;
use crate::key::{
    build_object_key, normalize_document_type, normalize_environment, normalize_number,
    normalize_series, validate_ruc, validate_slug, KeyError,
};
use crate::model::{ArchiveRow, ArchivedInfo, ArtifactKind};
use crate::s3::{ObjectStore, StoreError, StoreErrorKind};
use crate::storage::{ArtifactError, Storage};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FailureKind {
    Permanent,
    Transient,
}

#[derive(Clone, Debug, Error, PartialEq, Eq)]
#[error("{code}: {message}")]
pub struct ProcessingFailure {
    pub kind: FailureKind,
    pub code: &'static str,
    pub message: String,
}

impl ProcessingFailure {
    pub fn permanent(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            kind: FailureKind::Permanent,
            code,
            message: message.into(),
        }
    }

    pub fn transient(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            kind: FailureKind::Transient,
            code,
            message: message.into(),
        }
    }
}

fn key_failure(error: KeyError) -> ProcessingFailure {
    ProcessingFailure::permanent("INVALID_KEY", error.to_string())
}

fn artifact_failure(error: ArtifactError) -> ProcessingFailure {
    ProcessingFailure::permanent(error.code(), error.to_string())
}

fn store_failure(error: StoreError) -> ProcessingFailure {
    match error.kind {
        StoreErrorKind::Transient => ProcessingFailure::transient(error.code, error.message),
        StoreErrorKind::Permanent => ProcessingFailure::permanent(error.code, error.message),
    }
}

pub fn build_metadata(
    row: &ArchiveRow,
    slug: &str,
    document_type: &str,
    series: &str,
    number: u32,
    kind: ArtifactKind,
) -> BTreeMap<String, String> {
    let mut metadata = BTreeMap::new();
    metadata.insert("tenant-id".to_string(), row.tenant_id.clone());
    metadata.insert("tenant-slug".to_string(), slug.to_string());
    metadata.insert("issuer-ruc".to_string(), row.issuer_ruc.trim().to_string());
    metadata.insert("document-type".to_string(), document_type.to_string());
    metadata.insert("series".to_string(), series.to_string());
    metadata.insert("number".to_string(), number.to_string());
    metadata.insert("artifact-kind".to_string(), kind.as_str().to_string());
    metadata.insert("source-sha256".to_string(), row.source_hash.clone());
    metadata
}

pub async fn process_artifact_async(
    storage: &Storage,
    config: &Config,
    row: &ArchiveRow,
    tenant_slug: &str,
    store: &dyn ObjectStore,
) -> Result<ArchivedInfo, ProcessingFailure> {
    let kind = ArtifactKind::parse(&row.artifact_kind)
        .ok_or_else(|| ProcessingFailure::permanent("ARTIFACT_KIND_INVALID", "tipo invalido"))?;
    let slug = validate_slug(tenant_slug).map_err(key_failure)?;
    let environment = normalize_environment(&row.environment).map_err(key_failure)?;
    let ruc = validate_ruc(&row.issuer_ruc).map_err(key_failure)?;
    let document_type = normalize_document_type(&row.document_type).map_err(key_failure)?;
    let series = normalize_series(&row.series).map_err(key_failure)?;
    let number = normalize_number(row.number).map_err(key_failure)?;
    let object_key = build_object_key(
        &config.prefix,
        &slug,
        &environment,
        &ruc,
        &document_type,
        &series,
        row.number,
        kind,
    )
    .map_err(key_failure)?;

    let prepared = storage
        .prepare(
            &row.source_path,
            kind,
            &row.source_hash,
            row.source_size,
        )
        .map_err(artifact_failure)?;
    let metadata = build_metadata(row, &slug, &document_type, &series, number, kind);
    let uploaded_size = prepared.bytes.len() as i64;

    if let Some(head) = store.head(&object_key).await.map_err(store_failure)? {
        let same_hash = head.source_sha256.as_deref() == Some(row.source_hash.as_str());
        if same_hash && head.size == prepared.bytes.len() as u64 {
            return Ok(ArchivedInfo {
                bucket: config.bucket.clone(),
                object_key,
                etag: head.etag,
                archived_size: uploaded_size,
            });
        }
    }

    let outcome = store
        .put(
            &object_key,
            &prepared.bytes,
            prepared.content_type,
            &metadata,
        )
        .await
        .map_err(store_failure)?;
    Ok(ArchivedInfo {
        bucket: config.bucket.clone(),
        object_key,
        etag: outcome.etag,
        archived_size: uploaded_size,
    })
}


#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashMap;
    use std::io::{Cursor, Write};
    use std::sync::{Arc, Mutex};

    use chrono::Utc;

    use crate::model::ArtifactKind;
    use crate::s3::{ObjectHead, PutOutcome};
    use crate::storage::sha256_hex;

    #[derive(Clone, Debug)]
    struct StoredObject {
        bytes: Vec<u8>,
        content_type: String,
        metadata: BTreeMap<String, String>,
    }

    #[derive(Default)]
    struct FakeStoreState {
        objects: HashMap<String, StoredObject>,
        head_calls: usize,
        put_calls: usize,
    }

    struct FakeStore {
        state: Arc<Mutex<FakeStoreState>>,
        forced_put_error: Option<StoreError>,
    }

    impl FakeStore {
        fn new() -> (Self, Arc<Mutex<FakeStoreState>>) {
            let state = Arc::new(Mutex::new(FakeStoreState::default()));
            (
                Self {
                    state: state.clone(),
                    forced_put_error: None,
                },
                state,
            )
        }
    }

    #[async_trait::async_trait]
    impl ObjectStore for FakeStore {
        async fn head(&self, key: &str) -> Result<Option<ObjectHead>, StoreError> {
            let mut state = self.state.lock().unwrap();
            state.head_calls += 1;
            Ok(state.objects.get(key).map(|object| ObjectHead {
                size: object.bytes.len() as u64,
                source_sha256: object.metadata.get("source-sha256").cloned(),
                etag: Some("\"etag-existing\"".to_string()),
            }))
        }

        async fn put(
            &self,
            key: &str,
            bytes: &[u8],
            content_type: &str,
            metadata: &BTreeMap<String, String>,
        ) -> Result<PutOutcome, StoreError> {
            if let Some(error) = &self.forced_put_error {
                return Err(error.clone());
            }
            let mut state = self.state.lock().unwrap();
            state.put_calls += 1;
            state.objects.insert(
                key.to_string(),
                StoredObject {
                    bytes: bytes.to_vec(),
                    content_type: content_type.to_string(),
                    metadata: metadata.clone(),
                },
            );
            Ok(PutOutcome {
                etag: Some("\"etag-new\"".to_string()),
            })
        }
    }

    fn config() -> Config {
        let mut config = Config::disabled();
        config.enabled = true;
        config.prefix = "tutofact".to_string();
        config.bucket = "tutofact-bucket".to_string();
        config
    }

    fn row(kind: ArtifactKind, source_path: &str, hash: &str, size: i64) -> ArchiveRow {
        let now = Utc::now();
        ArchiveRow {
            id: "archive-1".to_string(),
            tenant_id: "tenant-1".to_string(),
            entity_type: "FISCAL_EMISSION".to_string(),
            entity_id: "emission-1".to_string(),
            environment: "PRODUCTION".to_string(),
            issuer_ruc: "20608856197".to_string(),
            document_type: "01".to_string(),
            series: "F001".to_string(),
            number: 123,
            artifact_kind: kind.as_str().to_string(),
            source_path: source_path.to_string(),
            source_hash: hash.to_string(),
            source_size: size,
            status: "RUNNING".to_string(),
            attempt_count: 1,
            max_attempts: 8,
            available_at: now,
            locked_by: Some("worker".to_string()),
            locked_until: Some(now),
            bucket: None,
            object_key: None,
            etag: None,
            archived_size: None,
            archived_at: None,
            last_error_code: None,
            last_error_message: None,
            created_at: now,
            updated_at: now,
        }
    }

    fn write_file(root: &std::path::Path, relative: &str, bytes: &[u8]) -> String {
        let target = root.join(relative);
        std::fs::create_dir_all(target.parent().unwrap()).unwrap();
        std::fs::write(&target, bytes).unwrap();
        sha256_hex(bytes)
    }

    fn temp_root() -> std::path::PathBuf {
        std::env::temp_dir().join(format!("r2-archiver-pipeline-{}", uuid::Uuid::new_v4()))
    }

    fn zip_with_xml(xml: &[u8]) -> Vec<u8> {
        let mut cursor = Cursor::new(Vec::new());
        {
            let mut writer = zip::ZipWriter::new(&mut cursor);
            let options = zip::write::SimpleFileOptions::default();
            writer
                .start_file("R-20608856197-01-F001-00000123.xml", options)
                .unwrap();
            writer.write_all(xml).unwrap();
            writer.finish().unwrap();
        }
        cursor.into_inner()
    }

    #[tokio::test]
    async fn puts_valid_xml_pdf_and_cdr_with_metadata_and_canonical_keys() {
        let root = temp_root();
        let storage = Storage::new(&root);
        let config = config();
        let (store, state) = FakeStore::new();

        let xml = b"<Invoice><ID>F001-00000123</ID></Invoice>";
        let xml_rel = "storage/sunat/xml/20608856197/01/F001-00000123/a.xml";
        let xml_hash = write_file(&root, xml_rel, xml);
        let xml_row = row(ArtifactKind::Xml, xml_rel, &xml_hash, xml.len() as i64);
        let info = process_artifact_async(&storage, &config, &xml_row, "body-plus", &store)
            .await
            .unwrap();
        assert_eq!(
            info.object_key,
            "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/xml/20608856197-01-F001-00000123.xml"
        );
        assert_eq!(info.bucket, "tutofact-bucket");
        assert_eq!(info.archived_size, xml.len() as i64);

        {
            let state = state.lock().unwrap();
            let stored = state.objects.get(&info.object_key).unwrap();
            assert_eq!(stored.content_type, "application/xml");
            assert_eq!(stored.bytes, xml);
            assert_eq!(stored.metadata.get("tenant-id").unwrap(), "tenant-1");
            assert_eq!(stored.metadata.get("tenant-slug").unwrap(), "body-plus");
            assert_eq!(stored.metadata.get("issuer-ruc").unwrap(), "20608856197");
            assert_eq!(stored.metadata.get("document-type").unwrap(), "01");
            assert_eq!(stored.metadata.get("series").unwrap(), "F001");
            assert_eq!(stored.metadata.get("number").unwrap(), "123");
            assert_eq!(stored.metadata.get("artifact-kind").unwrap(), "XML");
            assert_eq!(stored.metadata.get("source-sha256").unwrap(), &xml_hash);
        }

        let pdf = b"%PDF-1.4\nminimal";
        let pdf_rel = "storage/sunat/pdf/20608856197/01/F001-00000123/a.pdf";
        let pdf_hash = write_file(&root, pdf_rel, pdf);
        let pdf_row = row(ArtifactKind::Pdf, pdf_rel, &pdf_hash, pdf.len() as i64);
        let pdf_info = process_artifact_async(&storage, &config, &pdf_row, "body-plus", &store)
            .await
            .unwrap();
        assert!(pdf_info.object_key.contains("/pdf/"));
        assert_eq!(pdf_info.object_key.rsplit('.').next(), Some("pdf"));

        let cdr_xml = b"<ApplicationResponse><ResponseCode>0</ResponseCode></ApplicationResponse>";
        let cdr_zip = zip_with_xml(cdr_xml);
        let cdr_rel = "storage/sunat/cdr/20608856197/01/F001-00000123/a.zip";
        let cdr_hash = write_file(&root, cdr_rel, &cdr_zip);
        let cdr_row = row(ArtifactKind::Cdr, cdr_rel, &cdr_hash, cdr_zip.len() as i64);
        let cdr_info = process_artifact_async(&storage, &config, &cdr_row, "body-plus", &store)
            .await
            .unwrap();
        assert!(cdr_info.object_key.ends_with(".cdr.xml"));
        assert_eq!(cdr_info.archived_size, cdr_xml.len() as i64);
        let state = state.lock().unwrap();
        let stored_cdr = state.objects.get(&cdr_info.object_key).unwrap();
        assert_eq!(stored_cdr.bytes, cdr_xml);
        assert_eq!(stored_cdr.content_type, "application/xml");
        assert!(!stored_cdr.bytes.starts_with(b"PK"));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[tokio::test]
    async fn existing_object_with_same_hash_and_size_is_not_uploaded_again() {
        let root = temp_root();
        let storage = Storage::new(&root);
        let config = config();
        let (store, state) = FakeStore::new();
        let xml = b"<Invoice><ID>F001-00000123</ID></Invoice>";
        let rel = "storage/sunat/xml/20608856197/01/F001-00000123/a.xml";
        let hash = write_file(&root, rel, xml);
        let archive_row = row(ArtifactKind::Xml, rel, &hash, xml.len() as i64);

        let first = process_artifact_async(&storage, &config, &archive_row, "body-plus", &store)
            .await
            .unwrap();
        assert_eq!(state.lock().unwrap().put_calls, 1);
        let second = process_artifact_async(&storage, &config, &archive_row, "body-plus", &store)
            .await
            .unwrap();
        assert_eq!(state.lock().unwrap().put_calls, 1);
        assert_eq!(first.object_key, second.object_key);
        assert_eq!(second.etag.as_deref(), Some("\"etag-existing\""));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[tokio::test]
    async fn source_hash_mismatch_fails_permanently_without_upload() {
        let root = temp_root();
        let storage = Storage::new(&root);
        let config = config();
        let (store, state) = FakeStore::new();
        let pdf = b"%PDF-1.4\nminimal";
        let rel = "storage/sunat/pdf/20608856197/01/F001-00000123/a.pdf";
        write_file(&root, rel, pdf);
        let archive_row = row(ArtifactKind::Pdf, rel, &"0".repeat(64), pdf.len() as i64);

        let error = process_artifact_async(&storage, &config, &archive_row, "body-plus", &store)
            .await
            .unwrap_err();
        assert_eq!(error.kind, FailureKind::Permanent);
        assert_eq!(error.code, "SOURCE_HASH_MISMATCH");
        let state = state.lock().unwrap();
        assert_eq!(state.put_calls, 0);
        assert_eq!(state.head_calls, 0);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[tokio::test]
    async fn transient_store_errors_are_classified_for_retry() {
        let root = temp_root();
        let storage = Storage::new(&root);
        let config = config();
        let (mut store, _) = FakeStore::new();
        store.forced_put_error = Some(StoreError::transient("S3_TIMEOUT", "timeout de red"));
        let xml = b"<Invoice/>";
        let rel = "storage/sunat/xml/20608856197/01/F001-00000123/a.xml";
        let hash = write_file(&root, rel, xml);
        let archive_row = row(ArtifactKind::Xml, rel, &hash, xml.len() as i64);

        let error = process_artifact_async(&storage, &config, &archive_row, "body-plus", &store)
            .await
            .unwrap_err();
        assert_eq!(error.kind, FailureKind::Transient);
        assert_eq!(error.code, "S3_TIMEOUT");
        let _ = std::fs::remove_dir_all(&root);
    }
}
