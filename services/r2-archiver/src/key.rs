use thiserror::Error;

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
    #[error("token publico invalido")]
    InvalidPublicToken,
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

/// Builds the opaque public object key served at ``{public_base_url}/d/{token}``.
/// The token is a 32-character lowercase hexadecimal identifier (128 bits).
pub fn build_public_object_key(public_token: &str) -> Result<String, KeyError> {
    let token = validate_public_token(public_token)?;
    Ok(format!("d/{token}"))
}

pub fn validate_public_token(value: &str) -> Result<String, KeyError> {
    let token = value.trim().to_ascii_lowercase();
    if token.len() != 32 || !token.bytes().all(|byte| byte.is_ascii_hexdigit()) {
        return Err(KeyError::InvalidPublicToken);
    }
    Ok(token)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn public_key_is_opaque_d_token_without_extension() {
        let key = build_public_object_key("0123456789ABCDEF0123456789abcdef").unwrap();
        assert_eq!(key, "d/0123456789abcdef0123456789abcdef");
        assert!(!key.ends_with(".xml"));
        assert!(!key.ends_with(".pdf"));
    }

    #[test]
    fn invalid_public_tokens_are_rejected() {
        assert_eq!(
            build_public_object_key("short"),
            Err(KeyError::InvalidPublicToken)
        );
        assert_eq!(
            build_public_object_key("../0123456789abcdef0123456789abcdef"),
            Err(KeyError::InvalidPublicToken)
        );
        assert_eq!(
            build_public_object_key("zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz"),
            Err(KeyError::InvalidPublicToken)
        );
    }

    #[test]
    fn fiscal_validators_still_reject_invalid_identities() {
        assert_eq!(validate_slug("../evil"), Err(KeyError::InvalidSlug));
        assert_eq!(validate_ruc("123"), Err(KeyError::InvalidRuc));
        assert_eq!(normalize_document_type("99"), Err(KeyError::InvalidDocumentType));
        assert_eq!(normalize_environment("sandbox"), Err(KeyError::InvalidEnvironment));
        assert_eq!(normalize_number(0), Err(KeyError::InvalidNumber));
    }
}
