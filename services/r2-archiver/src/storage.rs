use std::path::{Component, Path, PathBuf};

use sha2::{Digest, Sha256};
use thiserror::Error;

use crate::cdr::{extract_cdr_xml, validate_basic_xml, CdrError};
use crate::model::ArtifactKind;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ArtifactError {
    #[error("ruta de artefacto invalida")]
    InvalidPath,
    #[error("artefacto local no encontrado")]
    SourceMissing,
    #[error("no se pudo leer el artefacto local")]
    ReadError,
    #[error("hash o tamano del artefacto no coincide")]
    SourceMismatch,
    #[error("PDF invalido")]
    InvalidPdf,
    #[error("XML invalido")]
    InvalidXml,
    #[error("CDR invalido")]
    InvalidCdr(CdrError),
}

impl ArtifactError {
    pub fn code(&self) -> &'static str {
        match self {
            Self::InvalidPath => "INVALID_PATH",
            Self::SourceMissing => "SOURCE_MISSING",
            Self::ReadError => "SOURCE_READ_ERROR",
            Self::SourceMismatch => "SOURCE_HASH_MISMATCH",
            Self::InvalidPdf => "INVALID_PDF",
            Self::InvalidXml => "INVALID_XML",
            Self::InvalidCdr(CdrError::InvalidZip) => "INVALID_CDR_ZIP",
            Self::InvalidCdr(CdrError::MissingXml) => "CDR_XML_MISSING",
            Self::InvalidCdr(CdrError::AmbiguousXml) => "CDR_XML_AMBIGUOUS",
            Self::InvalidCdr(CdrError::InvalidXml) => "CDR_XML_INVALID",
            Self::InvalidCdr(CdrError::TooLarge) => "CDR_XML_TOO_LARGE",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct PreparedContent {
    pub bytes: Vec<u8>,
    pub content_type: &'static str,
    pub source_hash: String,
}

#[derive(Clone, Debug)]
pub struct Storage {
    root: PathBuf,
}

impl Storage {
    pub fn new(root: impl Into<PathBuf>) -> Self {
        Self { root: root.into() }
    }

    pub fn root(&self) -> &Path {
        &self.root
    }

    pub fn resolve(&self, relative: &str) -> Result<PathBuf, ArtifactError> {
        let relative = relative.trim();
        if relative.is_empty() || relative.contains('\0') {
            return Err(ArtifactError::InvalidPath);
        }
        let relative_path = Path::new(relative);
        if relative_path.is_absolute() {
            return Err(ArtifactError::InvalidPath);
        }
        for component in relative_path.components() {
            match component {
                Component::Normal(_) | Component::CurDir => {}
                _ => return Err(ArtifactError::InvalidPath),
            }
        }
        let base = self.root.join("storage").join("sunat");
        let base = base.canonicalize().map_err(|_| ArtifactError::SourceMissing)?;
        let candidate = self.root.join(relative_path);
        let candidate = candidate
            .canonicalize()
            .map_err(|_| ArtifactError::SourceMissing)?;
        if !candidate.starts_with(&base) {
            return Err(ArtifactError::InvalidPath);
        }
        let metadata = std::fs::metadata(&candidate).map_err(|_| ArtifactError::SourceMissing)?;
        if !metadata.is_file() {
            return Err(ArtifactError::InvalidPath);
        }
        Ok(candidate)
    }

    pub fn read_bytes(&self, relative: &str) -> Result<Vec<u8>, ArtifactError> {
        let path = self.resolve(relative)?;
        std::fs::read(path).map_err(|_| ArtifactError::ReadError)
    }

    pub fn hash_existing(&self, relative: &str) -> Result<(String, i64), ArtifactError> {
        let bytes = self.read_bytes(relative)?;
        Ok((sha256_hex(&bytes), bytes.len() as i64))
    }

    /// Resolves, verifies source hash/size and validates the upload payload.
    pub fn prepare(
        &self,
        relative: &str,
        kind: ArtifactKind,
        expected_hash: &str,
        expected_size: i64,
    ) -> Result<PreparedContent, ArtifactError> {
        let source = self.read_bytes(relative)?;
        let computed = sha256_hex(&source);
        if computed != expected_hash.to_ascii_lowercase() || source.len() as i64 != expected_size {
            return Err(ArtifactError::SourceMismatch);
        }
        match kind {
            ArtifactKind::Pdf => {
                if !source.starts_with(b"%PDF-") {
                    return Err(ArtifactError::InvalidPdf);
                }
                Ok(PreparedContent {
                    bytes: source,
                    content_type: "application/pdf",
                    source_hash: computed,
                })
            }
            ArtifactKind::Xml => {
                validate_basic_xml(&source).map_err(|_| ArtifactError::InvalidXml)?;
                Ok(PreparedContent {
                    bytes: source,
                    content_type: "application/xml",
                    source_hash: computed,
                })
            }
            ArtifactKind::Cdr => {
                let xml = extract_cdr_xml(&source).map_err(ArtifactError::InvalidCdr)?;
                Ok(PreparedContent {
                    bytes: xml,
                    content_type: "application/xml",
                    source_hash: computed,
                })
            }
        }
    }
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex::encode(hasher.finalize())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};

    fn write_fixture(root: &Path, relative: &str, bytes: &[u8]) -> String {
        let target = root.join(relative);
        std::fs::create_dir_all(target.parent().unwrap()).unwrap();
        std::fs::write(&target, bytes).unwrap();
        sha256_hex(bytes)
    }

    fn make_cdr_zip(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut cursor = Cursor::new(Vec::new());
        {
            let mut writer = zip::ZipWriter::new(&mut cursor);
            let options = zip::write::SimpleFileOptions::default();
            for (name, content) in entries {
                writer.start_file(*name, options).unwrap();
                writer.write_all(content).unwrap();
            }
            writer.finish().unwrap();
        }
        cursor.into_inner()
    }

    #[test]
    fn validates_pdf_header_and_source_hash_size() {
        let root = std::env::temp_dir().join(format!("r2-archiver-test-{}", uuid::Uuid::new_v4()));
        let relative = "storage/sunat/pdf/20608856197/01/F001-1/a.pdf";
        let hash = write_fixture(&root, relative, b"%PDF-1.4\nbody");
        let storage = Storage::new(&root);

        let prepared = storage
            .prepare(relative, ArtifactKind::Pdf, &hash, 13)
            .unwrap();
        assert_eq!(prepared.content_type, "application/pdf");
        assert_eq!(prepared.bytes, b"%PDF-1.4\nbody");

        assert_eq!(
            storage
                .prepare(relative, ArtifactKind::Pdf, &"0".repeat(64), 13)
                .unwrap_err()
                .code(),
            "SOURCE_HASH_MISMATCH"
        );
        assert_eq!(
            storage
                .prepare(relative, ArtifactKind::Pdf, &hash, 12)
                .unwrap_err()
                .code(),
            "SOURCE_HASH_MISMATCH"
        );

        let bad_relative = "storage/sunat/pdf/20608856197/01/F001-1/bad.pdf";
        let bad_hash = write_fixture(&root, bad_relative, b"not a pdf");
        assert_eq!(
            storage
                .prepare(bad_relative, ArtifactKind::Pdf, &bad_hash, 9)
                .unwrap_err()
                .code(),
            "INVALID_PDF"
        );
        assert_eq!(
            storage.resolve("../escape.txt").unwrap_err().code(),
            "INVALID_PATH"
        );
        assert_eq!(
            storage
                .resolve("/etc/passwd")
                .unwrap_err()
                .code(),
            "INVALID_PATH"
        );
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn extracts_cdr_xml_and_never_uploads_zip() {
        let root = std::env::temp_dir().join(format!("r2-archiver-test-{}", uuid::Uuid::new_v4()));
        let relative = "storage/sunat/cdr/20608856197/01/F001-1/a.zip";
        let zip = make_cdr_zip(&[(
            "R-20608856197-01-F001-1.xml",
            CDR_XML_FOR_TEST.as_bytes(),
        )]);
        let hash = write_fixture(&root, relative, &zip);
        let storage = Storage::new(&root);

        let prepared = storage
            .prepare(relative, ArtifactKind::Cdr, &hash, zip.len() as i64)
            .unwrap();
        assert_eq!(prepared.bytes, CDR_XML_FOR_TEST.as_bytes());
        assert_eq!(prepared.content_type, "application/xml");
        assert!(!prepared.bytes.starts_with(b"PK"));
        let _ = std::fs::remove_dir_all(&root);
    }

    const CDR_XML_FOR_TEST: &str =
        "<ApplicationResponse><ResponseCode>0</ResponseCode></ApplicationResponse>";
}
