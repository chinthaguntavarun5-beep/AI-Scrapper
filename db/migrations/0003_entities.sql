-- 0003_entities.sql
-- Canonical entity table + aliases: the reference data entity resolution
-- resolves against (D-13).  Requirements: FR-6, FR-50, FR-51, FR-52, FR-55.
--
-- Defined BEFORE the record tables so those tables can carry a real foreign key
-- to the resolved entity (SQLite cannot add a foreign key by ALTER TABLE).
--
-- NORMALIZATION CONTRACT (the backend resolver MUST use exactly this, or the
-- FR-51 exact-match layer will silently miss):
--     1. NFKC unicode normalization
--     2. casefold to lower case
--     3. trim, then collapse every run of whitespace to a single space
--     4. strip a single leading/trailing run of  . , ' " ( ) [ ]
--   Nothing else. Legal suffixes ("Inc.", "Ltd"), punctuation inside the string,
--   and domains are NOT stripped -- those variants are carried as explicit
--   aliases instead, so the mapping stays reviewable data rather than hidden
--   logic. The seed file stores pre-normalized values literally.

CREATE TABLE canonical_entity (
    id              INTEGER NOT NULL PRIMARY KEY,
    canonical_name  TEXT NOT NULL,        -- the name written to records (FR-55)
    normalized_name TEXT NOT NULL,        -- per the contract above
    homepage        TEXT
                        CHECK (homepage IS NULL
                               OR homepage LIKE 'http://%' OR homepage LIKE 'https://%'),
    category        TEXT,                 -- free label: 'foundation-model', 'infra', ...
    notes           TEXT,
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    updated_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (canonical_name),
    UNIQUE (normalized_name),             -- the FR-51 exact-match index
    CHECK (length(trim(canonical_name)) > 0),
    CHECK (normalized_name = trim(lower(normalized_name)))
) STRICT;

CREATE TABLE entity_alias (
    id               INTEGER NOT NULL PRIMARY KEY,
    entity_id        INTEGER NOT NULL
                         REFERENCES canonical_entity (id) ON DELETE CASCADE,
    alias            TEXT NOT NULL,
    normalized_alias TEXT NOT NULL,
    alias_kind       TEXT NOT NULL DEFAULT 'name'
                         CHECK (alias_kind IN ('name','legal','domain','abbrev','misspelling')),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    -- GLOBALLY unique, not unique-per-entity: two canonical entities may never
    -- claim the same alias. This is the storage-layer half of FR-6 "entity
    -- resolution never wrongly merges" -- an ambiguous alias cannot be seeded.
    UNIQUE (normalized_alias),
    CHECK (length(trim(alias)) > 0),
    CHECK (normalized_alias = trim(lower(normalized_alias)))
) STRICT;

CREATE INDEX idx_entity_alias_entity ON entity_alias (entity_id);

-- FR-6 (storage-layer half, part 2): an alias may not collide with a canonical
-- name, and a canonical name may not collide with an alias. Without these two
-- triggers the entity_lookup view below could return two different entities for
-- one normalized key, and the FR-51 exact-match layer would resolve it by
-- accident of row order -- i.e. it could wrongly merge.
-- Postgres equivalent: the same checks as BEFORE INSERT/UPDATE trigger
-- functions, or an exclusion constraint over a materialized lookup table.
CREATE TRIGGER entity_alias_not_canonical
BEFORE INSERT ON entity_alias
FOR EACH ROW
WHEN EXISTS (SELECT 1 FROM canonical_entity
              WHERE normalized_name = NEW.normalized_alias)
BEGIN
    SELECT RAISE(ABORT,
        'entity_alias: alias collides with an existing canonical name (FR-6)');
END;

CREATE TRIGGER canonical_entity_not_alias
BEFORE INSERT ON canonical_entity
FOR EACH ROW
WHEN EXISTS (SELECT 1 FROM entity_alias
              WHERE normalized_alias = NEW.normalized_name)
BEGIN
    SELECT RAISE(ABORT,
        'canonical_entity: canonical name collides with an existing alias (FR-6)');
END;

-- FR-51/FR-52: one lookup surface over canonical names AND aliases. Each arm of
-- the UNION is a unique-index equality probe, so an exact lookup is a single
-- indexed query with no scan:
--     SELECT canonical_name, entity_id, key_kind
--       FROM entity_lookup WHERE normalized_key = ?;
-- The fuzzy layer (FR-52) scans this same view, so exact and fuzzy match against
-- an identical candidate set -- they can never disagree about what exists.
CREATE VIEW entity_lookup AS
    SELECT e.normalized_name AS normalized_key,
           e.canonical_name  AS canonical_name,
           e.id              AS entity_id,
           'canonical'       AS key_kind
      FROM canonical_entity e
     WHERE e.is_active = 1
    UNION ALL
    SELECT a.normalized_alias,
           e.canonical_name,
           e.id,
           'alias'
      FROM entity_alias a
      JOIN canonical_entity e ON e.id = a.entity_id
     WHERE e.is_active = 1;
