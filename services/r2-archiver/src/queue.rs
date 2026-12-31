use chrono::{DateTime, Utc};
use sqlx::postgres::{PgPool, PgPoolOptions};
use sqlx::Row;

use crate::model::{ArchiveRow, ArchivedInfo};

pub const CLAIM_SQL: &str = r#"
WITH candidates AS (
    SELECT id
    FROM fiscal_artifact_archives
    WHERE (
            (status IN ('PENDING', 'RETRY_WAIT') AND available_at <= now())
            OR status = 'RUNNING'
          )
      AND (locked_until IS NULL OR locked_until < now())
      AND attempt_count < max_attempts
    ORDER BY available_at ASC, created_at ASC
    FOR UPDATE SKIP LOCKED
    LIMIT $1
)
UPDATE fiscal_artifact_archives AS a
SET status = 'RUNNING',
    locked_by = $2,
    locked_until = now() + make_interval(secs => $3::double precision),
    attempt_count = a.attempt_count + 1,
    updated_at = now()
FROM candidates AS c
WHERE a.id = c.id
RETURNING a.id, a.public_token, a.tenant_id, a.entity_type, a.entity_id, a.environment,
          a.issuer_ruc, a.document_type, a.series, a.number, a.artifact_kind,
          a.source_path, a.source_hash, a.source_size, a.status,
          a.attempt_count, a.max_attempts, a.available_at, a.locked_by,
          a.locked_until, a.bucket, a.object_key, a.etag, a.archived_size,
          a.archived_at, a.last_error_code, a.last_error_message,
          a.created_at, a.updated_at
"#;

pub async fn connect(database_url: &str, max_connections: u32) -> Result<PgPool, sqlx::Error> {
    PgPoolOptions::new()
        .max_connections(max_connections.max(2))
        .connect(database_url)
        .await
}

#[derive(Clone)]
pub struct ArchiveQueue {
    pool: PgPool,
    lease_seconds: i64,
}

impl ArchiveQueue {
    pub fn new(pool: PgPool, lease_seconds: i64) -> Self {
        Self {
            pool,
            lease_seconds: lease_seconds.max(1),
        }
    }

    pub fn pool(&self) -> &PgPool {
        &self.pool
    }

    pub async fn claim(&self, worker_id: &str, limit: i64) -> Result<Vec<ArchiveRow>, sqlx::Error> {
        if limit < 1 {
            return Ok(Vec::new());
        }
        let mut transaction = self.pool.begin().await?;
        let rows = sqlx::query_as::<_, ArchiveRow>(CLAIM_SQL)
            .bind(limit)
            .bind(worker_id)
            .bind(self.lease_seconds as f64)
            .fetch_all(&mut *transaction)
            .await?;
        transaction.commit().await?;
        Ok(rows)
    }

    pub async fn heartbeat(&self, id: &str, worker_id: &str) -> Result<bool, sqlx::Error> {
        let result = sqlx::query(
            r#"
            UPDATE fiscal_artifact_archives
            SET locked_until = now() + make_interval(secs => $3::double precision),
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
              AND locked_until IS NOT NULL
              AND locked_until > now()
            "#,
        )
        .bind(id)
        .bind(worker_id)
        .bind(self.lease_seconds as f64)
        .execute(&self.pool)
        .await?;
        Ok(result.rows_affected() > 0)
    }

    pub async fn tenant_slug(&self, tenant_id: &str) -> Result<Option<String>, sqlx::Error> {
        let row = sqlx::query("SELECT slug FROM tenants WHERE id = $1")
            .bind(tenant_id)
            .fetch_optional(&self.pool)
            .await?;
        Ok(row.and_then(|row| row.try_get::<Option<String>, _>("slug").ok().flatten()))
    }

    pub async fn mark_archived(
        &self,
        id: &str,
        worker_id: &str,
        info: &ArchivedInfo,
    ) -> Result<bool, sqlx::Error> {
        let result = sqlx::query(
            r#"
            UPDATE fiscal_artifact_archives
            SET status = 'ARCHIVED',
                bucket = $3,
                object_key = $4,
                etag = $5,
                archived_size = $6,
                archived_at = now(),
                locked_by = NULL,
                locked_until = NULL,
                last_error_code = NULL,
                last_error_message = NULL,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
            "#,
        )
        .bind(id)
        .bind(worker_id)
        .bind(&info.bucket)
        .bind(&info.object_key)
        .bind(&info.etag)
        .bind(info.archived_size)
        .execute(&self.pool)
        .await?;
        Ok(result.rows_affected() > 0)
    }

    pub async fn mark_permanent_failure(
        &self,
        id: &str,
        worker_id: &str,
        code: &str,
        message: &str,
    ) -> Result<bool, sqlx::Error> {
        let result = sqlx::query(
            r#"
            UPDATE fiscal_artifact_archives
            SET status = 'FAILED',
                locked_by = NULL,
                locked_until = NULL,
                last_error_code = $3,
                last_error_message = $4,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
            "#,
        )
        .bind(id)
        .bind(worker_id)
        .bind(sanitize_code(code))
        .bind(truncate_message(message))
        .execute(&self.pool)
        .await?;
        Ok(result.rows_affected() > 0)
    }

    /// Marks a transient failure as retry or failed depending on attempt_count.
    pub async fn mark_retry(
        &self,
        row: &ArchiveRow,
        worker_id: &str,
        code: &str,
        message: &str,
        delay_seconds: u64,
    ) -> Result<Option<String>, sqlx::Error> {
        let terminal = row.attempt_count >= row.max_attempts;
        let status = if terminal { "FAILED" } else { "RETRY_WAIT" };
        let result = sqlx::query(
            r#"
            UPDATE fiscal_artifact_archives
            SET status = $3,
                available_at = CASE
                    WHEN $3 = 'RETRY_WAIT' THEN now() + make_interval(secs => $4::double precision)
                    ELSE available_at
                END,
                locked_by = NULL,
                locked_until = NULL,
                last_error_code = $5,
                last_error_message = $6,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
            "#,
        )
        .bind(&row.id)
        .bind(worker_id)
        .bind(status)
        .bind(delay_seconds.max(1) as f64)
        .bind(sanitize_code(code))
        .bind(truncate_message(message))
        .execute(&self.pool)
        .await?;
        if result.rows_affected() > 0 {
            Ok(Some(status.to_string()))
        } else {
            Ok(None)
        }
    }

    pub async fn recover_expired_leases(&self, limit: i64) -> Result<u64, sqlx::Error> {
        if limit < 1 {
            return Ok(0);
        }
        let result = sqlx::query(
            r#"
            WITH expired AS (
                SELECT id
                FROM fiscal_artifact_archives
                WHERE status = 'RUNNING'
                  AND locked_until IS NOT NULL
                  AND locked_until < now()
                ORDER BY locked_until ASC
                LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            UPDATE fiscal_artifact_archives AS a
            SET status = CASE
                    WHEN a.attempt_count >= a.max_attempts THEN 'FAILED'
                    ELSE 'RETRY_WAIT'
                END,
                available_at = now(),
                locked_by = NULL,
                locked_until = NULL,
                last_error_code = 'LEASE_EXPIRED',
                updated_at = now()
            FROM expired AS e
            WHERE a.id = e.id
            "#,
        )
        .bind(limit)
        .execute(&self.pool)
        .await?;
        Ok(result.rows_affected())
    }

    pub async fn ready(&self) -> Result<(), sqlx::Error> {
        sqlx::query_scalar::<_, i32>("SELECT 1")
            .fetch_one(&self.pool)
            .await
            .map(|_| ())
    }
}

pub fn sanitize_code(code: &str) -> String {
    let cleaned: String = code
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
        .take(64)
        .collect();
    if cleaned.is_empty() {
        "ARCHIVE_ERROR".to_string()
    } else {
        cleaned.to_ascii_uppercase()
    }
}

pub fn truncate_message(message: &str) -> String {
    let single_line = message.replace(['\r', '\n'], " ");
    single_line.chars().take(500).collect()
}

pub type Timestamp = DateTime<Utc>;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn claim_sql_uses_skip_locked_and_lease() {
        assert!(CLAIM_SQL.contains("FOR UPDATE SKIP LOCKED"));
        assert!(CLAIM_SQL.contains("status IN ('PENDING', 'RETRY_WAIT')"));
        assert!(CLAIM_SQL.contains("locked_until < now()"));
        assert!(CLAIM_SQL.contains("attempt_count = a.attempt_count + 1"));
    }

    #[test]
    fn error_code_and_message_are_sanitized() {
        assert_eq!(sanitize_code("source hash mismatch!"), "SOURCEHASHMISMATCH");
        assert_eq!(sanitize_code(""), "ARCHIVE_ERROR");
        assert_eq!(truncate_message("line1\nline2"), "line1 line2");
    }
}
