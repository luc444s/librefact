use thiserror::Error;

use crate::model::ArtifactKind;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum KeyError {
    #[error("prefijo invalido")]
    InvalidPrefix,
    #[error("slug de tenant invalido")]
    InvalidSlug,
    #[error("entorno fiscal invalido")]
    InvalidEnvironment,
    #[error("RUC invalido")]
    InvalidRuc,
    #[error("tipo de documento fiscal invalido")]
    InvalidDocumentType,
    #[error("serie invalida")]
    InvalidSeries,
    #[error("numero invalido")]
    InvalidNumber,
    #[error("tipo de artefacto invalido")]
    InvalidKind,
}

pub fn normalize_environment(value: &str) -> Result<String, KeyError> {
    let normalized = value.trim().to_ascii_uppercase();
    match normalized.as_str() {
        "BETA" | "PRODUCTION" => Ok(normalized),
        _ => Err(KeyError::InvalidEnvironment),
    }
}

pub fn normalize_document_type(value: &str) -> Result<String, KeyError> {
    let trimmed = value.trim();
    let candidate = if trimmed.len() == 1 && trimmed.chars().all(|c| c.is_ascii_digit()) {
        format!("0{trimmed}")
    } else {
        trimmed.to_string()
    };
    match candidate.as_str() {
        "01" | "03" | "07" | "08" => Ok(candidate),
        _ => Err(KeyError::InvalidDocumentType),
    }
}

pub fn validate_slug(value: &str) -> Result<String, KeyError> {
    let slug = value.trim();
    if slug.is_empty()
        || slug == "."
        || slug == ".."
        || slug.contains('/')
        || slug.contains('\\')
        || slug.chars().any(|c| c.is_control())
    {
        return Err(KeyError::InvalidSlug);
    }
    Ok(slug.to_string())
}

pub fn validate_ruc(value: &str) -> Result<String, KeyError> {
    let ruc = value.trim();
    if ruc.len() != 11 || !ruc.chars().all(|c| c.is_ascii_digit()) {
        return Err(KeyError::InvalidRuc);
    }
    Ok(ruc.to_string())
}

pub fn normalize_series(value: &str) -> Result<String, KeyError> {
    let series = value.trim().to_ascii_uppercase();
    if series.is_empty()
        || series.len() > 4
        || !series.chars().all(|c| c.is_ascii_alphanumeric())
    {
        return Err(KeyError::InvalidSeries);
    }
    Ok(series)
}

pub fn normalize_number(value: i32) -> Result<u32, KeyError> {
    if value <= 0 {
        return Err(KeyError::InvalidNumber);
    }
    Ok(value as u32)
}

/// Builds the deterministic R2 object key:
/// `{prefix}/{slug}/{environment}/{ruc}/{doc_type}/{series}-{number:08}/{artifact}/{filename}`
pub fn build_object_key(
    prefix: &str,
    tenant_slug: &str,
    environment: &str,
    issuer_ruc: &str,
    document_type: &str,
    series: &str,
    number: i32,
    kind: ArtifactKind,
) -> Result<String, KeyError> {
    let prefix = prefix.trim().trim_matches('/');
    if prefix.is_empty()
        || prefix
            .split('/')
            .any(|part| part.is_empty() || part == "." || part == "..")
    {
        return Err(KeyError::InvalidPrefix);
    }
    let slug = validate_slug(tenant_slug)?;
    let environment = normalize_environment(environment)?;
    let ruc = validate_ruc(issuer_ruc)?;
    let doc_type = normalize_document_type(document_type)?;
    let series = normalize_series(series)?;
    let number = normalize_number(number)?;
    let filename = normalize_remote_filename(
        kind,
        &ruc,
        &doc_type,
        &series,
        number,
        None,
    );
    Ok(format!(
        "{prefix}/{slug}/{environment}/{ruc}/{doc_type}/{series}-{number:08}/{artifact}/{filename}",
        artifact = kind.key_segment()
    ))
}

/// Canonical remote filename; preserves padding only while remaining
/// deterministic for a given fiscal identity.
pub fn normalize_remote_filename(
    kind: ArtifactKind,
    ruc: &str,
    document_type: &str,
    series: &str,
    number: u32,
    local_filename: Option<&str>,
) -> String {
    let _ = local_filename;
    let rendered_number = format!("{number:08}");
    format!(
        "{ruc}-{document_type}-{series}-{rendered_number}.{}",
        kind.extension()
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn key_uses_tenant_slug_and_padded_fiscal_identity() {
        let key = build_object_key(
            "tutofact",
            "body-plus",
            "production",
            "20608856197",
            "1",
            "f001",
            123,
            ArtifactKind::Pdf,
        )
        .unwrap();
        assert_eq!(
            key,
            "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/pdf/20608856197-01-F001-00000123.pdf"
        );
        let xml = build_object_key(
            "tutofact",
            "body-plus",
            "PRODUCTION",
            "20608856197",
            "01",
            "F001",
            123,
            ArtifactKind::Xml,
        )
        .unwrap();
        assert_eq!(
            xml,
            "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/xml/20608856197-01-F001-00000123.xml"
        );
        let cdr = build_object_key(
            "tutofact",
            "body-plus",
            "PRODUCTION",
            "20608856197",
            "01",
            "F001",
            123,
            ArtifactKind::Cdr,
        )
        .unwrap();
        assert_eq!(
            cdr,
            "tutofact/body-plus/PRODUCTION/20608856197/01/F001-00000123/cdr/20608856197-01-F001-00000123.cdr.xml"
        );
    }

    #[test]
    fn key_supports_notes_and_custom_prefix() {
        let key = build_object_key(
            "custom/prefix/",
            "acme",
            "BETA",
            "20123456789",
            "07",
            "fc01",
            7,
            ArtifactKind::Xml,
        )
        .unwrap();
        assert_eq!(
            key,
            "custom/prefix/acme/BETA/20123456789/07/FC01-00000007/xml/20123456789-07-FC01-00000007.xml"
        );
    }

    #[test]
    fn key_rejects_traversal_and_invalid_identities() {
        assert_eq!(
            build_object_key(
                "tutofact",
                "../evil",
                "PRODUCTION",
                "20608856197",
                "01",
                "F001",
                1,
                ArtifactKind::Pdf
            ),
            Err(KeyError::InvalidSlug)
        );
        assert_eq!(
            build_object_key(
                "tutofact",
                "body-plus",
                "PRODUCTION",
                "123",
                "01",
                "F001",
                1,
                ArtifactKind::Pdf
            ),
            Err(KeyError::InvalidRuc)
        );
        assert_eq!(normalize_document_type("99"), Err(KeyError::InvalidDocumentType));
        assert_eq!(normalize_environment("sandbox"), Err(KeyError::InvalidEnvironment));
        assert_eq!(normalize_number(0), Err(KeyError::InvalidNumber));
    }

    #[test]
    fn cdr_filename_always_ends_with_cdr_xml() {
        let name = normalize_remote_filename(
            ArtifactKind::Cdr,
            "20608856197",
            "01",
            "F001",
            123,
            Some("20608856197-01-F001-00000123.zip"),
        );
        assert_eq!(name, "20608856197-01-F001-00000123.cdr.xml");
        assert!(!name.ends_with(".zip"));
    }
}
