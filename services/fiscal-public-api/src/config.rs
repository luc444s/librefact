use std::env;

use thiserror::Error;
use url::Url;

#[derive(Debug, Error, PartialEq, Eq)]
pub enum ConfigError {
    #[error("falta la variable de entorno {0}")]
    Missing(&'static str),
    #[error("valor invalido para {0}")]
    Invalid(&'static str),
}

#[derive(Clone)]
pub struct Config {
    pub database_url: String,
    pub public_base_url: String,
    pub recaptcha_site_key: String,
    pub recaptcha_secret_key: String,
    pub recaptcha_min_score: f64,
    pub bind: String,
}

impl std::fmt::Debug for Config {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("Config")
            .field("database_url", &"<redacted>")
            .field("public_base_url", &self.public_base_url)
            .field("recaptcha_site_key", &self.recaptcha_site_key)
            .field("recaptcha_secret_key", &"<redacted>")
            .field("recaptcha_min_score", &self.recaptcha_min_score)
            .field("bind", &self.bind)
            .finish()
    }
}

impl Config {
    pub fn from_env() -> Result<Self, ConfigError> {
        let database_url = env::var("LIBREFACT_DATABASE_URL")
            .ok()
            .filter(|value| !value.trim().is_empty())
            .or_else(|| {
                env::var("DATABASE_URL")
                    .ok()
                    .filter(|value| !value.trim().is_empty())
            })
            .ok_or(ConfigError::Missing("LIBREFACT_DATABASE_URL"))?;

        let public_base_raw = env::var("LIBREFACT_R2_PUBLIC_BASE_URL")
            .ok()
            .map(|value| value.trim().to_string())
            .filter(|value| !value.is_empty())
            .ok_or(ConfigError::Missing("LIBREFACT_R2_PUBLIC_BASE_URL"))?;
        let public_base_url = validate_public_base(&public_base_raw)?;

        let recaptcha_site_key = env::var("LIBREFACT_RECAPTCHA_SITE_KEY")
            .ok()
            .map(|value| value.trim().to_string())
            .filter(|value| !value.is_empty())
            .ok_or(ConfigError::Missing("LIBREFACT_RECAPTCHA_SITE_KEY"))?;
        let recaptcha_secret_key = env::var("LIBREFACT_RECAPTCHA_SECRET_KEY")
            .ok()
            .map(|value| value.trim().to_string())
            .filter(|value| !value.is_empty())
            .ok_or(ConfigError::Missing("LIBREFACT_RECAPTCHA_SECRET_KEY"))?;
        let recaptcha_min_score = env::var("LIBREFACT_RECAPTCHA_MIN_SCORE")
            .ok()
            .map(|value| value.trim().to_string())
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| "0.5".to_string())
            .parse::<f64>()
            .ok()
            .filter(|value| value.is_finite() && (0.0..=1.0).contains(value))
            .ok_or(ConfigError::Invalid("LIBREFACT_RECAPTCHA_MIN_SCORE"))?;

        let bind = env::var("LIBREFACT_FISCAL_PUBLIC_BIND")
            .ok()
            .map(|value| value.trim().to_string())
            .filter(|value| !value.is_empty())
            .unwrap_or_else(|| "127.0.0.1:9119".to_string());

        Ok(Self {
            database_url,
            public_base_url,
            recaptcha_site_key,
            recaptcha_secret_key,
            recaptcha_min_score,
            bind,
        })
    }

    pub fn normalized_database_url(&self) -> String {
        self.database_url
            .replace("postgresql+psycopg://", "postgresql://")
            .replace("postgresql://", "postgres://")
    }
}

fn validate_public_base(raw: &str) -> Result<String, ConfigError> {
    let trimmed = raw.trim().trim_end_matches('/');
    let parsed = Url::parse(trimmed)
        .map_err(|_| ConfigError::Invalid("LIBREFACT_R2_PUBLIC_BASE_URL"))?;
    if parsed.scheme() != "https"
        || parsed.host_str().is_none()
        || parsed.query().is_some()
        || parsed.fragment().is_some()
        || !parsed.username().is_empty()
        || parsed.password().is_some()
    {
        return Err(ConfigError::Invalid("LIBREFACT_R2_PUBLIC_BASE_URL"));
    }
    Ok(trimmed.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex;

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    fn clear_env() {
        for name in [
            "LIBREFACT_DATABASE_URL",
            "DATABASE_URL",
            "LIBREFACT_R2_PUBLIC_BASE_URL",
            "LIBREFACT_RECAPTCHA_SITE_KEY",
            "LIBREFACT_RECAPTCHA_SECRET_KEY",
            "LIBREFACT_RECAPTCHA_MIN_SCORE",
            "LIBREFACT_FISCAL_PUBLIC_BIND",
        ] {
            env::remove_var(name);
        }
    }

    #[test]
    fn fails_closed_without_required_configuration() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Missing("LIBREFACT_DATABASE_URL")
        );
        env::set_var("DATABASE_URL", "postgres://u:p@db/librefact");
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Missing("LIBREFACT_R2_PUBLIC_BASE_URL")
        );
        env::set_var("LIBREFACT_R2_PUBLIC_BASE_URL", "https://fiscal.systutor.com");
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Missing("LIBREFACT_RECAPTCHA_SITE_KEY")
        );
        env::set_var("LIBREFACT_RECAPTCHA_SITE_KEY", "site-key");
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Missing("LIBREFACT_RECAPTCHA_SECRET_KEY")
        );
    }

    #[test]
    fn parses_fallback_database_url_and_strips_trailing_slash() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        env::set_var(
            "DATABASE_URL",
            "postgresql+psycopg://u:secret@db/librefact",
        );
        env::set_var("LIBREFACT_R2_PUBLIC_BASE_URL", "https://fiscal.systutor.com/");
        env::set_var("LIBREFACT_RECAPTCHA_SITE_KEY", "site-key");
        env::set_var("LIBREFACT_RECAPTCHA_SECRET_KEY", "super-secret-recaptcha");
        let config = Config::from_env().unwrap();
        assert_eq!(config.public_base_url, "https://fiscal.systutor.com");
        assert_eq!(
            config.normalized_database_url(),
            "postgres://u:secret@db/librefact"
        );
        assert_eq!(config.bind, "127.0.0.1:9119");
        assert_eq!(config.recaptcha_min_score, 0.5);
        let debug = format!("{config:?}");
        assert!(!debug.contains("super-secret-recaptcha"));
        assert!(!debug.contains("u:secret"));
    }

    #[test]
    fn rejects_non_https_public_base() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        env::set_var("LIBREFACT_DATABASE_URL", "postgres://u:p@db/librefact");
        env::set_var("LIBREFACT_R2_PUBLIC_BASE_URL", "http://fiscal.systutor.com");
        env::set_var("LIBREFACT_RECAPTCHA_SITE_KEY", "site-key");
        env::set_var("LIBREFACT_RECAPTCHA_SECRET_KEY", "secret");
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Invalid("LIBREFACT_R2_PUBLIC_BASE_URL")
        );
    }

    #[test]
    fn rejects_invalid_recaptcha_min_score() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        env::set_var("LIBREFACT_DATABASE_URL", "postgres://u:p@db/librefact");
        env::set_var("LIBREFACT_R2_PUBLIC_BASE_URL", "https://fiscal.systutor.com");
        env::set_var("LIBREFACT_RECAPTCHA_SITE_KEY", "site-key");
        env::set_var("LIBREFACT_RECAPTCHA_SECRET_KEY", "secret");
        for invalid in ["-0.1", "1.1", "nan", "abc"] {
            env::set_var("LIBREFACT_RECAPTCHA_MIN_SCORE", invalid);
            assert_eq!(
                Config::from_env().unwrap_err(),
                ConfigError::Invalid("LIBREFACT_RECAPTCHA_MIN_SCORE")
            );
        }
    }
}
