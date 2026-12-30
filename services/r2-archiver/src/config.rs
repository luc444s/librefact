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

#[derive(Clone, Debug)]
pub struct Config {
    pub enabled: bool,
    pub database_url: String,
    pub endpoint: String,
    pub bucket: String,
    pub access_key_id: String,
    pub secret_access_key: String,
    pub public_base_url: String,
    pub region: String,
    pub prefix: String,
    pub concurrency: usize,
    pub poll_interval_ms: u64,
    pub lease_seconds: i64,
    pub max_attempts: i32,
    pub health_bind: String,
}

impl Config {
    pub fn disabled() -> Self {
        Self {
            enabled: false,
            database_url: String::new(),
            endpoint: String::new(),
            bucket: String::new(),
            access_key_id: String::new(),
            secret_access_key: String::new(),
            public_base_url: String::new(),
            region: "auto".to_string(),
            prefix: "tutofact".to_string(),
            concurrency: 4,
            poll_interval_ms: 1000,
            lease_seconds: 60,
            max_attempts: 8,
            health_bind: "127.0.0.1:9118".to_string(),
        }
    }

    pub fn from_env() -> Result<Self, ConfigError> {
        let raw_flag = env::var("LIBREFACT_R2_ARCHIVE_ENABLED")
            .unwrap_or_else(|_| "false".to_string());
        let enabled = parse_flag(&raw_flag)?;
        if !enabled {
            return Ok(Self::disabled());
        }

        let database_url = env::var("LIBREFACT_DATABASE_URL")
            .ok()
            .filter(|value| !value.trim().is_empty())
            .or_else(|| {
                env::var("DATABASE_URL")
                    .ok()
                    .filter(|value| !value.trim().is_empty())
            })
            .ok_or(ConfigError::Missing("LIBREFACT_DATABASE_URL"))?;

        let endpoint_raw = required("LIBREFACT_R2_ENDPOINT")?;
        let endpoint = validate_endpoint(&endpoint_raw)?;
        let bucket = required("LIBREFACT_R2_BUCKET")?;
        if !valid_segment(&bucket) {
            return Err(ConfigError::Invalid("LIBREFACT_R2_BUCKET"));
        }
        let access_key_id = required("LIBREFACT_R2_ACCESS_KEY_ID")?;
        let secret_access_key = required("LIBREFACT_R2_SECRET_ACCESS_KEY")?;
        let public_base_url =
            validate_public_base(&required("LIBREFACT_R2_PUBLIC_BASE_URL")?)?;

        let region = optional("LIBREFACT_R2_REGION", "auto")?;
        if region.trim().is_empty() {
            return Err(ConfigError::Invalid("LIBREFACT_R2_REGION"));
        }
        let prefix = optional("LIBREFACT_R2_PREFIX", "tutofact")?;
        let prefix = prefix.trim().trim_matches('/').to_string();
        if prefix.is_empty() || prefix.split('/').any(|part| !valid_segment(part)) {
            return Err(ConfigError::Invalid("LIBREFACT_R2_PREFIX"));
        }

        let concurrency = parse_usize("LIBREFACT_R2_CONCURRENCY", 4)?;
        let poll_interval_ms = parse_u64("LIBREFACT_R2_POLL_INTERVAL_MS", 1000)?;
        let lease_seconds = parse_i64("LIBREFACT_R2_LEASE_SECONDS", 60)?;
        let max_attempts = parse_i32("LIBREFACT_R2_MAX_ATTEMPTS", 8)?;
        let health_bind = optional("LIBREFACT_R2_HEALTH_BIND", "127.0.0.1:9118")?;
        if concurrency == 0 {
            return Err(ConfigError::Invalid("LIBREFACT_R2_CONCURRENCY"));
        }
        if poll_interval_ms == 0 {
            return Err(ConfigError::Invalid("LIBREFACT_R2_POLL_INTERVAL_MS"));
        }
        if lease_seconds <= 0 {
            return Err(ConfigError::Invalid("LIBREFACT_R2_LEASE_SECONDS"));
        }
        if max_attempts <= 0 {
            return Err(ConfigError::Invalid("LIBREFACT_R2_MAX_ATTEMPTS"));
        }
        if health_bind.trim().is_empty() {
            return Err(ConfigError::Invalid("LIBREFACT_R2_HEALTH_BIND"));
        }

        Ok(Self {
            enabled: true,
            database_url,
            endpoint,
            bucket,
            access_key_id,
            secret_access_key,
            public_base_url,
            region,
            prefix,
            concurrency,
            poll_interval_ms,
            lease_seconds,
            max_attempts,
            health_bind,
        })
    }

    pub fn normalized_database_url(&self) -> String {
        self.database_url
            .replace("postgresql+psycopg://", "postgresql://")
            .replace("postgresql://", "postgres://")
    }

    pub fn validate(&self) -> Result<(), ConfigError> {
        if !self.enabled {
            return Ok(());
        }
        if self.endpoint.is_empty() {
            return Err(ConfigError::Missing("LIBREFACT_R2_ENDPOINT"));
        }
        if self.bucket.is_empty() {
            return Err(ConfigError::Missing("LIBREFACT_R2_BUCKET"));
        }
        if self.access_key_id.is_empty() {
            return Err(ConfigError::Missing("LIBREFACT_R2_ACCESS_KEY_ID"));
        }
        if self.secret_access_key.is_empty() {
            return Err(ConfigError::Missing("LIBREFACT_R2_SECRET_ACCESS_KEY"));
        }
        if self.public_base_url.is_empty() {
            return Err(ConfigError::Missing("LIBREFACT_R2_PUBLIC_BASE_URL"));
        }
        if self.concurrency == 0
            || self.poll_interval_ms == 0
            || self.lease_seconds <= 0
            || self.max_attempts <= 0
        {
            return Err(ConfigError::Invalid("LIBREFACT_R2_CONFIG"));
        }
        Ok(())
    }
}

pub fn parse_flag(raw: &str) -> Result<bool, ConfigError> {
    match raw.trim().to_ascii_lowercase().as_str() {
        "1" | "true" | "yes" | "on" => Ok(true),
        "0" | "false" | "no" | "off" => Ok(false),
        _ => Err(ConfigError::Invalid("LIBREFACT_R2_ARCHIVE_ENABLED")),
    }
}

fn required(name: &'static str) -> Result<String, ConfigError> {
    let value = env::var(name).map_err(|_| ConfigError::Missing(name))?;
    let trimmed = value.trim();
    if trimmed.is_empty() {
        return Err(ConfigError::Missing(name));
    }
    Ok(trimmed.to_string())
}

fn optional(name: &'static str, default: &str) -> Result<String, ConfigError> {
    match env::var(name) {
        Ok(value) => {
            let trimmed = value.trim();
            if trimmed.is_empty() {
                Ok(default.to_string())
            } else {
                Ok(trimmed.to_string())
            }
        }
        Err(_) => Ok(default.to_string()),
    }
}

fn valid_segment(value: &str) -> bool {
    !value.is_empty()
        && value != "."
        && value != ".."
        && !value.contains('/')
        && !value.contains('\\')
        && !value.chars().any(|c| c.is_control())
}

fn validate_endpoint(raw: &str) -> Result<String, ConfigError> {
    let trimmed = raw.trim().trim_end_matches('/');
    let parsed = Url::parse(trimmed).map_err(|_| ConfigError::Invalid("LIBREFACT_R2_ENDPOINT"))?;
    if parsed.scheme() != "https"
        || parsed.host_str().is_none()
        || !matches!(parsed.path(), "" | "/")
        || parsed.query().is_some()
        || parsed.fragment().is_some()
        || !parsed.username().is_empty()
        || parsed.password().is_some()
    {
        return Err(ConfigError::Invalid("LIBREFACT_R2_ENDPOINT"));
    }
    Ok(trimmed.to_string())
}

fn validate_public_base(raw: &str) -> Result<String, ConfigError> {
    let trimmed = raw.trim().trim_end_matches('/');
    let parsed =
        Url::parse(trimmed).map_err(|_| ConfigError::Invalid("LIBREFACT_R2_PUBLIC_BASE_URL"))?;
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

fn parse_usize(name: &'static str, default: usize) -> Result<usize, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .trim()
            .parse()
            .map_err(|_| ConfigError::Invalid(name)),
        Err(_) => Ok(default),
    }
}

fn parse_u64(name: &'static str, default: u64) -> Result<u64, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .trim()
            .parse()
            .map_err(|_| ConfigError::Invalid(name)),
        Err(_) => Ok(default),
    }
}

fn parse_i64(name: &'static str, default: i64) -> Result<i64, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .trim()
            .parse()
            .map_err(|_| ConfigError::Invalid(name)),
        Err(_) => Ok(default),
    }
}

fn parse_i32(name: &'static str, default: i32) -> Result<i32, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .trim()
            .parse()
            .map_err(|_| ConfigError::Invalid(name)),
        Err(_) => Ok(default),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex;

    static ENV_LOCK: Mutex<()> = Mutex::new(());

    fn clear_env() {
        for name in [
            "LIBREFACT_R2_ARCHIVE_ENABLED",
            "LIBREFACT_DATABASE_URL",
            "DATABASE_URL",
            "LIBREFACT_R2_ENDPOINT",
            "LIBREFACT_R2_BUCKET",
            "LIBREFACT_R2_ACCESS_KEY_ID",
            "LIBREFACT_R2_SECRET_ACCESS_KEY",
            "LIBREFACT_R2_PUBLIC_BASE_URL",
            "LIBREFACT_R2_REGION",
            "LIBREFACT_R2_PREFIX",
            "LIBREFACT_R2_CONCURRENCY",
            "LIBREFACT_R2_POLL_INTERVAL_MS",
            "LIBREFACT_R2_LEASE_SECONDS",
            "LIBREFACT_R2_MAX_ATTEMPTS",
            "LIBREFACT_R2_HEALTH_BIND",
        ] {
            env::remove_var(name);
        }
    }

    fn set_valid_env() {
        env::set_var("LIBREFACT_R2_ARCHIVE_ENABLED", "true");
        env::set_var("LIBREFACT_DATABASE_URL", "postgresql://u:p@db/librefact");
        env::set_var("LIBREFACT_R2_ENDPOINT", "https://acc.r2.cloudflarestorage.com");
        env::set_var("LIBREFACT_R2_BUCKET", "tutofact-bucket");
        env::set_var("LIBREFACT_R2_ACCESS_KEY_ID", "access-key-secret-value");
        env::set_var("LIBREFACT_R2_SECRET_ACCESS_KEY", "super-secret-value");
        env::set_var("LIBREFACT_R2_PUBLIC_BASE_URL", "https://pub-test.r2.dev/");
    }

    #[test]
    fn flag_is_disabled_by_default_and_requires_no_r2_vars() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        let config = Config::from_env().unwrap();
        assert!(!config.enabled);
        assert!(config.validate().is_ok());
        assert_eq!(config.concurrency, 4);
        assert_eq!(config.lease_seconds, 60);
        assert_eq!(config.max_attempts, 8);
        assert_eq!(config.health_bind, "127.0.0.1:9118");
    }

    #[test]
    fn flag_accepts_case_insensitive_truthy_and_falsy_values() {
        for raw in ["1", "true", "YES", " On "] {
            assert!(parse_flag(raw).unwrap());
        }
        for raw in ["0", "false", "NO", " off "] {
            assert!(!parse_flag(raw).unwrap());
        }
        assert_eq!(
            parse_flag("maybe"),
            Err(ConfigError::Invalid("LIBREFACT_R2_ARCHIVE_ENABLED"))
        );
    }

    #[test]
    fn enabled_config_parses_defaults_and_normalizes_values() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        set_valid_env();
        let config = Config::from_env().unwrap();
        assert!(config.enabled);
        assert_eq!(config.endpoint, "https://acc.r2.cloudflarestorage.com");
        assert_eq!(config.public_base_url, "https://pub-test.r2.dev");
        assert_eq!(config.region, "auto");
        assert_eq!(config.prefix, "tutofact");
        assert_eq!(
            config.normalized_database_url(),
            "postgres://u:p@db/librefact"
        );
        assert!(config.validate().is_ok());
    }

    #[test]
    fn enabled_config_requires_r2_credentials_without_echoing_secrets() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        set_valid_env();
        env::remove_var("LIBREFACT_R2_SECRET_ACCESS_KEY");
        let error = Config::from_env().unwrap_err();
        let text = error.to_string();
        assert_eq!(error, ConfigError::Missing("LIBREFACT_R2_SECRET_ACCESS_KEY"));
        assert!(!text.contains("super-secret-value"));
        assert!(!text.contains("access-key-secret-value"));
    }

    #[test]
    fn endpoint_and_public_url_must_be_https_without_query() {
        let _guard = ENV_LOCK.lock().unwrap();
        clear_env();
        set_valid_env();
        env::set_var("LIBREFACT_R2_ENDPOINT", "http://acc.r2.cloudflarestorage.com");
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Invalid("LIBREFACT_R2_ENDPOINT")
        );
        set_valid_env();
        env::set_var(
            "LIBREFACT_R2_ENDPOINT",
            "https://acc.r2.cloudflarestorage.com/path",
        );
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Invalid("LIBREFACT_R2_ENDPOINT")
        );
        set_valid_env();
        env::set_var("LIBREFACT_R2_PUBLIC_BASE_URL", "https://pub.test?x=1");
        assert_eq!(
            Config::from_env().unwrap_err(),
            ConfigError::Invalid("LIBREFACT_R2_PUBLIC_BASE_URL")
        );
    }
}
