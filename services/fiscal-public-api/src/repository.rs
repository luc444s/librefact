use async_trait::async_trait;
use sqlx::postgres::PgPool;
use sqlx::Row;

use crate::model::{RepoError, SearchQuery, SearchRepository, SearchResult};

pub struct PostgresSearchRepository {
    pool: PgPool,
}

impl PostgresSearchRepository {
    pub fn new(pool: PgPool) -> Self {
        Self { pool }
    }

    async fn search_emission(
        &self,
        query: &SearchQuery,
    ) -> Result<Option<SearchResult>, RepoError> {
        let document_type = match query.document_type.as_str() {
            "01" => "FACTURA",
            "03" => "BOLETA",
            _ => return Ok(None),
        };
        let row = sqlx::query(EMISSION_LOOKUP_SQL)
            .bind(&query.ruc)
            .bind(document_type)
            .bind(&query.series)
            .bind(query.number)
            .bind(query.total_cents)
            .fetch_optional(&self.pool)
            .await
            .map_err(|_| RepoError::Unavailable)?;
        Ok(row.map(|row| map_row(row, query)))
    }

    async fn search_note(
        &self,
        query: &SearchQuery,
        entity_type: &'static str,
        sql: &'static str,
    ) -> Result<Option<SearchResult>, RepoError> {
        let row = sqlx::query(sql)
            .bind(&query.ruc)
            .bind(entity_type)
            .bind(&query.document_type)
            .bind(&query.series)
            .bind(query.number)
            .bind(query.total_cents)
            .fetch_optional(&self.pool)
            .await
            .map_err(|_| RepoError::Unavailable)?;
        Ok(row.map(|row| map_row(row, query)))
    }
}

fn map_row(row: sqlx::postgres::PgRow, query: &SearchQuery) -> SearchResult {
    let series: String = row.get("series");
    let number: i32 = row.get("number");
    SearchResult {
        document_type: query.document_type.clone(),
        document_type_label: query.document_type_label,
        series,
        number,
        total: query.total_string(),
        pdf_token: row.get("pdf_token"),
        xml_token: row.get("xml_token"),
        cdr_token: row.get("cdr_token"),
    }
}

#[async_trait]
impl SearchRepository for PostgresSearchRepository {
    async fn search(&self, query: &SearchQuery) -> Result<Option<SearchResult>, RepoError> {
        match query.document_type.as_str() {
            "01" | "03" => self.search_emission(query).await,
            "07" => {
                self.search_note(query, "CREDIT_NOTE", CREDIT_NOTE_LOOKUP_SQL)
                    .await
            }
            "08" => {
                self.search_note(query, "DEBIT_NOTE", DEBIT_NOTE_LOOKUP_SQL)
                    .await
            }
            _ => Ok(None),
        }
    }

    async fn ping(&self) -> Result<(), RepoError> {
        sqlx::query("SELECT 1")
            .fetch_one(&self.pool)
            .await
            .map(|_| ())
            .map_err(|_| RepoError::Unavailable)
    }
}

const EMISSION_LOOKUP_SQL: &str = r#"
SELECT
    e.document_series AS series,
    e.document_number AS number,
    pdf.public_token AS pdf_token,
    xml.public_token AS xml_token,
    cdr.public_token AS cdr_token
FROM fiscal_emissions e
JOIN fiscal_artifact_archives pdf
  ON pdf.tenant_id = e.tenant_id
 AND pdf.entity_type = 'FISCAL_EMISSION'
 AND pdf.entity_id = e.id
 AND pdf.artifact_kind = 'PDF'
 AND pdf.status = 'ARCHIVED'
LEFT JOIN fiscal_artifact_archives xml
  ON xml.tenant_id = e.tenant_id
 AND xml.entity_type = 'FISCAL_EMISSION'
 AND xml.entity_id = e.id
 AND xml.artifact_kind = 'XML'
 AND xml.status = 'ARCHIVED'
LEFT JOIN fiscal_artifact_archives cdr
  ON cdr.tenant_id = e.tenant_id
 AND cdr.entity_type = 'FISCAL_EMISSION'
 AND cdr.entity_id = e.id
 AND cdr.artifact_kind = 'CDR'
 AND cdr.status = 'ARCHIVED'
WHERE e.issuer_ruc = $1
  AND e.document_type = $2
  AND e.environment = 'PRODUCTION'
  AND e.status IN ('ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS')
  AND e.document_series = $3
  AND e.document_number = $4
  AND e.total_amount IS NOT NULL
  AND (e.total_amount * 100) = $5::bigint
LIMIT 1
"#;

const CREDIT_NOTE_LOOKUP_SQL: &str = r#"
SELECT
    n.series AS series,
    n.number AS number,
    pdf.public_token AS pdf_token,
    xml.public_token AS xml_token,
    cdr.public_token AS cdr_token
FROM fiscal_credit_notes n
JOIN fiscal_artifact_archives pdf
  ON pdf.tenant_id = n.tenant_id
 AND pdf.entity_type = $2
 AND pdf.entity_id = n.id
 AND pdf.artifact_kind = 'PDF'
 AND pdf.status = 'ARCHIVED'
LEFT JOIN fiscal_artifact_archives xml
  ON xml.tenant_id = n.tenant_id
 AND xml.entity_type = $2
 AND xml.entity_id = n.id
 AND xml.artifact_kind = 'XML'
 AND xml.status = 'ARCHIVED'
LEFT JOIN fiscal_artifact_archives cdr
  ON cdr.tenant_id = n.tenant_id
 AND cdr.entity_type = $2
 AND cdr.entity_id = n.id
 AND cdr.artifact_kind = 'CDR'
 AND cdr.status = 'ARCHIVED'
WHERE n.issuer_ruc = $1
  AND n.environment = 'PRODUCTION'
  AND n.document_type = $3
  AND n.tax_status IN ('ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS')
  AND n.series = $4
  AND n.number = $5
  AND n.total IS NOT NULL
  AND (n.total * 100) = $6::bigint
LIMIT 1
"#;

const DEBIT_NOTE_LOOKUP_SQL: &str = r#"
SELECT
    n.series AS series,
    n.number AS number,
    pdf.public_token AS pdf_token,
    xml.public_token AS xml_token,
    cdr.public_token AS cdr_token
FROM fiscal_debit_notes n
JOIN fiscal_artifact_archives pdf
  ON pdf.tenant_id = n.tenant_id
 AND pdf.entity_type = $2
 AND pdf.entity_id = n.id
 AND pdf.artifact_kind = 'PDF'
 AND pdf.status = 'ARCHIVED'
LEFT JOIN fiscal_artifact_archives xml
  ON xml.tenant_id = n.tenant_id
 AND xml.entity_type = $2
 AND xml.entity_id = n.id
 AND xml.artifact_kind = 'XML'
 AND xml.status = 'ARCHIVED'
LEFT JOIN fiscal_artifact_archives cdr
  ON cdr.tenant_id = n.tenant_id
 AND cdr.entity_type = $2
 AND cdr.entity_id = n.id
 AND cdr.artifact_kind = 'CDR'
 AND cdr.status = 'ARCHIVED'
WHERE n.issuer_ruc = $1
  AND n.environment = 'PRODUCTION'
  AND n.document_type = $3
  AND n.tax_status IN ('ACCEPTED', 'ACCEPTED_WITH_OBSERVATIONS')
  AND n.series = $4
  AND n.number = $5
  AND n.total IS NOT NULL
  AND (n.total * 100) = $6::bigint
LIMIT 1
"#;
