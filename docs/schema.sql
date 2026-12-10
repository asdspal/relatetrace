-- RelateTrace reference data model, version 1 (stage 2).
--
-- Relational mirror of the Relate graph model in 1_blueprint/blueprint.md section 7.
-- The running store is a Relate directory store queried with Cypher. This file is not
-- opened by the application. It states the ingest contract as keys, foreign keys and
-- checks, and the spikes/contract_check.py script loads it into SQLite to test that the
-- fixture rows satisfy it (design-spec.md ADR D-022).
--
-- Mapping from graph to table:
--   Run node                      -> run
--   Span node, HAS_SPAN           -> span (run_id is the foreign key that replaces HAS_SPAN)
--   CHILD_OF edge                 -> child_of
--   FOLLOWED_BY edge              -> followed_by
--   ContentBlob node              -> content_blob
--   READ_BLOB / WROTE_BLOB edges  -> read_blob / wrote_blob
--   Claim node, EMITTED_BY and    -> claim (emitted_span_id and derived_from_span_id are
--   DERIVED_FROM edges               the EMITTED_BY and DERIVED_FROM endpoints)
--   Constraint node               -> constraint_node
--   CARRIES_CONSTRAINT edge       -> carries_constraint
--
-- Scope: every table except content_blob carries run_id. content_blob is the one deliberate
-- global table (OD-011, item 3): one row per distinct payload hash, shared by all runs, and
-- reached only through the run-scoped read_blob and wrote_blob rows. A span is identified by
-- (run_id, span_id), not by span_id alone (D-022). No table stores a vector, and no table is an
-- index (D-011).

PRAGMA foreign_keys = ON;

CREATE TABLE run (
  run_id TEXT PRIMARY KEY CHECK (length(run_id) BETWEEN 1 AND 200)
);

-- One row per distinct payload SHA-256 of the UTF-8 text (D-008, R-016).
-- Lowercase hexadecimal only. GLOB is case-sensitive, so uppercase letters fail the check (OD-010, item 5).
CREATE TABLE content_blob (
  hash  TEXT PRIMARY KEY NOT NULL CHECK (length(hash) = 64 AND hash NOT GLOB '*[^0-9a-f]*'),
  text  TEXT NOT NULL,
  bytes INTEGER NOT NULL CHECK (bytes = length(CAST(text AS BLOB)))
);

CREATE TABLE span (
  run_id      TEXT NOT NULL REFERENCES run(run_id),
  span_id     TEXT NOT NULL CHECK (length(span_id) > 0),
  agent       TEXT,
  kind        TEXT,
  op          TEXT,
  tool_name   TEXT,
  call_id     TEXT,
  status      TEXT NOT NULL CHECK (status IN ('OK', 'ERROR')),
  error_type  TEXT,
  started_ms  INTEGER NOT NULL CHECK (started_ms >= 0),
  ended_ms    INTEGER NOT NULL CHECK (ended_ms >= 0),
  outcome     TEXT,
  -- First 16 lowercase hex characters of SHA-256 over the canonical JSON of the arguments (D-025, OD-010 item 5).
  args_hash   TEXT CHECK (args_hash IS NULL OR (length(args_hash) = 16 AND args_hash NOT GLOB '*[^0-9a-f]*')),
  -- Contiguous from 0 within a run, by (started_ms, span_id) (D-019).
  seq         INTEGER NOT NULL CHECK (seq >= 0),
  target_agent TEXT,
  PRIMARY KEY (run_id, span_id),
  UNIQUE (run_id, seq)
);

-- CHILD_OF: at most one parent per child (the trace model has one parentSpanId per span).
CREATE TABLE child_of (
  run_id          TEXT NOT NULL,
  child_span_id   TEXT NOT NULL,
  parent_span_id  TEXT NOT NULL,
  PRIMARY KEY (run_id, child_span_id),
  FOREIGN KEY (run_id, child_span_id) REFERENCES span(run_id, span_id),
  FOREIGN KEY (run_id, parent_span_id) REFERENCES span(run_id, span_id),
  CHECK (child_span_id <> parent_span_id)
);

-- FOLLOWED_BY: from a span to the span with the next seq in the same run (D-019).
-- One successor and one predecessor per span. The seq relation itself is tested by
-- T-014 (exact endpoint pairs), because SQLite CHECK cannot compare two rows.
CREATE TABLE followed_by (
  run_id        TEXT NOT NULL,
  from_span_id  TEXT NOT NULL,
  to_span_id    TEXT NOT NULL,
  PRIMARY KEY (run_id, from_span_id),
  UNIQUE (run_id, to_span_id),
  FOREIGN KEY (run_id, from_span_id) REFERENCES span(run_id, span_id),
  FOREIGN KEY (run_id, to_span_id) REFERENCES span(run_id, span_id),
  CHECK (from_span_id <> to_span_id)
);

-- READ_BLOB: the arguments payload of a tool span. One per span.
CREATE TABLE read_blob (
  run_id     TEXT NOT NULL,
  span_id    TEXT NOT NULL,
  blob_hash  TEXT NOT NULL REFERENCES content_blob(hash),
  PRIMARY KEY (run_id, span_id),
  FOREIGN KEY (run_id, span_id) REFERENCES span(run_id, span_id)
);

-- WROTE_BLOB: the result payload of a tool span. One per span.
CREATE TABLE wrote_blob (
  run_id     TEXT NOT NULL,
  span_id    TEXT NOT NULL,
  blob_hash  TEXT NOT NULL REFERENCES content_blob(hash),
  PRIMARY KEY (run_id, span_id),
  FOREIGN KEY (run_id, span_id) REFERENCES span(run_id, span_id)
);

-- Claims come from relate.claim span events (D-005). verified is required: a missing
-- flag rejects the file at ingest, so it is never NULL here.
CREATE TABLE claim (
  run_id                TEXT NOT NULL,
  claim_id              TEXT NOT NULL,
  text                  TEXT NOT NULL,
  verified              INTEGER NOT NULL CHECK (verified IN (0, 1)),
  emitted_span_id       TEXT NOT NULL,
  derived_from_span_id  TEXT,
  PRIMARY KEY (run_id, claim_id),
  FOREIGN KEY (run_id, emitted_span_id) REFERENCES span(run_id, span_id),
  FOREIGN KEY (run_id, derived_from_span_id) REFERENCES span(run_id, span_id)
);

-- Constraints are keyed per run. The same constraint id may be carried by several spans.
CREATE TABLE constraint_node (
  run_id  TEXT NOT NULL REFERENCES run(run_id),
  id      TEXT NOT NULL CHECK (length(id) > 0),
  text    TEXT NOT NULL,
  PRIMARY KEY (run_id, id)
);

CREATE TABLE carries_constraint (
  run_id         TEXT NOT NULL,
  span_id        TEXT NOT NULL,
  constraint_id  TEXT NOT NULL,
  PRIMARY KEY (run_id, span_id, constraint_id),
  FOREIGN KEY (run_id, span_id) REFERENCES span(run_id, span_id),
  FOREIGN KEY (run_id, constraint_id) REFERENCES constraint_node(run_id, id)
);

-- Composite indexes for the two access paths named in srd.md section 4.2 (OD-009).
-- span_guardrail: the guardrail statement, MATCH on run_id, tool_name, args_hash and status = 'ERROR'.
-- span_m2: the M2 sliding window, ordered by started_ms within run_id, tool_name and args_hash.
-- These are SQLite reference-mirror indexes only. They are not Relate indexes: Relate's CREATE INDEX
-- names one (label, property) pair, and Relate's access path for these queries is untested (srd.md 4.2).
CREATE INDEX span_guardrail ON span (run_id, tool_name, args_hash, status);
CREATE INDEX span_m2 ON span (run_id, tool_name, args_hash, started_ms);
