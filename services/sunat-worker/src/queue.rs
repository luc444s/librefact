use std::str::FromStr;

use chrono::{DateTime, Duration, Utc};
use serde_json::Value;
use sqlx::pool::PoolConnection;
use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use sqlx::{FromRow, Postgres};
use uuid::Uuid;

pub const CLAIM_SQL: &str = r#"
WITH candidates AS (
    SELECT id
    FROM fiscal_jobs
    WHERE status IN ('PENDING', 'RETRY_WAIT')
      AND available_at <= now()
      AND (locked_until IS NULL OR locked_until < now())
      AND attempt_count < max_attempts
    ORDER BY priority DESC, available_at ASC, created_at ASC
    FOR UPDATE SKIP LOCKED
    LIMIT $1
)
UPDATE fiscal_jobs AS j
SET status = 'RUNNING',
    locked_by = $2,
    locked_at = now(),
    locked_until = now() + make_interval(secs => $3::double precision),
    attempt_count = j.attempt_count + 1,
    updated_at = now()
FROM candidates AS c
WHERE j.id = c.id
RETURNING j.id, j.tenant_id, j.environment, j.issuer_ruc, j.job_type,
          j.entity_type, j.entity_id, j.payload_json, j.status, j.priority,
          j.attempt_count, j.max_attempts, j.available_at, j.locked_by,
          j.locked_until, j.correlation_id, j.created_at
"#;

#[derive(Clone, Debug, FromRow)]
pub struct FiscalJob {
    pub id: String,
    pub tenant_id: String,
    pub environment: String,
    pub issuer_ruc: String,
    pub job_type: String,
    pub entity_type: String,
    pub entity_id: String,
    pub payload_json: Value,
    pub status: String,
    pub priority: i16,
    pub attempt_count: i32,
    pub max_attempts: i32,
    pub available_at: DateTime<Utc>,
    pub locked_by: Option<String>,
    pub locked_until: Option<DateTime<Utc>>,
    pub correlation_id: Option<String>,
    pub created_at: DateTime<Utc>,
}

impl FiscalJob {
    pub fn identity(&self) -> String {
        format!(
            "{}:{}:{}",
            self.tenant_id, self.issuer_ruc, self.environment
        )
    }
}

pub struct WorkerQueue {
    pool: PgPool,
    lease_seconds: i64,
}

impl WorkerQueue {
    pub fn new(pool: PgPool, lease_seconds: i64) -> Self {
        Self {
            pool,
            lease_seconds: lease_seconds.max(1),
        }
    }

    pub fn pool(&self) -> &PgPool {
        &self.pool
    }

    pub async fn claim(
        &self,
        instance_id: &str,
        limit: i64,
    ) -> Result<Vec<FiscalJob>, sqlx::Error> {
        if limit < 1 {
            return Ok(Vec::new());
        }
        let mut transaction = self.pool.begin().await?;
        let jobs = sqlx::query_as::<_, FiscalJob>(CLAIM_SQL)
            .bind(limit)
            .bind(instance_id)
            .bind(self.lease_seconds as f64)
            .fetch_all(&mut *transaction)
            .await?;
        for job in &jobs {
            sqlx::query(
                r#"
                INSERT INTO fiscal_job_attempts (
                    id, job_id, attempt_number, instance_id, started_at,
                    correlation_id, created_at
                ) VALUES ($1, $2, $3, $4, $5, $6, now())
                "#,
            )
            .bind(Uuid::new_v4().to_string())
            .bind(&job.id)
            .bind(job.attempt_count)
            .bind(instance_id)
            .bind(Utc::now())
            .bind(&job.correlation_id)
            .execute(&mut *transaction)
            .await?;
        }
        transaction.commit().await?;
        Ok(jobs)
    }

    pub async fn heartbeat(&self, job_id: &str, instance_id: &str) -> Result<bool, sqlx::Error> {
        let updated = sqlx::query(
            r#"
            UPDATE fiscal_jobs
            SET locked_until = now() + make_interval(secs => $3::double precision),
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
              AND locked_until IS NOT NULL
              AND locked_until > now()
            "#,
        )
        .bind(job_id)
        .bind(instance_id)
        .bind(self.lease_seconds as f64)
        .execute(&self.pool)
        .await?;
        Ok(updated.rows_affected() > 0)
    }

    pub async fn complete(
        &self,
        job_id: &str,
        instance_id: &str,
        reason_code: Option<&str>,
    ) -> Result<bool, sqlx::Error> {
        let mut transaction = self.pool.begin().await?;
        let status: Option<String> = sqlx::query_scalar(
            r#"
            UPDATE fiscal_jobs
            SET status = 'COMPLETED',
                completed_at = now(),
                locked_by = NULL,
                locked_at = NULL,
                locked_until = NULL,
                last_error_code = $3,
                last_error_message = NULL,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
              AND locked_until > now()
            RETURNING status
            "#,
        )
        .bind(job_id)
        .bind(instance_id)
        .bind(reason_code)
        .fetch_optional(&mut *transaction)
        .await?;
        if status.is_none() {
            transaction.rollback().await?;
            return Ok(false);
        }
        close_attempt(
            &mut transaction,
            job_id,
            instance_id,
            "completed",
            reason_code,
            None,
            None,
        )
        .await?;
        transaction.commit().await?;
        Ok(true)
    }

    pub async fn retry(
        &self,
        job_id: &str,
        instance_id: &str,
        retry_after_seconds: u64,
        reason_code: &str,
        error_message: Option<&str>,
    ) -> Result<Option<String>, sqlx::Error> {
        let delay = retry_after_seconds.max(1) as f64;
        let mut transaction = self.pool.begin().await?;
        let status: Option<String> = sqlx::query_scalar(
            r#"
            UPDATE fiscal_jobs
            SET status = CASE
                    WHEN attempt_count >= max_attempts THEN 'MANUAL_REVIEW'
                    ELSE 'RETRY_WAIT'
                END,
                available_at = CASE
                    WHEN attempt_count >= max_attempts THEN available_at
                    ELSE now() + make_interval(secs => $3::double precision)
                END,
                locked_by = NULL,
                locked_at = NULL,
                locked_until = NULL,
                last_error_code = $4,
                last_error_message = $5,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
              AND locked_until > now()
            RETURNING status
            "#,
        )
        .bind(job_id)
        .bind(instance_id)
        .bind(delay)
        .bind(reason_code)
        .bind(error_message)
        .fetch_optional(&mut *transaction)
        .await?;
        let Some(status) = status else {
            transaction.rollback().await?;
            return Ok(None);
        };
        let outcome = if status == "MANUAL_REVIEW" {
            "manual_review"
        } else {
            "retry"
        };
        let next_attempt_at = if outcome == "retry" {
            Some(Utc::now() + Duration::seconds(delay as i64))
        } else {
            None
        };
        close_attempt(
            &mut transaction,
            job_id,
            instance_id,
            outcome,
            Some(reason_code),
            error_message,
            next_attempt_at,
        )
        .await?;
        transaction.commit().await?;
        Ok(Some(status))
    }

    pub async fn manual_review(
        &self,
        job_id: &str,
        instance_id: &str,
        reason_code: &str,
        error_message: Option<&str>,
    ) -> Result<bool, sqlx::Error> {
        let mut transaction = self.pool.begin().await?;
        let status: Option<String> = sqlx::query_scalar(
            r#"
            UPDATE fiscal_jobs
            SET status = 'MANUAL_REVIEW',
                locked_by = NULL,
                locked_at = NULL,
                locked_until = NULL,
                last_error_code = $3,
                last_error_message = $4,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
              AND locked_until > now()
            RETURNING status
            "#,
        )
        .bind(job_id)
        .bind(instance_id)
        .bind(reason_code)
        .bind(error_message)
        .fetch_optional(&mut *transaction)
        .await?;
        if status.is_none() {
            transaction.rollback().await?;
            return Ok(false);
        }
        close_attempt(
            &mut transaction,
            job_id,
            instance_id,
            "manual_review",
            Some(reason_code),
            error_message,
            None,
        )
        .await?;
        transaction.commit().await?;
        Ok(true)
    }

    pub async fn cancel(
        &self,
        job_id: &str,
        instance_id: &str,
        reason_code: &str,
    ) -> Result<bool, sqlx::Error> {
        let mut transaction = self.pool.begin().await?;
        let status: Option<String> = sqlx::query_scalar(
            r#"
            UPDATE fiscal_jobs
            SET status = 'CANCELLED',
                locked_by = NULL,
                locked_at = NULL,
                locked_until = NULL,
                last_error_code = $3,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
              AND locked_until > now()
            RETURNING status
            "#,
        )
        .bind(job_id)
        .bind(instance_id)
        .bind(reason_code)
        .fetch_optional(&mut *transaction)
        .await?;
        if status.is_none() {
            transaction.rollback().await?;
            return Ok(false);
        }
        close_attempt(
            &mut transaction,
            job_id,
            instance_id,
            "cancelled",
            Some(reason_code),
            None,
            None,
        )
        .await?;
        transaction.commit().await?;
        Ok(true)
    }

    pub async fn release_claim(
        &self,
        job_id: &str,
        instance_id: &str,
        reason_code: &str,
    ) -> Result<bool, sqlx::Error> {
        let mut transaction = self.pool.begin().await?;
        let status: Option<String> = sqlx::query_scalar(
            r#"
            UPDATE fiscal_jobs
            SET status = 'PENDING',
                attempt_count = GREATEST(attempt_count - 1, 0),
                available_at = now(),
                locked_by = NULL,
                locked_at = NULL,
                locked_until = NULL,
                last_error_code = $3,
                updated_at = now()
            WHERE id = $1
              AND status = 'RUNNING'
              AND locked_by = $2
            RETURNING status
            "#,
        )
        .bind(job_id)
        .bind(instance_id)
        .bind(reason_code)
        .fetch_optional(&mut *transaction)
        .await?;
        if status.is_none() {
            transaction.rollback().await?;
            return Ok(false);
        }
        close_attempt(
            &mut transaction,
            job_id,
            instance_id,
            "released",
            Some(reason_code),
            None,
            None,
        )
        .await?;
        transaction.commit().await?;
        Ok(true)
    }

    pub async fn recover_expired_leases(&self, limit: i64) -> Result<u64, sqlx::Error> {
        if limit < 1 {
            return Ok(0);
        }
        let mut transaction = self.pool.begin().await?;
        let ids: Vec<String> = sqlx::query_scalar(
            r#"
            UPDATE fiscal_jobs
            SET status = CASE
                    WHEN attempt_count >= max_attempts THEN 'MANUAL_REVIEW'
                    ELSE 'RETRY_WAIT'
                END,
                available_at = now(),
                locked_by = NULL,
                locked_at = NULL,
                locked_until = NULL,
                last_error_code = 'LEASE_EXPIRED',
                last_error_message = 'El worker no renovo el lease a tiempo.',
                updated_at = now()
            WHERE id IN (
                SELECT id
                FROM fiscal_jobs
                WHERE status = 'RUNNING'
                  AND (locked_until IS NULL OR locked_until < now())
                ORDER BY locked_until
                LIMIT $1
                FOR UPDATE SKIP LOCKED
            )
            RETURNING id
            "#,
        )
        .bind(limit)
        .fetch_all(&mut *transaction)
        .await?;
        if !ids.is_empty() {
            sqlx::query(
                r#"
                UPDATE fiscal_job_attempts
                SET finished_at = now(),
                    outcome = 'lease_expired',
                    error_code = 'LEASE_EXPIRED'
                WHERE job_id = ANY($1)
                  AND finished_at IS NULL
                "#,
            )
            .bind(ids.as_slice())
            .execute(&mut *transaction)
            .await?;
        }
        transaction.commit().await?;
        Ok(ids.len() as u64)
    }

    pub async fn try_identity_lock(
        &self,
        identity: &str,
    ) -> Result<Option<AdvisoryLockGuard>, sqlx::Error> {
        let mut connection = self.pool.acquire().await?;
        let acquired: bool = sqlx::query_scalar("SELECT pg_try_advisory_lock(hashtext($1))")
            .bind(identity)
            .fetch_one(&mut *connection)
            .await?;
        if acquired {
            Ok(Some(AdvisoryLockGuard {
                connection: Some(connection),
                identity: identity.to_string(),
            }))
        } else {
            Ok(None)
        }
    }
}

async fn close_attempt(
    transaction: &mut sqlx::Transaction<'_, Postgres>,
    job_id: &str,
    instance_id: &str,
    outcome: &str,
    error_code: Option<&str>,
    error_message: Option<&str>,
    next_attempt_at: Option<DateTime<Utc>>,
) -> Result<(), sqlx::Error> {
    sqlx::query(
        r#"
        UPDATE fiscal_job_attempts
        SET finished_at = now(),
            outcome = $3,
            error_code = $4,
            error_message = $5,
            next_attempt_at = $6
        WHERE id = (
            SELECT id
            FROM fiscal_job_attempts
            WHERE job_id = $1
              AND instance_id = $2
              AND finished_at IS NULL
            ORDER BY started_at DESC
            LIMIT 1
        )
        "#,
    )
    .bind(job_id)
    .bind(instance_id)
    .bind(outcome)
    .bind(error_code)
    .bind(error_message)
    .bind(next_attempt_at)
    .execute(&mut **transaction)
    .await?;
    Ok(())
}

pub struct AdvisoryLockGuard {
    connection: Option<PoolConnection<Postgres>>,
    identity: String,
}

impl AdvisoryLockGuard {
    pub async fn release(&mut self) -> Result<(), sqlx::Error> {
        if let Some(mut connection) = self.connection.take() {
            let unlocked = sqlx::query("SELECT pg_advisory_unlock(hashtext($1))")
                .bind(&self.identity)
                .execute(&mut *connection)
                .await;
            drop(connection);
            unlocked?;
        }
        Ok(())
    }
}

pub async fn connect(database_url: &str, max_connections: u32) -> Result<PgPool, sqlx::Error> {
    let options = PgConnectOptions::from_str(database_url)?;
    PgPoolOptions::new()
        .max_connections(max_connections.max(1))
        .after_release(|connection, _metadata| {
            Box::pin(async move {
                sqlx::query("SELECT pg_advisory_unlock_all()")
                    .execute(&mut *connection)
                    .await?;
                Ok(true)
            })
        })
        .connect_with(options)
        .await
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identity_is_scoped_by_tenant_ruc_and_environment() {
        let job = FiscalJob {
            id: "job".to_string(),
            tenant_id: "tenant-a".to_string(),
            environment: "BETA".to_string(),
            issuer_ruc: "20123456789".to_string(),
            job_type: "GRE_TICKET_STATUS".to_string(),
            entity_type: "GRE_DOCUMENT".to_string(),
            entity_id: "document".to_string(),
            payload_json: Value::Null,
            status: "RUNNING".to_string(),
            priority: 100,
            attempt_count: 1,
            max_attempts: 8,
            available_at: Utc::now(),
            locked_by: Some("worker".to_string()),
            locked_until: None,
            correlation_id: None,
            created_at: Utc::now(),
        };
        assert_eq!(job.identity(), "tenant-a:20123456789:BETA");
    }
}
