use std::io::{Cursor, Write};
use std::path::Path;
use std::str::FromStr;
use std::sync::Arc;

use r2_archiver::backfill::run_backfill;
use r2_archiver::model::{ArchiveRow, ArchivedInfo};
use r2_archiver::queue::{ArchiveQueue, CLAIM_SQL};
use r2_archiver::storage::Storage;
use sqlx::postgres::{PgConnectOptions, PgPool, PgPoolOptions};
use uuid::Uuid;

const ARCHIVE_TABLE_SQL: &str = r#"
CREATE TABLE fiscal_artifact_archives (
    id VARCHAR(36) PRIMARY KEY,
    public_token VARCHAR(32) NOT NULL UNIQUE,
    tenant_id VARCHAR(36) NOT NULL,
    entity_type VARCHAR(24) NOT NULL,
    entity_id VARCHAR(36) NOT NULL,
    environment VARCHAR(16) NOT NULL,
    issuer_ruc VARCHAR(11) NOT NULL,
    document_type VARCHAR(2) NOT NULL,
    series VARCHAR(4) NOT NULL,
    number INTEGER NOT NULL,
    artifact_kind VARCHAR(4) NOT NULL,
    source_path TEXT NOT NULL,
    source_hash VARCHAR(64) NOT NULL,
    source_size BIGINT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'PENDING',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 8,
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    locked_by VARCHAR(128),
    locked_until TIMESTAMPTZ,
    bucket VARCHAR(255),
    object_key TEXT,
    etag VARCHAR(255),
    archived_size BIGINT,
    archived_at TIMESTAMPTZ,
    last_error_code VARCHAR(64),
    last_error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, entity_type, entity_id, artifact_kind)
)
"#;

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
            .max_connections(2)
            .connect(&url)
            .await
            .expect("PostgreSQL de pruebas no disponible");
        let schema = format!("r2_archiver_test_{}", Uuid::new_v4().simple());
        sqlx::query(&format!("CREATE SCHEMA \"{schema}\""))
            .execute(&admin)
            .await
            .expect("no se pudo crear schema de prueba");
        let options = PgConnectOptions::from_str(&url)
            .expect("URL PostgreSQL invalida")
            .options([("search_path", schema.clone())]);
        let pool = PgPoolOptions::new()
            .max_connections(8)
            .connect_with(options)
            .await
            .expect("no se pudo conectar al schema de prueba");
        for statement in schema_statements() {
            sqlx::query(&statement)
                .execute(&pool)
                .await
                .expect("no se pudo crear esquema de prueba");
        }
        Self {
            pool,
            admin,
            schema,
        }
    }

    async fn insert_archive(
        &self,
        tenant_id: &str,
        entity_id: &str,
        kind: &str,
        status: &str,
        max_attempts: i32,
    ) -> String {
        let id = Uuid::new_v4().to_string();
        sqlx::query(
            r#"
            INSERT INTO fiscal_artifact_archives (
                id, public_token, tenant_id, entity_type, entity_id, environment, issuer_ruc,
                document_type, series, number, artifact_kind, source_path,
                source_hash, source_size, status, max_attempts
            ) VALUES (
                $1, $2, $3, 'FISCAL_EMISSION', $4, 'PRODUCTION', '20608856197',
                '01', 'F001', 123, $5, 'storage/sunat/x.xml',
                'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
                10, $6, $7
            )
            "#,
        )
        .bind(&id)
        .bind(Uuid::new_v4().simple().to_string())
        .bind(tenant_id)
        .bind(entity_id)
        .bind(kind)
        .bind(status)
        .bind(max_attempts)
        .execute(&self.pool)
        .await
        .expect("no se pudo insertar archive de prueba");
        id
    }

    async fn cleanup(self) {
        self.pool.close().await;
        sqlx::query(&format!("DROP SCHEMA \"{}\" CASCADE", self.schema))
            .execute(&self.admin)
            .await
            .expect("no se pudo limpiar schema");
        self.admin.close().await;
    }
}

fn schema_statements() -> Vec<String> {
    vec![
        "CREATE TABLE tenants (id VARCHAR(36) PRIMARY KEY, slug VARCHAR(100) NOT NULL)".to_string(),
        "INSERT INTO tenants (id, slug) VALUES ('tenant-a', 'body-plus'), ('tenant-b', 'other')".to_string(),
        ARCHIVE_TABLE_SQL.to_string(),
        r#"
        CREATE TABLE fiscal_emissions (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL,
            environment VARCHAR(16),
            document_type VARCHAR(20),
            document_series VARCHAR(4),
            document_number INTEGER,
            request_payload TEXT,
            xml_path TEXT,
            cdr_zip_path TEXT,
            pdf_path TEXT
        )
        "#
        .to_string(),
        r#"
        CREATE TABLE fiscal_credit_notes (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL,
            environment VARCHAR(16),
            issuer_ruc VARCHAR(11),
            document_type VARCHAR(2),
            series VARCHAR(4),
            number INTEGER,
            xml_path TEXT,
            cdr_path TEXT,
            pdf_path TEXT
        )
        "#
        .to_string(),
        r#"
        CREATE TABLE fiscal_debit_notes (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id VARCHAR(36) NOT NULL,
            environment VARCHAR(16),
            issuer_ruc VARCHAR(11),
            document_type VARCHAR(2),
            series VARCHAR(4),
            number INTEGER,
            xml_path TEXT,
            cdr_path TEXT,
            pdf_path TEXT
        )
        "#
        .to_string(),
    ]
}

#[tokio::test]
async fn concurrent_claimers_do_not_share_rows() {
    assert!(CLAIM_SQL.contains("FOR UPDATE SKIP LOCKED"));
    let schema = TestSchema::new().await;
    schema
        .insert_archive("tenant-a", "entity-a", "XML", "PENDING", 8)
        .await;
    schema
        .insert_archive("tenant-a", "entity-b", "XML", "PENDING", 8)
        .await;
    let queue = ArchiveQueue::new(schema.pool.clone(), 60);

    let (first, second) = tokio::join!(
        queue.claim("worker-a", 1),
        queue.claim("worker-b", 1)
    );
    let first = first.expect("claim worker-a fallo");
    let second = second.expect("claim worker-b fallo");
    assert_eq!(first.len(), 1);
    assert_eq!(second.len(), 1);
    assert_ne!(first[0].id, second[0].id);
    assert_eq!(first[0].attempt_count, 1);
    assert_eq!(first[0].status, "RUNNING");
    schema.cleanup().await;
}

#[tokio::test]
async fn lease_is_renewed_and_expired_lease_is_recovered() {
    let schema = TestSchema::new().await;
    let id = schema
        .insert_archive("tenant-a", "entity-a", "PDF", "PENDING", 8)
        .await;
    let queue = ArchiveQueue::new(schema.pool.clone(), 60);
    let claimed = queue.claim("worker-a", 1).await.unwrap();
    assert_eq!(claimed.len(), 1);
    assert_eq!(claimed[0].id, id);
    let initial_until = claimed[0].locked_until.unwrap();

    assert!(queue.heartbeat(&id, "worker-a").await.unwrap());
    let renewed: chrono::DateTime<chrono::Utc> =
        sqlx::query_scalar("SELECT locked_until FROM fiscal_artifact_archives WHERE id = $1")
            .bind(&id)
            .fetch_one(&schema.pool)
            .await
            .unwrap();
    assert!(renewed > initial_until);

    sqlx::query(
        "UPDATE fiscal_artifact_archives SET locked_until = now() - interval '5 seconds' WHERE id = $1",
    )
    .bind(&id)
    .execute(&schema.pool)
    .await
    .unwrap();
    let recovered = queue.recover_expired_leases(10).await.unwrap();
    assert_eq!(recovered, 1);
    let status: String =
        sqlx::query_scalar("SELECT status FROM fiscal_artifact_archives WHERE id = $1")
            .bind(&id)
            .fetch_one(&schema.pool)
            .await
            .unwrap();
    assert_eq!(status, "RETRY_WAIT");

    let again = queue.claim("worker-b", 1).await.unwrap();
    assert_eq!(again.len(), 1);
    assert_eq!(again[0].id, id);
    assert_eq!(again[0].attempt_count, 2);

    let info = ArchivedInfo {
        bucket: "bucket".to_string(),
        object_key: "tutofact/body-plus/PRODUCTION/key.xml".to_string(),
        etag: Some("etag-1".to_string()),
        archived_size: 10,
    };
    assert!(queue
        .mark_archived(&id, "worker-b", &info)
        .await
        .unwrap());
    let row = sqlx::query_as::<_, ArchiveRow>(
        "SELECT * FROM fiscal_artifact_archives WHERE id = $1",
    )
    .bind(&id)
    .fetch_one(&schema.pool)
    .await
    .unwrap();
    assert_eq!(row.status, "ARCHIVED");
    assert_eq!(row.bucket.as_deref(), Some("bucket"));
    assert_eq!(row.object_key.as_deref(), Some(info.object_key.as_str()));
    assert_eq!(row.etag.as_deref(), Some("etag-1"));
    assert_eq!(row.archived_size, Some(10));
    assert!(row.archived_at.is_some());
    assert!(row.locked_by.is_none());
    assert!(row.locked_until.is_none());
    schema.cleanup().await;
}

#[tokio::test]
async fn transient_failures_retry_until_max_attempts_then_fail() {
    let schema = TestSchema::new().await;
    let id = schema
        .insert_archive("tenant-a", "entity-a", "XML", "PENDING", 2)
        .await;
    let queue = Arc::new(ArchiveQueue::new(schema.pool.clone(), 60));
    let first = queue.claim("worker-a", 1).await.unwrap().remove(0);
    let status = queue
        .mark_retry(&first, "worker-a", "S3_TIMEOUT", "timeout", 10)
        .await
        .unwrap();
    assert_eq!(status.as_deref(), Some("RETRY_WAIT"));
    sqlx::query("UPDATE fiscal_artifact_archives SET available_at = now() - interval '1 second' WHERE id = $1")
        .bind(&id)
        .execute(&schema.pool)
        .await
        .unwrap();
    let second = queue.claim("worker-a", 1).await.unwrap().remove(0);
    assert_eq!(second.attempt_count, 2);
    let status = queue
        .mark_retry(&second, "worker-a", "S3_TIMEOUT", "timeout", 10)
        .await
        .unwrap();
    assert_eq!(status.as_deref(), Some("FAILED"));

    let id2 = schema
        .insert_archive("tenant-a", "entity-b", "PDF", "PENDING", 8)
        .await;
    let claimed = queue.claim("worker-a", 1).await.unwrap().remove(0);
    assert_eq!(claimed.id, id2);
    assert!(queue
        .mark_permanent_failure(&claimed.id, "worker-a", "SOURCE_HASH_MISMATCH", "hash mismatch")
        .await
        .unwrap());
    let failed: (String, Option<String>) = sqlx::query_as(
        "SELECT status, last_error_code FROM fiscal_artifact_archives WHERE id = $1",
    )
    .bind(&id2)
    .fetch_one(&schema.pool)
    .await
    .unwrap();
    assert_eq!(failed.0, "FAILED");
    assert_eq!(failed.1.as_deref(), Some("SOURCE_HASH_MISMATCH"));
    schema.cleanup().await;
}

fn write_fixture(root: &Path, relative: &str, bytes: &[u8]) {
    let target = root.join(relative);
    std::fs::create_dir_all(target.parent().unwrap()).unwrap();
    std::fs::write(target, bytes).unwrap();
}

fn zip_bytes(xml: &[u8]) -> Vec<u8> {
    let mut cursor = Cursor::new(Vec::new());
    {
        let mut writer = zip::ZipWriter::new(&mut cursor);
        writer
            .start_file(
                "R-20608856197-01-F001-00000001.xml",
                zip::write::SimpleFileOptions::default(),
            )
            .unwrap();
        writer.write_all(xml).unwrap();
        writer.finish().unwrap();
    }
    cursor.into_inner()
}

#[tokio::test]
async fn backfill_is_idempotent_and_does_not_reset_archived_same_hash() {
    let schema = TestSchema::new().await;
    let root = std::env::temp_dir().join(format!("r2-backfill-{}", Uuid::new_v4()));
    let storage = Storage::new(&root);

    let xml_rel = "storage/sunat/xml/20608856197/01/F001-00000001/a.xml";
    let pdf_rel = "storage/sunat/pdf/20608856197/01/F001-00000001/a.pdf";
    let cdr_rel = "storage/sunat/cdr/20608856197/01/F001-00000001/a.zip";
    write_fixture(&root, xml_rel, b"<Invoice/>");
    write_fixture(&root, pdf_rel, b"%PDF-1.4\n");
    write_fixture(&root, cdr_rel, &zip_bytes(b"<ApplicationResponse/>"));

    sqlx::query(
        r#"
        INSERT INTO fiscal_emissions (
            id, tenant_id, environment, document_type, document_series,
            document_number, request_payload, xml_path, cdr_zip_path, pdf_path
        ) VALUES (
            'emission-1', 'tenant-a', 'PRODUCTION', 'FACTURA', 'F001', 1,
            '{"issuer":{"ruc":"20608856197"},"document":{"type":"invoice"}}',
            $1, $2, $3
        )
        "#,
    )
    .bind(xml_rel)
    .bind(cdr_rel)
    .bind(pdf_rel)
    .execute(&schema.pool)
    .await
    .unwrap();

    let first = run_backfill(&schema.pool, &storage, 8).await.unwrap();
    assert_eq!(first.queued, 3);
    let rows: Vec<(String, String, i64)> = sqlx::query_as(
        "SELECT artifact_kind, status, source_size FROM fiscal_artifact_archives ORDER BY artifact_kind",
    )
    .fetch_all(&schema.pool)
    .await
    .unwrap();
    assert_eq!(rows.len(), 3);
    assert!(rows.iter().all(|row| row.1 == "PENDING"));

    sqlx::query(
        "UPDATE fiscal_artifact_archives SET status = 'ARCHIVED', object_key = 'x', archived_at = now() WHERE artifact_kind = 'PDF'",
    )
    .execute(&schema.pool)
    .await
    .unwrap();
    let second = run_backfill(&schema.pool, &storage, 8).await.unwrap();
    assert_eq!(second.queued, 0);
    let (status, object_key): (String, Option<String>) = sqlx::query_as(
        "SELECT status, object_key FROM fiscal_artifact_archives WHERE artifact_kind = 'PDF'",
    )
    .fetch_one(&schema.pool)
    .await
    .unwrap();
    assert_eq!(status, "ARCHIVED");
    assert_eq!(object_key.as_deref(), Some("x"));
    let count: i64 = sqlx::query_scalar("SELECT count(*) FROM fiscal_artifact_archives")
        .fetch_one(&schema.pool)
        .await
        .unwrap();
    assert_eq!(count, 3);

    write_fixture(&root, xml_rel, b"<Invoice><Changed/></Invoice>");
    let third = run_backfill(&schema.pool, &storage, 8).await.unwrap();
    assert_eq!(third.queued, 1);
    let (status, object_key): (String, Option<String>) = sqlx::query_as(
        "SELECT status, object_key FROM fiscal_artifact_archives WHERE artifact_kind = 'XML'",
    )
    .fetch_one(&schema.pool)
    .await
    .unwrap();
    assert_eq!(status, "PENDING");
    assert_eq!(object_key, None);

    let _ = std::fs::remove_dir_all(&root);
    schema.cleanup().await;
}

#[test]
fn disabled_flag_exits_zero_without_r2_or_database_env() {
    let binary = env!("CARGO_BIN_EXE_r2-archiver");
    for args in [vec![], vec!["backfill".to_string()]] {
        let output = std::process::Command::new(binary)
            .args(args)
            .env_clear()
            .env("PATH", std::env::var("PATH").unwrap_or_default())
            .env("LIBREFACT_R2_ARCHIVE_ENABLED", "0")
            .output()
            .expect("no se pudo ejecutar r2-archiver");
        assert!(output.status.success());
        let combined = format!(
            "{}{}",
            String::from_utf8_lossy(&output.stdout),
            String::from_utf8_lossy(&output.stderr)
        );
        assert!(combined.contains("r2_archiver_disabled"), "{combined}");
    }
}
