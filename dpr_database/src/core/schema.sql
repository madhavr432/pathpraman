CREATE TABLE IF NOT EXISTS documents (
 run_id VARCHAR NOT NULL, document_id VARCHAR NOT NULL, filename VARCHAR NOT NULL,
 relative_path VARCHAR NOT NULL, sha256 VARCHAR NOT NULL, format VARCHAR NOT NULL,
 category VARCHAR, revision VARCHAR, page_count INTEGER, size_bytes BIGINT NOT NULL,
 status VARCHAR NOT NULL, metadata_json VARCHAR NOT NULL,
 PRIMARY KEY(run_id,document_id), UNIQUE(run_id,relative_path)
);
CREATE TABLE IF NOT EXISTS evidence (
 run_id VARCHAR NOT NULL, evidence_id VARCHAR NOT NULL, document_id VARCHAR NOT NULL,
 page INTEGER, sheet VARCHAR, cell VARCHAR, slide INTEGER, ref VARCHAR,
 bbox_json VARCHAR, crop_path VARCHAR, excerpt VARCHAR, extraction_method VARCHAR NOT NULL,
 extraction_status VARCHAR NOT NULL, confidence DOUBLE,
 PRIMARY KEY(run_id,evidence_id), FOREIGN KEY(run_id,document_id) REFERENCES documents(run_id,document_id)
);
CREATE TABLE IF NOT EXISTS records (
 run_id VARCHAR NOT NULL, record_id VARCHAR NOT NULL, domain VARCHAR NOT NULL,
 asset_id VARCHAR, parameter VARCHAR NOT NULL, raw_value VARCHAR, normalized_value VARCHAR,
 unit VARCHAR, numeric_value DOUBLE, chainage_basis VARCHAR NOT NULL,
 alignment_id VARCHAR, start_m DOUBLE, end_m DOUBLE, revision VARCHAR,
 evidence_id VARCHAR NOT NULL, attributes_json VARCHAR NOT NULL,
 PRIMARY KEY(run_id,record_id), FOREIGN KEY(run_id,evidence_id) REFERENCES evidence(run_id,evidence_id),
 CHECK(chainage_basis IN ('Existing','Design','Reverse','Unknown','Not applicable')),
 CHECK(end_m IS NULL OR (start_m IS NOT NULL AND end_m >= start_m))
);
CREATE TABLE IF NOT EXISTS requirements (
 run_id VARCHAR NOT NULL, requirement_id VARCHAR NOT NULL, standard_title VARCHAR NOT NULL,
 edition_year INTEGER, clause_ref VARCHAR, rule_logic_json VARCHAR NOT NULL, units VARCHAR,
 applicability VARCHAR NOT NULL, verification_status VARCHAR NOT NULL,
 authoritative_source VARCHAR, exception_source VARCHAR,
 PRIMARY KEY(run_id,requirement_id)
);
CREATE TABLE IF NOT EXISTS findings (
 run_id VARCHAR NOT NULL, finding_id VARCHAR NOT NULL, domain VARCHAR NOT NULL,
 severity VARCHAR NOT NULL CHECK(severity IN ('Critical','Major','Minor','Advisory')),
 status VARCHAR NOT NULL, title VARCHAR NOT NULL, source_a_id VARCHAR, source_b_id VARCHAR,
 value_a VARCHAR, value_b VARCHAR, requirement_id VARCHAR, code_clause_ref VARCHAR,
 rule_or_method VARCHAR NOT NULL, applicability_assumptions VARCHAR,
 extraction_status VARCHAR NOT NULL, confidence DOUBLE, suggested_action VARCHAR NOT NULL,
 tier INTEGER NOT NULL CHECK(tier IN (1,2,3)), created_at VARCHAR NOT NULL,
 PRIMARY KEY(run_id,finding_id),
 FOREIGN KEY(run_id,source_a_id) REFERENCES evidence(run_id,evidence_id),
 FOREIGN KEY(run_id,source_b_id) REFERENCES evidence(run_id,evidence_id),
 FOREIGN KEY(run_id,requirement_id) REFERENCES requirements(run_id,requirement_id)
);
CREATE TABLE IF NOT EXISTS completeness (
 run_id VARCHAR NOT NULL, category VARCHAR NOT NULL, status VARCHAR NOT NULL,
 evidence_id VARCHAR, notes VARCHAR, PRIMARY KEY(run_id,category),
 FOREIGN KEY(run_id,evidence_id) REFERENCES evidence(run_id,evidence_id)
);
CREATE INDEX IF NOT EXISTS records_chainage ON records(run_id,chainage_basis,alignment_id,start_m,end_m);
CREATE INDEX IF NOT EXISTS finding_filter ON findings(run_id,severity,domain);
