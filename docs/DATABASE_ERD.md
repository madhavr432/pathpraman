# Database relationship map

Operational foreign keys (simplified):

```mermaid
erDiagram
 RUNS ||--o{ FILES : registers
 RUNS ||--o{ REQUIREMENTS : defines
 RUNS ||--o{ FINDINGS : contains
 FILES ||--o{ EXTRACTION_RECORDS : extracted_from
 FILES ||--o{ FINDING_SOURCES : evidence
 FINDINGS ||--o{ FINDING_SOURCES : supported_by
 FINDINGS ||--o{ OFFICER_DECISIONS : reviewed_by
 REQUIREMENTS o|--o{ FINDINGS : associated_rule
 RUNS ||--o{ COMPLETENESS_ITEMS : checks
 COMPLETENESS_ITEMS ||--o{ COMPLETENESS_DECISIONS : decisions
 RUNS ||--o{ PIPELINE_EVENTS : records
 RUNS ||--o{ JUDGEMENT_ITEMS : contains
 JUDGEMENT_ITEMS ||--o{ JUDGEMENT_EVENTS : decisions
 OFFICER_DECISIONS ||--o| REVALIDATION_QUEUE : triggers
 FINDINGS ||--o{ REVISION_LINKS : links
 RUNS |o--o{ CHAT_SESSIONS : scopes
 CHAT_SESSIONS ||--o{ CHAT_MESSAGES : contains
 RUNS |o--o{ CHAT_MESSAGES : references
 STANDARD_DOCUMENTS ||--o{ STANDARD_DOC_CHUNKS : chunks
 STANDARD_DOC_CHUNKS ||--|| STANDARD_DOC_CHUNKS_FTS : indexes
```

DuckDB schedule_rows, tcs_rows, cost_rows, curve_rows and kmz_features refer logically to SQLite runs/files through run_id and file_id. comparison_results refers to sources in structured JSON. Semantic chunks refer to run/file/source hashes. No cross-engine SQL foreign keys. The SQLite DDL is authoritative for exact composite keys and constraints.
