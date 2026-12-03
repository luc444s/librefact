use std::str::FromStr;

use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use sunat_worker::queue::WorkerQueue;
use uuid::Uuid;

fn database_url() -> String {
    std::env::var("LIBREFACT_TEST_DATABASE_URL")
        .or_else(|_| std::env::var("LIBREFACT_DATABASE_URL"))
        .or_else(|_| std::env::var("DATABASE_URL"))
        .unwrap_or_else(|_| "postgres://postgres:postgres@localhost:5432/librefact".to_string())
        .replace("postgresql+psycopg://", "postgresql://")
        .replace("postgresql://", "postgres://")
}

struct TestSchema {
    pool: PgPool,
    admin: PgPool,
    schema: String,
}

impl TestSchema {
    async fn new() -> Self {
        let url = database_url();
        let admin = PgPoolOptions::new()
            .max_connections(1)
            .connect(&url)
            .await
            .expect("PostgreSQL de pruebas no disponible");
        let schema = format!("sunat_worker_test_{}", Uuid::new_v4().simple());
        sqlx::query(&format!("CREATE SCHEMA \"{schema}\""))
            .execute(&admin)
            .await
            .expect("no se pudo crear el schema de prueba");

        let options = PgConnectOptions::from_str(&url)
            .expect("URL PostgreSQL invalida")
            .options([("search_path", schema.clone())]);
        let pool = PgPoolOptions::new()
            .max_connections(8)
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
            .expect("no se pudo conectar al schema de prueba");

        for statement in SCHEMA_SQL {
            sqlx::query(statement)
                .execute(&pool)
                .await
                .expect("no se pudo crear el esquema fiscal de prueba");
        }
        Self {
            pool,
            admin,
            schema,
        }
    }

    async fn insert_job(&self, entity_id: &str, priority: i16, max_attempts: i32) {
        sqlx::query(
            r#"
            INSERT INTO fiscal_jobs (
                id, tenant_id, environment, issuer_ruc, job_type,
                entity_type, entity_id, payload_json, status, priority,
                attempt_count, max_attempts, available_at, created_at, updated_at
            ) VALUES (
                $1, 'tenant-a', 'BETA', '20123456789', 'GRE_TICKET_STATUS',
                'GRE_DOCUMENT', $2, '{"document_id":"doc"}', 'PENDING', $3,
                0, $4, now(), now(), now()
            )
            "#,
        )
        .bind(Uuid::new_v4().to_string())
        .bind(entity_id)
        .bind(priority)
        .bind(max_attempts)
        .execute(&self.pool)
        .await
        .expect("no se pudo insertar el job de prueba");
    }

    async fn cleanup(self) {
        self.pool.close().await;
        sqlx::query(&format!("DROP SCHEMA \"{}\" CASCADE", self.schema))
            .execute(&self.admin)
            .await
            .expect("no se pudo limpiar el schema de prueba");
        self.admin.close().await;
    }
}

const SCHEMA_SQL: &[&str] = &[
    r#"
    CREATE TABLE fiscal_jobs (
        id VARCHAR(36) PRIMARY KEY,
        tenant_id VARCHAR(36) NOT NULL,
        environment VARCHAR(16) NOT NULL,
        issuer_ruc VARCHAR(11) NOT NULL,
        job_type VARCHAR(32) NOT NULL,
        entity_type VARCHAR(24) NOT NULL,
        entity_id VARCHAR(36) NOT NULL,
        deduplication_key VARCHAR(255) NOT NULL DEFAULT '',
        payload_version INTEGER NOT NULL DEFAULT 1,
        payload_json JSONB NOT NULL,
        status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
        priority SMALLINT NOT NULL DEFAULT 10,
        attempt_count INTEGER NOT NULL DEFAULT 0,
        max_attempts INTEGER NOT NULL DEFAULT 8,
        available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        locked_by VARCHAR(128),
        locked_at TIMESTAMPTZ,
        locked_until TIMESTAMPTZ,
        last_error_code VARCHAR(64),
        last_error_message TEXT,
        correlation_id VARCHAR(36),
        event_log_id VARCHAR(36),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        completed_at TIMESTAMPTZ
    )
    "#,
    r#"
    CREATE TABLE fiscal_job_attempts (
        id VARCHAR(36) PRIMARY KEY,
        job_id VARCHAR(36) NOT NULL,
        attempt_number INTEGER NOT NULL,
        instance_id VARCHAR(128) NOT NULL,
        started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        finished_at TIMESTAMPTZ,
        outcome VARCHAR(16),
        error_code VARCHAR(64),
        error_message TEXT,
        retry_after_seconds INTEGER,
        next_attempt_at TIMESTAMPTZ,
        correlation_id VARCHAR(36),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    "#,
];

#[tokio::test]
async fn concurrent_claimers_do_not_share_a_job() {
    let schema = TestSchema::new().await;
    schema.insert_job("entity-a", 100, 8).await;
    schema.insert_job("entity-b", 100, 8).await;
    let queue = WorkerQueue::new(schema.pool.clone(), 60);

    let (first, second) = tokio::join!(queue.claim("worker-a", 1), queue.claim("worker-b", 1));
    let first = first.expect("claim worker-a fallo");
    let second = second.expect("claim worker-b fallo");

    assert_eq!(first.len(), 1);
    assert_eq!(second.len(), 1);
    assert_ne!(first[0].id, second[0].id);
    schema.cleanup().await;
}

#[tokio::test]
async fn expired_lease_is_recovered_with_history() {
    let schema = TestSchema::new().await;
    schema.insert_job("entity-a", 100, 8).await;
    let queue = WorkerQueue::new(schema.pool.clone(), 60);

    let claimed = queue
        .claim("worker-a", 1)
        .await
        .expect("claim inicial fallo");
    assert_eq!(claimed.len(), 1);
    assert_eq!(claimed[0].attempt_count, 1);

    sqlx::query("UPDATE fiscal_jobs SET locked_until = now() - interval '5 seconds' WHERE id = $1")
        .bind(&claimed[0].id)
        .execute(&schema.pool)
        .await
        .expect("no se pudo vencer el lease");

    let recovered = queue
        .recover_expired_leases(10)
        .await
        .expect("reaper fallo");
    assert_eq!(recovered, 1);

    let again = queue
        .claim("worker-b", 1)
        .await
        .expect("claim de recuperacion fallo");
    assert_eq!(again.len(), 1);
    assert_eq!(again[0].id, claimed[0].id);
    assert_eq!(again[0].attempt_count, 2);

    let completed = queue
        .complete(&again[0].id, "worker-b", Some("SUNAT_ACCEPTED"))
        .await
        .expect("complete fallo");
    assert!(completed);

    let outcomes: Vec<Option<String>> = sqlx::query_scalar(
        "SELECT outcome FROM fiscal_job_attempts WHERE job_id = $1 ORDER BY started_at",
    )
    .bind(&again[0].id)
    .fetch_all(&schema.pool)
    .await
    .expect("no se pudo leer historial");
    assert_eq!(
        outcomes,
        vec![
            Some("lease_expired".to_string()),
            Some("completed".to_string())
        ]
    );

    let status: String = sqlx::query_scalar("SELECT status FROM fiscal_jobs WHERE id = $1")
        .bind(&again[0].id)
        .fetch_one(&schema.pool)
        .await
        .unwrap();
    assert_eq!(status, "COMPLETED");
    schema.cleanup().await;
}

#[tokio::test]
async fn retry_exhaustion_moves_to_manual_review() {
    let schema = TestSchema::new().await;
    schema.insert_job("entity-a", 100, 1).await;
    let queue = WorkerQueue::new(schema.pool.clone(), 60);

    let claimed = queue.claim("worker-a", 1).await.unwrap();
    let status = queue
        .retry(&claimed[0].id, "worker-a", 15, "SUNAT_PROCESSING", None)
        .await
        .expect("retry fallo");
    assert_eq!(status.as_deref(), Some("MANUAL_REVIEW"));

    let persisted: String = sqlx::query_scalar("SELECT status FROM fiscal_jobs WHERE id = $1")
        .bind(&claimed[0].id)
        .fetch_one(&schema.pool)
        .await
        .unwrap();
    assert_eq!(persisted, "MANUAL_REVIEW");
    schema.cleanup().await;
}

#[tokio::test]
async fn advisory_lock_scopes_fiscal_identity() {
    let schema = TestSchema::new().await;
    let queue = WorkerQueue::new(schema.pool.clone(), 60);

    let first = queue
        .try_identity_lock("tenant-a:20123456789:BETA")
        .await
        .expect("advisory lock fallo");
    assert!(first.is_some());

    let second = queue
        .try_identity_lock("tenant-a:20123456789:BETA")
        .await
        .expect("advisory lock fallo");
    assert!(second.is_none());

    let mut first = first.unwrap();
    first.release().await.expect("unlock fallo");
    let third = queue
        .try_identity_lock("tenant-a:20123456789:BETA")
        .await
        .expect("advisory lock fallo");
    assert!(third.is_some());
    if let Some(mut lock) = third {
        lock.release().await.unwrap();
    }
    schema.cleanup().await;
}
