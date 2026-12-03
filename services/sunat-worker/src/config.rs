use std::env;

use thiserror::Error;
use uuid::Uuid;

#[derive(Debug, Error)]
pub enum ConfigError {
    #[error("falta la variable de entorno {0}")]
    Missing(&'static str),
    #[error("valor invalido para {name}: {value}")]
    Invalid { name: &'static str, value: String },
}

#[derive(Clone, Debug)]
pub struct Config {
    pub database_url: String,
    pub api_base_url: String,
    pub worker_token: String,
    pub instance_id: String,
    pub concurrency: usize,
    pub identity_concurrency: usize,
    pub batch_size: usize,
    pub lease_seconds: i64,
    pub heartbeat_seconds: u64,
    pub poll_interval_ms: u64,
    pub reaper_interval_seconds: u64,
    pub sweeper_interval_seconds: u64,
    pub shutdown_grace_seconds: u64,
    pub max_backoff_seconds: u64,
    pub http_timeout_seconds: u64,
    pub database_pool_size: u32,
    pub health_bind: String,
    pub claims_enabled: bool,
}

impl Config {
    pub fn from_env() -> Result<Self, ConfigError> {
        let database_url = env::var("LIBREFACT_DATABASE_URL")
            .or_else(|_| env::var("DATABASE_URL"))
            .map_err(|_| ConfigError::Missing("LIBREFACT_DATABASE_URL"))?;
        let worker_token = env::var("LIBREFACT_FISCAL_WORKER_TOKEN")
            .map_err(|_| ConfigError::Missing("LIBREFACT_FISCAL_WORKER_TOKEN"))?;
        if worker_token.trim().is_empty() {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_TOKEN",
                value: "<empty>".to_string(),
            });
        }
        let api_base_url = env::var("LIBREFACT_FISCAL_API_URL")
            .unwrap_or_else(|_| "http://127.0.0.1:8000/api/v1/plugins/fiscal_queue".to_string());
        let default_instance = format!(
            "{}-{}-{}",
            env::var("HOSTNAME").unwrap_or_else(|_| "sunat-worker".to_string()),
            std::process::id(),
            Uuid::new_v4()
        );
        let instance_id = env::var("LIBREFACT_FISCAL_WORKER_INSTANCE")
            .unwrap_or(default_instance)
            .chars()
            .take(128)
            .collect();

        Ok(Self {
            database_url,
            api_base_url: api_base_url.trim_end_matches('/').to_string(),
            worker_token,
            instance_id,
            concurrency: parse_usize("LIBREFACT_FISCAL_WORKER_CONCURRENCY", 8)?,
            identity_concurrency: parse_usize("LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY", 1)?,
            batch_size: parse_usize("LIBREFACT_FISCAL_WORKER_BATCH_SIZE", 4)?,
            lease_seconds: parse_i64("LIBREFACT_FISCAL_WORKER_LEASE_SECONDS", 60)?,
            heartbeat_seconds: parse_u64("LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS", 20)?,
            poll_interval_ms: parse_u64("LIBREFACT_FISCAL_WORKER_POLL_INTERVAL_MS", 1000)?,
            reaper_interval_seconds: parse_u64(
                "LIBREFACT_FISCAL_WORKER_REAPER_INTERVAL_SECONDS",
                30,
            )?,
            sweeper_interval_seconds: parse_u64(
                "LIBREFACT_FISCAL_WORKER_SWEEPER_INTERVAL_SECONDS",
                60,
            )?,
            shutdown_grace_seconds: parse_u64(
                "LIBREFACT_FISCAL_WORKER_SHUTDOWN_GRACE_SECONDS",
                30,
            )?,
            max_backoff_seconds: parse_u64("LIBREFACT_FISCAL_WORKER_MAX_BACKOFF_SECONDS", 600)?,
            http_timeout_seconds: parse_u64("LIBREFACT_FISCAL_WORKER_HTTP_TIMEOUT_SECONDS", 30)?,
            database_pool_size: parse_u64("LIBREFACT_FISCAL_WORKER_POOL_SIZE", 16)? as u32,
            health_bind: env::var("LIBREFACT_FISCAL_WORKER_HEALTH_BIND")
                .unwrap_or_else(|_| "127.0.0.1:9108".to_string()),
            claims_enabled: env::var("LIBREFACT_FISCAL_WORKER_CLAIMS_ENABLED")
                .map(|v| v != "0" && v.to_lowercase() != "false")
                .unwrap_or(true),
        })
    }

    pub fn normalized_database_url(&self) -> String {
        self.database_url
            .replace("postgresql+psycopg://", "postgresql://")
            .replace("postgresql://", "postgres://")
    }

    pub fn validate(&self) -> Result<(), ConfigError> {
        if self.instance_id.trim().is_empty() {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_INSTANCE",
                value: "<empty>".to_string(),
            });
        }
        if self.concurrency == 0 {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_CONCURRENCY",
                value: self.concurrency.to_string(),
            });
        }
        if self.identity_concurrency == 0 {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_IDENTITY_CONCURRENCY",
                value: self.identity_concurrency.to_string(),
            });
        }
        if self.batch_size == 0 {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_BATCH_SIZE",
                value: self.batch_size.to_string(),
            });
        }
        if self.lease_seconds <= 0 {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_LEASE_SECONDS",
                value: self.lease_seconds.to_string(),
            });
        }
        if self.heartbeat_seconds == 0 || self.heartbeat_seconds as i64 >= self.lease_seconds {
            return Err(ConfigError::Invalid {
                name: "LIBREFACT_FISCAL_WORKER_HEARTBEAT_SECONDS",
                value: self.heartbeat_seconds.to_string(),
            });
        }
        Ok(())
    }
}

fn parse_usize(name: &'static str, default: usize) -> Result<usize, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .parse()
            .map_err(|_| ConfigError::Invalid { name, value }),
        Err(_) => Ok(default),
    }
}

fn parse_u64(name: &'static str, default: u64) -> Result<u64, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .parse()
            .map_err(|_| ConfigError::Invalid { name, value }),
        Err(_) => Ok(default),
    }
}

fn parse_i64(name: &'static str, default: i64) -> Result<i64, ConfigError> {
    match env::var(name) {
        Ok(value) => value
            .parse()
            .map_err(|_| ConfigError::Invalid { name, value }),
        Err(_) => Ok(default),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn database_url_normalization_accepts_sqlalchemy_scheme() {
        let config = Config {
            database_url: "postgresql+psycopg://user:pass@localhost/db".to_string(),
            api_base_url: "http://localhost/api".to_string(),
            worker_token: "token".to_string(),
            instance_id: "instance".to_string(),
            concurrency: 2,
            identity_concurrency: 1,
            batch_size: 1,
            lease_seconds: 60,
            heartbeat_seconds: 20,
            poll_interval_ms: 1000,
            reaper_interval_seconds: 30,
            sweeper_interval_seconds: 60,
            shutdown_grace_seconds: 30,
            max_backoff_seconds: 600,
            http_timeout_seconds: 30,
            database_pool_size: 4,
            health_bind: "127.0.0.1:0".to_string(),
            claims_enabled: true,
        };
        assert_eq!(
            config.normalized_database_url(),
            "postgres://user:pass@localhost/db"
        );
        assert!(config.validate().is_ok());
    }
}
