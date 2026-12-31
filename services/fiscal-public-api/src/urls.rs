/// Builds `{base}/d/{token}` only for an HTTPS base and a 32-hex token.
pub fn build_artifact_url(base: &str, token: &str) -> Option<String> {
    if !is_valid_public_token(token) {
        return None;
    }
    let trimmed = base.trim().trim_end_matches('/');
    if !trimmed.starts_with("https://") {
        return None;
    }
    let remainder = &trimmed["https://".len()..];
    if remainder.is_empty() || remainder.contains('?') || remainder.contains('#') {
        return None;
    }
    Some(format!("{trimmed}/d/{token}"))
}

pub fn is_valid_public_token(token: &str) -> bool {
    token.len() == 32 && token.bytes().all(|byte| byte.is_ascii_hexdigit())
}

#[cfg(test)]
mod tests {
    use super::*;

    const TOKEN: &str = "7f2c9a4e81b63d205ac894f16e7b302d";

    #[test]
    fn builds_urls_with_configured_https_base() {
        assert_eq!(
            build_artifact_url("https://fiscal.systutor.com", TOKEN).as_deref(),
            Some("https://fiscal.systutor.com/d/7f2c9a4e81b63d205ac894f16e7b302d")
        );
        assert_eq!(
            build_artifact_url("https://fiscal.systutor.com/", TOKEN).as_deref(),
            Some("https://fiscal.systutor.com/d/7f2c9a4e81b63d205ac894f16e7b302d")
        );
    }

    #[test]
    fn rejects_insecure_base_and_invalid_tokens() {
        assert!(build_artifact_url("http://fiscal.systutor.com", TOKEN).is_none());
        assert!(build_artifact_url("https://fiscal.systutor.com", "short").is_none());
        assert!(build_artifact_url("https://fiscal.systutor.com", &"z".repeat(32)).is_none());
        assert!(build_artifact_url(
            "https://fiscal.systutor.com",
            "7F2C9A4E81B63D205AC894F16E7B302D"
        )
        .is_some());
        assert!(build_artifact_url("https://fiscal.systutor.com?x=1", TOKEN).is_none());
        assert!(build_artifact_url("https://fiscal.systutor.com#x", TOKEN).is_none());
    }
}
