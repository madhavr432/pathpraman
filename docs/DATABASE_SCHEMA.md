# Database schema

Current V2 contract. SQLite operational state and DuckDB engineering rows share run_id/file_id; cross-store references are application-enforced. Vector storage is derived, not the source of engineering truth. No schema changes are needed for the current integration.

## Physical schema files

- `dpr_database_v2/backend/app/db/schema.sql`: SQLite (14 core tables + 4 chatbot/standards tables + `standard_doc_chunks_fts` FTS5).
- `dpr_database_v2/backend/app/db/analytical_schema.sql`: DuckDB (6 core tables).
- `sqlite_vector_store.py`: SQLite vector chunks (`sqlite-vec`) and FTS5.

## SQLite operational

### `completeness_decisions`

| Column | Declared type | Key / nullability |
|---|---|---|
| `decision_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `item_id` | TEXT | NOT NULL |
| `decision` | TEXT | NOT NULL |
| `reviewer` | TEXT | NOT NULL |
| `note` | TEXT | Nullable |
| `created_at` | TEXT | NOT NULL |

### `completeness_items`

| Column | Declared type | Key / nullability |
|---|---|---|
| `item_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `category` | TEXT | NOT NULL |
| `required_document` | TEXT | NOT NULL |
| `status` | TEXT | NOT NULL |
| `source_file_id` | TEXT | Nullable |
| `source_locator` | TEXT | Nullable |
| `notes` | TEXT | Nullable |
| `updated_at` | TEXT | NOT NULL |

### `extraction_records`

| Column | Declared type | Key / nullability |
|---|---|---|
| `record_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `file_id` | TEXT | NOT NULL |
| `extractor_name` | TEXT | NOT NULL |
| `record_type` | TEXT | NOT NULL |
| `source_locator` | TEXT | NOT NULL |
| `output_path` | TEXT | Nullable |
| `status` | TEXT | NOT NULL |
| `confidence` | REAL | Nullable |
| `error_message` | TEXT | Nullable |
| `created_at` | TEXT | NOT NULL |

### `files`

| Column | Declared type | Key / nullability |
|---|---|---|
| `file_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `original_name` | TEXT | NOT NULL |
| `relative_path` | TEXT | NOT NULL |
| `extension` | TEXT | NOT NULL |
| `size_bytes` | INTEGER | NOT NULL |
| `sha256` | TEXT | NOT NULL |
| `detected_type` | TEXT | Nullable |
| `page_count` | INTEGER | Nullable |
| `sheet_count` | INTEGER | Nullable |
| `slide_count` | INTEGER | Nullable |
| `ingestion_status` | TEXT | NOT NULL |
| `error_message` | TEXT | Nullable |
| `metadata_json` | TEXT | NOT NULL |
| `created_at` | TEXT | NOT NULL |

### `finding_sources`

| Column | Declared type | Key / nullability |
|---|---|---|
| `source_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `finding_id` | TEXT | NOT NULL |
| `file_id` | TEXT | NOT NULL |
| `source_label` | TEXT | NOT NULL |
| `page_number` | INTEGER | Nullable |
| `sheet_name` | TEXT | Nullable |
| `cell_ref` | TEXT | Nullable |
| `slide_number` | INTEGER | Nullable |
| `source_locator` | TEXT | Nullable |
| `feature_id` | TEXT | Nullable |
| `extracted_value` | TEXT | Nullable |
| `evidence_relative_path` | TEXT | Nullable |
| `bbox_json` | TEXT | Nullable |
| `extraction_status` | TEXT | NOT NULL |

### `findings`

| Column | Declared type | Key / nullability |
|---|---|---|
| `finding_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `domain` | TEXT | NOT NULL |
| `severity` | TEXT | NOT NULL |
| `tier` | TEXT | NOT NULL |
| `status` | TEXT | NOT NULL |
| `title` | TEXT | NOT NULL |
| `description` | TEXT | NOT NULL |
| `code_clause_ref` | TEXT | Nullable |
| `requirement_id` | TEXT | Nullable |
| `confidence` | REAL | Nullable |
| `review_status` | TEXT | NOT NULL |
| `rule_or_method` | TEXT | NOT NULL |
| `suggested_action` | TEXT | Nullable |
| `applicability_assumptions` | TEXT | Nullable |
| `created_at` | TEXT | NOT NULL |

### `judgement_events`

| Column | Declared type | Key / nullability |
|---|---|---|
| `event_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `item_id` | TEXT | NOT NULL |
| `decision` | TEXT | NOT NULL |
| `reviewer` | TEXT | NOT NULL |
| `note` | TEXT | Nullable |
| `created_at` | TEXT | NOT NULL |

### `judgement_items`

| Column | Declared type | Key / nullability |
|---|---|---|
| `run_id` | TEXT | PK 1 / NOT NULL |
| `item_id` | TEXT | PK 2 / NOT NULL |
| `title` | TEXT | NOT NULL |
| `source_ref` | TEXT | Nullable |

### `officer_decisions`

| Column | Declared type | Key / nullability |
|---|---|---|
| `decision_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `finding_id` | TEXT | NOT NULL |
| `decision` | TEXT | NOT NULL |
| `edited_value` | TEXT | Nullable |
| `comment` | TEXT | Nullable |
| `decided_by` | TEXT | NOT NULL |
| `decided_at` | TEXT | NOT NULL |

### `pipeline_events`

| Column | Declared type | Key / nullability |
|---|---|---|
| `event_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `stage` | TEXT | NOT NULL |
| `level` | TEXT | NOT NULL |
| `message` | TEXT | NOT NULL |
| `started_at` | TEXT | Nullable |
| `ended_at` | TEXT | Nullable |
| `created_at` | TEXT | NOT NULL |

### `requirements`

| Column | Declared type | Key / nullability |
|---|---|---|
| `run_id` | TEXT | PK 1 / NOT NULL |
| `requirement_id` | TEXT | PK 2 / NOT NULL |
| `standard_title` | TEXT | NOT NULL |
| `edition_year` | INTEGER | Nullable |
| `clause_ref` | TEXT | Nullable |
| `rule_logic_json` | TEXT | NOT NULL |
| `units` | TEXT | Nullable |
| `verification_status` | TEXT | NOT NULL |
| `applicability` | TEXT | NOT NULL |
| `authoritative_source` | TEXT | Nullable |
| `exception_source` | TEXT | Nullable |

### `revalidation_queue`

| Column | Declared type | Key / nullability |
|---|---|---|
| `decision_id` | TEXT | PK 1 |
| `run_id` | TEXT | NOT NULL |
| `finding_id` | TEXT | NOT NULL |
| `status` | TEXT | NOT NULL |
| `result_finding_id` | TEXT | Nullable |
| `note` | TEXT | Nullable |
| `updated_at` | TEXT | NOT NULL |

### `revision_links`

| Column | Declared type | Key / nullability |
|---|---|---|
| `run_id` | TEXT | PK 1 / NOT NULL |
| `finding_id` | TEXT | PK 2 / NOT NULL |
| `prior_run_id` | TEXT | PK 3 / NOT NULL |
| `prior_finding_id` | TEXT | PK 4 / NOT NULL |
| `reviewer` | TEXT | NOT NULL |
| `note` | TEXT | NOT NULL |
| `created_at` | TEXT | NOT NULL |

### `runs`

| Column | Declared type | Key / nullability |
|---|---|---|
| `run_id` | TEXT | PK 1 |
| `project_name` | TEXT | NOT NULL |
| `package_mode` | TEXT | NOT NULL |
| `status` | TEXT | NOT NULL |
| `current_stage` | TEXT | Nullable |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |
| `error_summary` | TEXT | Nullable |

### `chat_sessions`

| Column | Declared type | Key / nullability |
|---|---|---|
| `session_id` | TEXT | PK 1 |
| `run_id` | TEXT | Nullable FK -> `runs(run_id)` |
| `scope_type` | TEXT | NOT NULL (`home` \| `review`) |
| `title` | TEXT | NOT NULL |
| `language` | TEXT | NOT NULL (`en` \| `hi`) |
| `created_at` | TEXT | NOT NULL |
| `updated_at` | TEXT | NOT NULL |

### `chat_messages`

| Column | Declared type | Key / nullability |
|---|---|---|
| `message_id` | TEXT | PK 1 |
| `session_id` | TEXT | NOT NULL FK -> `chat_sessions(session_id)` |
| `run_id` | TEXT | Nullable FK -> `runs(run_id)` |
| `role` | TEXT | NOT NULL (`user` \| `assistant`) |
| `content` | TEXT | NOT NULL |
| `citations_json` | TEXT | NOT NULL (default `'[]'`) |
| `mode` | TEXT | NOT NULL (default `'grounded_llm'`) |
| `llm_status` | TEXT | NOT NULL (default `'not_used'`) |
| `created_at` | TEXT | NOT NULL |

### `standard_documents`

| Column | Declared type | Key / nullability |
|---|---|---|
| `doc_id` | TEXT | PK 1 |
| `body` | TEXT | NOT NULL (`IRC` \| `MoRTH` \| `NHAI` \| `Other`) |
| `standard_title` | TEXT | NOT NULL |
| `edition` | TEXT | NOT NULL |
| `sha256` | TEXT | NOT NULL UNIQUE |
| `page_count` | INTEGER | Nullable |
| `created_at` | TEXT | NOT NULL |

### `standard_doc_chunks` & `standard_doc_chunks_fts`

| Column | Declared type | Key / nullability |
|---|---|---|
| `id` | INTEGER | PK 1 (FTS5 content_rowid) |
| `chunk_id` | TEXT | NOT NULL UNIQUE |
| `doc_id` | TEXT | NOT NULL FK -> `standard_documents(doc_id)` |
| `page_number` | INTEGER | Nullable (`>= 1`) |
| `locator` | TEXT | NOT NULL |
| `text` | TEXT | NOT NULL |
| `created_at` | TEXT | NOT NULL |

`standard_doc_chunks_fts` indexes `text` and `locator` via SQLite FTS5 content-sync triggers (`standard_doc_chunks_ai`, `standard_doc_chunks_ad`).

## DuckDB analytical

### `comparison_results`

| Column | Declared type | Key / nullability |
|---|---|---|
| `comparison_id` | VARCHAR | PK 1 |
| `run_id` | VARCHAR | NOT NULL |
| `check_id` | VARCHAR | NOT NULL |
| `left_source` | VARCHAR | NOT NULL |
| `right_source` | VARCHAR | NOT NULL |
| `left_value` | VARCHAR | Nullable |
| `right_value` | VARCHAR | Nullable |
| `delta` | DOUBLE | Nullable |
| `unit` | VARCHAR | Nullable |
| `result_status` | VARCHAR | NOT NULL |
| `method` | VARCHAR | NOT NULL |
| `created_at` | VARCHAR | NOT NULL |

### `cost_rows`

| Column | Declared type | Key / nullability |
|---|---|---|
| `record_id` | VARCHAR | PK 1 |
| `run_id` | VARCHAR | NOT NULL |
| `file_id` | VARCHAR | NOT NULL |
| `sheet_name` | VARCHAR | NOT NULL |
| `row_ref` | VARCHAR | NOT NULL |
| `item_code` | VARCHAR | Nullable |
| `description` | VARCHAR | Nullable |
| `quantity` | DOUBLE | Nullable |
| `rate` | DOUBLE | Nullable |
| `amount` | DOUBLE | Nullable |
| `formula_status` | VARCHAR | Nullable |
| `source_locator` | VARCHAR | NOT NULL |
| `raw_json` | VARCHAR | NOT NULL |
| `units_json` | VARCHAR | NOT NULL |
| `extraction_status` | VARCHAR | NOT NULL |

### `curve_rows`

| Column | Declared type | Key / nullability |
|---|---|---|
| `record_id` | VARCHAR | PK 1 |
| `run_id` | VARCHAR | NOT NULL |
| `file_id` | VARCHAR | NOT NULL |
| `curve_type` | VARCHAR | Nullable |
| `chainage` | DOUBLE | Nullable |
| `radius_m` | DOUBLE | Nullable |
| `design_speed_kmph` | DOUBLE | Nullable |
| `source_locator` | VARCHAR | NOT NULL |
| `raw_json` | VARCHAR | NOT NULL |
| `units_json` | VARCHAR | NOT NULL |
| `chainage_basis` | VARCHAR | NOT NULL |
| `alignment_id` | VARCHAR | Nullable |
| `revision` | VARCHAR | Nullable |
| `extraction_status` | VARCHAR | NOT NULL |

### `kmz_features`

| Column | Declared type | Key / nullability |
|---|---|---|
| `record_id` | VARCHAR | PK 1 |
| `run_id` | VARCHAR | NOT NULL |
| `file_id` | VARCHAR | NOT NULL |
| `feature_id` | VARCHAR | NOT NULL |
| `geometry_type` | VARCHAR | Nullable |
| `length_m` | DOUBLE | Nullable |
| `start_coord` | VARCHAR | Nullable |
| `end_coord` | VARCHAR | Nullable |
| `properties_json` | VARCHAR | NOT NULL |
| `source_locator` | VARCHAR | NOT NULL |
| `raw_json` | VARCHAR | NOT NULL |
| `units_json` | VARCHAR | NOT NULL |
| `extraction_status` | VARCHAR | NOT NULL |

### `schedule_rows`

| Column | Declared type | Key / nullability |
|---|---|---|
| `record_id` | VARCHAR | PK 1 |
| `run_id` | VARCHAR | NOT NULL |
| `file_id` | VARCHAR | NOT NULL |
| `schedule_name` | VARCHAR | NOT NULL |
| `row_key` | VARCHAR | NOT NULL |
| `chainage_start` | DOUBLE | Nullable |
| `chainage_end` | DOUBLE | Nullable |
| `length_m` | DOUBLE | Nullable |
| `item_code` | VARCHAR | Nullable |
| `source_locator` | VARCHAR | NOT NULL |
| `raw_json` | VARCHAR | NOT NULL |
| `units_json` | VARCHAR | NOT NULL |
| `chainage_basis` | VARCHAR | NOT NULL |
| `alignment_id` | VARCHAR | Nullable |
| `revision` | VARCHAR | Nullable |
| `extraction_status` | VARCHAR | NOT NULL |

### `tcs_rows`

| Column | Declared type | Key / nullability |
|---|---|---|
| `record_id` | VARCHAR | PK 1 |
| `run_id` | VARCHAR | NOT NULL |
| `file_id` | VARCHAR | NOT NULL |
| `tcs_id` | VARCHAR | Nullable |
| `chainage` | DOUBLE | Nullable |
| `road_element` | VARCHAR | Nullable |
| `width_m` | DOUBLE | Nullable |
| `side` | VARCHAR | Nullable |
| `source_locator` | VARCHAR | NOT NULL |
| `raw_json` | VARCHAR | NOT NULL |
| `units_json` | VARCHAR | NOT NULL |
| `chainage_basis` | VARCHAR | NOT NULL |
| `alignment_id` | VARCHAR | Nullable |
| `revision` | VARCHAR | Nullable |
| `extraction_status` | VARCHAR | NOT NULL |

## Semantic, Chatbot & Standards storage

`chunks`: id, chunk_id, passage_id, run_id, file_id, source_sha256, source_path, page, locator, section, kind, edition, revision, start_char, end_char, text, model_id, vector. 384 float32 values (1536-byte BLOB). FTS5 indexes text/section/locator.

Chatbot & Standards tables in `schema.sql`:
- `chat_sessions`: `session_id`, `run_id` (`NULL` for Home scope), `scope_type` (`home` | `review`), `title`, `language` (`en` | `hi`), `created_at`, `updated_at`.
- `chat_messages`: `message_id`, `session_id`, `run_id`, `role` (`user` | `assistant`), `content`, `citations_json`, `mode`, `llm_status`, `created_at`.
- `standard_documents`: `doc_id`, `body` (`IRC` | `MoRTH` | `NHAI` | `Other`), `standard_title`, `edition`, `sha256` (UNIQUE), `page_count`, `created_at`.
- `standard_doc_chunks` & `standard_doc_chunks_fts`: chunked PDF text (`chunk_id`, `doc_id`, `page_number`, `locator`, `text`) kept synchronized via FTS5 insert/delete triggers.

## Integration rules

- Source IDs must belong to the same run.
- Unknown values remain null; engineering units, basis, alignment/revision and provenance must be verified.
- Comparison result status is match, difference or not_evaluated; none is approval.
- Findings remain pending human review.
- Use repository methods rather than direct writes across engines.
- Consult the SQL files for exact constraints and indexes.
