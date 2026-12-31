use std::collections::BTreeSet;

use serde::{Deserialize, Serialize};
use serde_json::Value;
use sqlx::postgres::PgPool;
use sqlx::Row;
use tracing::{info, warn};
use uuid::Uuid;

use crate::key::{normalize_document_type, normalize_environment, normalize_number, normalize_series, validate_ruc};
use crate::model::ArtifactKind;
use crate::storage::Storage;

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct BackfillSummary {
    pub scanned: u64,
    pub queued: u64,
    pub skipped: u64,
}

pub async fn run_backfill(
    pool: &PgPool,
    storage: &Storage,
    max_attempts: i32,
) -> Result<BackfillSummary, sqlx::Error> {
    run_backfill_for_tenant(pool, storage, max_attempts, None).await
}

pub async fn run_backfill_for_tenant(
    pool: &PgPool,
    storage: &Storage,
    max_attempts: i32,
    tenant_id: Option<&str>,
) -> Result<BackfillSummary, sqlx::Error> {
    let mut summary = BackfillSummary::default();
    backfill_emissions(pool, storage, max_attempts, tenant_id, &mut summary).await?;
    backfill_notes(pool, storage, max_attempts, tenant_id, &mut summary).await?;
    info!(
        tenant_id = tenant_id.unwrap_or(""),
        scanned = summary.scanned,
        queued = summary.queued,
        skipped = summary.skipped,
        "r2_backfill_finished"
    );
    Ok(summary)
}

async fn backfill_emissions(
    pool: &PgPool,
    storage: &Storage,
    max_attempts: i32,
    tenant_id: Option<&str>,
    summary: &mut BackfillSummary,
) -> Result<(), sqlx::Error> {
    let rows = if let Some(tenant_id) = tenant_id {
        sqlx::query(
            r#"
            SELECT id, tenant_id, environment, document_type, document_series,
                   document_number, request_payload, xml_path, cdr_zip_path, pdf_path
            FROM fiscal_emissions
            WHERE tenant_id = $1
            "#,
        )
        .bind(tenant_id)
        .fetch_all(pool)
        .await?
    } else {
        sqlx::query(
            r#"
            SELECT id, tenant_id, environment, document_type, document_series,
                   document_number, request_payload, xml_path, cdr_zip_path, pdf_path
            FROM fiscal_emissions
            "#,
        )
        .fetch_all(pool)
        .await?
    };
    for row in rows {
        summary.scanned += 1;
        let id: String = row.try_get("id")?;
        let tenant_id: String = row.try_get("tenant_id")?;
        let environment_raw: Option<String> = row.try_get("environment").ok().flatten();
        let document_type_raw: Option<String> = row.try_get("document_type").ok().flatten();
        let series_raw: Option<String> = row.try_get("document_series").ok().flatten();
        let number_raw: Option<i32> = row.try_get("document_number").ok().flatten();
        let payload_raw: Option<String> = row.try_get("request_payload").ok().flatten();
        let payload = payload_raw
            .as_deref()
            .and_then(|raw| serde_json::from_str::<Value>(raw).ok());

        let environment = match normalize_environment(environment_raw.as_deref().unwrap_or("")) {
            Ok(value) => value,
            Err(_) => {
                summary.skipped += 1;
                continue;
            }
        };
        let ruc = match payload
            .as_ref()
            .and_then(|value| value.get("issuer"))
            .and_then(|value| value.get("ruc"))
            .and_then(|value| value.as_str())
            .map(validate_ruc)
        {
            Some(Ok(value)) => value,
            _ => {
                summary.skipped += 1;
                continue;
            }
        };
        let payload_document_type = payload
            .as_ref()
            .and_then(|value| value.get("document"))
            .and_then(|value| value.get("type"))
            .and_then(|value| value.as_str());
        let document_type = document_type_for_emission(
            document_type_raw.as_deref(),
            payload_document_type,
        );
        let document_type = match document_type.and_then(|value| normalize_document_type(&value).ok()) {
            Some(value) => value,
            None => {
                summary.skipped += 1;
                continue;
            }
        };
        let series = match series_raw.as_deref().map(normalize_series) {
            Some(Ok(value)) => value,
            _ => {
                summary.skipped += 1;
                continue;
            }
        };
        let number = match number_raw.map(normalize_number) {
            Some(Ok(value)) => value as i32,
            _ => {
                summary.skipped += 1;
                continue;
            }
        };
        let artifacts = [
            (ArtifactKind::Xml, row.try_get::<Option<String>, _>("xml_path").ok().flatten()),
            (ArtifactKind::Cdr, row.try_get::<Option<String>, _>("cdr_zip_path").ok().flatten()),
            (ArtifactKind::Pdf, row.try_get::<Option<String>, _>("pdf_path").ok().flatten()),
        ];
        enqueue_artifacts(
            pool,
            storage,
            max_attempts,
            summary,
            &tenant_id,
            "FISCAL_EMISSION",
            &id,
            &environment,
            &ruc,
            &document_type,
            &series,
            number,
            &artifacts,
        )
        .await?;
    }
    Ok(())
}

async fn backfill_notes(
    pool: &PgPool,
    storage: &Storage,
    max_attempts: i32,
    tenant_id: Option<&str>,
    summary: &mut BackfillSummary,
) -> Result<(), sqlx::Error> {
    for (table, entity_type, default_doc) in [
        ("fiscal_credit_notes", "CREDIT_NOTE", "07"),
        ("fiscal_debit_notes", "DEBIT_NOTE", "08"),
    ] {
        let rows = if let Some(tenant_id) = tenant_id {
            let sql = format!(
                r#"
                SELECT id, tenant_id, environment, issuer_ruc, document_type, series,
                       number, xml_path, cdr_path, pdf_path
                FROM {table}
                WHERE tenant_id = $1
                "#
            );
            sqlx::query(&sql)
                .bind(tenant_id)
                .fetch_all(pool)
                .await?
        } else {
            let sql = format!(
                r#"
                SELECT id, tenant_id, environment, issuer_ruc, document_type, series,
                       number, xml_path, cdr_path, pdf_path
                FROM {table}
                "#
            );
            sqlx::query(&sql).fetch_all(pool).await?
        };
        for row in rows {
            summary.scanned += 1;
            let id: String = row.try_get("id")?;
            let tenant_id: String = row.try_get("tenant_id")?;
            let environment_raw: Option<String> = row.try_get("environment").ok().flatten();
            let ruc_raw: Option<String> = row.try_get("issuer_ruc").ok().flatten();
            let document_type_raw: Option<String> = row.try_get("document_type").ok().flatten();
            let series_raw: Option<String> = row.try_get("series").ok().flatten();
            let number_raw: Option<i32> = row.try_get("number").ok().flatten();

            let environment = match normalize_environment(environment_raw.as_deref().unwrap_or("")) {
                Ok(value) => value,
                Err(_) => {
                    summary.skipped += 1;
                    continue;
                }
            };
            let ruc = match ruc_raw.as_deref().map(validate_ruc) {
                Some(Ok(value)) => value,
                _ => {
                    summary.skipped += 1;
                    continue;
                }
            };
            let document_type = match normalize_document_type(
                document_type_raw.as_deref().unwrap_or(default_doc),
            ) {
                Ok(value) => value,
                Err(_) => {
                    summary.skipped += 1;
                    continue;
                }
            };
            let series = match series_raw.as_deref().map(normalize_series) {
                Some(Ok(value)) => value,
                _ => {
                    summary.skipped += 1;
                    continue;
                }
            };
            let number = match number_raw.map(normalize_number) {
                Some(Ok(value)) => value as i32,
                _ => {
                    summary.skipped += 1;
                    continue;
                }
            };
            let artifacts = [
                (ArtifactKind::Xml, row.try_get::<Option<String>, _>("xml_path").ok().flatten()),
                (ArtifactKind::Cdr, row.try_get::<Option<String>, _>("cdr_path").ok().flatten()),
                (ArtifactKind::Pdf, row.try_get::<Option<String>, _>("pdf_path").ok().flatten()),
            ];
            enqueue_artifacts(
                pool,
                storage,
                max_attempts,
                summary,
                &tenant_id,
                entity_type,
                &id,
                &environment,
                &ruc,
                &document_type,
                &series,
                number,
                &artifacts,
            )
            .await?;
        }
    }
    Ok(())
}

fn document_type_for_emission(
    document_type: Option<&str>,
    payload_type: Option<&str>,
) -> Option<String> {
    let raw = document_type.unwrap_or("").trim().to_ascii_uppercase();
    if raw == "BOLETA" || raw == "03" {
        return Some("03".to_string());
    }
    if raw == "FACTURA" || raw == "01" {
        return Some("01".to_string());
    }
    match payload_type.unwrap_or("").trim().to_ascii_lowercase().as_str() {
        "boleta" => Some("03".to_string()),
        "invoice" | "factura" => Some("01".to_string()),
        _ => None,
    }
}

#[allow(clippy::too_many_arguments)]
async fn enqueue_artifacts(
    pool: &PgPool,
    storage: &Storage,
    max_attempts: i32,
    summary: &mut BackfillSummary,
    tenant_id: &str,
    entity_type: &str,
    entity_id: &str,
    environment: &str,
    issuer_ruc: &str,
    document_type: &str,
    series: &str,
    number: i32,
    artifacts: &[(ArtifactKind, Option<String>)],
) -> Result<(), sqlx::Error> {
    let mut seen = BTreeSet::new();
    for (kind, path) in artifacts {
        let Some(path) = path.as_deref().filter(|value| !value.trim().is_empty()) else {
            continue;
        };
        if !seen.insert(*kind) {
            continue;
        }
        let (hash, size) = match storage.hash_existing(path) {
            Ok(value) => value,
            Err(error) => {
                warn!(
                    archive_entity_id = entity_id,
                    artifact_kind = kind.as_str(),
                    error_code = error.code(),
                    "r2_backfill_artifact_skipped"
                );
                summary.skipped += 1;
                continue;
            }
        };
        let inserted = upsert_archive_row(
            pool,
            max_attempts,
            tenant_id,
            entity_type,
            entity_id,
            environment,
            issuer_ruc,
            document_type,
            series,
            number,
            kind.as_str(),
            path,
            &hash,
            size,
        )
        .await?;
        if inserted {
            summary.queued += 1;
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
async fn upsert_archive_row(
    pool: &PgPool,
    max_attempts: i32,
    tenant_id: &str,
    entity_type: &str,
    entity_id: &str,
    environment: &str,
    issuer_ruc: &str,
    document_type: &str,
    series: &str,
    number: i32,
    artifact_kind: &str,
    source_path: &str,
    source_hash: &str,
    source_size: i64,
) -> Result<bool, sqlx::Error> {
    let result = sqlx::query(
        r#"
        INSERT INTO fiscal_artifact_archives (
            id, public_token, tenant_id, entity_type, entity_id, environment, issuer_ruc,
            document_type, series, number, artifact_kind, source_path,
            source_hash, source_size, status, attempt_count, max_attempts
        ) VALUES (
            $1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14,
            'PENDING', 0, $15
        )
        ON CONFLICT (tenant_id, entity_type, entity_id, artifact_kind)
        DO UPDATE SET
            environment = EXCLUDED.environment,
            issuer_ruc = EXCLUDED.issuer_ruc,
            document_type = EXCLUDED.document_type,
            series = EXCLUDED.series,
            number = EXCLUDED.number,
            source_path = EXCLUDED.source_path,
            source_hash = EXCLUDED.source_hash,
            source_size = EXCLUDED.source_size,
            status = 'PENDING',
            attempt_count = 0,
            max_attempts = EXCLUDED.max_attempts,
            available_at = now(),
            locked_by = NULL,
            locked_until = NULL,
            bucket = NULL,
            object_key = NULL,
            etag = NULL,
            archived_size = NULL,
            archived_at = NULL,
            last_error_code = NULL,
            last_error_message = NULL,
            updated_at = now()
        WHERE fiscal_artifact_archives.source_hash IS DISTINCT FROM EXCLUDED.source_hash
        "#,
    )
    .bind(Uuid::new_v4().to_string())
    .bind(Uuid::new_v4().simple().to_string())
    .bind(tenant_id)
    .bind(entity_type)
    .bind(entity_id)
    .bind(environment)
    .bind(issuer_ruc)
    .bind(document_type)
    .bind(series)
    .bind(number)
    .bind(artifact_kind)
    .bind(source_path)
    .bind(source_hash)
    .bind(source_size)
    .bind(max_attempts)
    .execute(pool)
    .await?;
    Ok(result.rows_affected() > 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn emission_document_type_normalization_handles_labels_and_payload() {
        assert_eq!(document_type_for_emission(Some("FACTURA"), None).as_deref(), Some("01"));
        assert_eq!(document_type_for_emission(Some("BOLETA"), None).as_deref(), Some("03"));
        assert_eq!(document_type_for_emission(None, Some("boleta")).as_deref(), Some("03"));
        assert_eq!(document_type_for_emission(None, Some("invoice")).as_deref(), Some("01"));
        assert_eq!(document_type_for_emission(Some("OTRO"), Some("other")), None);
    }
}
