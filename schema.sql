BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS lessons (
    lesson_id TEXT PRIMARY KEY,
    title TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cues (
    card_id INTEGER PRIMARY KEY,
    lesson_id TEXT NOT NULL REFERENCES lessons(lesson_id),
    source_key TEXT NOT NULL,
    name TEXT NOT NULL,
    original TEXT NOT NULL,
    UNIQUE (lesson_id, source_key)
);
CREATE TABLE IF NOT EXISTS cue_order (
    lesson_id TEXT NOT NULL REFERENCES lessons(lesson_id),
    position INTEGER NOT NULL CHECK (position >= 1),
    card_id INTEGER NOT NULL REFERENCES cues(card_id),
    PRIMARY KEY (lesson_id, position),
    UNIQUE (lesson_id, card_id)
);
CREATE TABLE IF NOT EXISTS draft_cards (
    card_id INTEGER PRIMARY KEY REFERENCES cues(card_id),
    body TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision >= 0)
);
CREATE TABLE IF NOT EXISTS draft_revisions (
    card_id INTEGER NOT NULL REFERENCES draft_cards(card_id),
    version INTEGER NOT NULL CHECK (version >= 1),
    start_offset INTEGER NOT NULL CHECK (start_offset >= 0),
    end_offset INTEGER NOT NULL CHECK (end_offset >= start_offset),
    replacement TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (card_id, version)
);
CREATE TABLE IF NOT EXISTS proofs (
    proof_id INTEGER PRIMARY KEY,
    lesson_id TEXT NOT NULL REFERENCES lessons(lesson_id),
    left_id INTEGER NOT NULL REFERENCES draft_cards(card_id),
    right_id INTEGER NOT NULL REFERENCES draft_cards(card_id),
    left_revision INTEGER NOT NULL,
    right_revision INTEGER NOT NULL,
    left_text TEXT NOT NULL,
    right_text TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 0,
    separated INTEGER NOT NULL DEFAULT 0 CHECK (separated IN (0, 1)),
    CHECK (left_id <> right_id)
);
CREATE INDEX IF NOT EXISTS proof_left_active ON proofs(left_id) WHERE separated = 0;
CREATE INDEX IF NOT EXISTS proof_right_active ON proofs(right_id) WHERE separated = 0;
CREATE TABLE IF NOT EXISTS proof_edits (
    proof_id INTEGER NOT NULL REFERENCES proofs(proof_id),
    version INTEGER NOT NULL,
    start_offset INTEGER NOT NULL,
    end_offset INTEGER NOT NULL,
    replacement TEXT NOT NULL,
    left_start INTEGER,
    left_end INTEGER,
    right_start INTEGER,
    right_end INTEGER,
    CHECK ((left_start IS NULL) = (left_end IS NULL)),
    CHECK ((right_start IS NULL) = (right_end IS NULL)),
    CHECK (left_start IS NOT NULL OR right_start IS NOT NULL),
    PRIMARY KEY (proof_id, version)
);
CREATE TABLE IF NOT EXISTS pending_replacements (
    pending_id INTEGER PRIMARY KEY,
    proof_id INTEGER NOT NULL UNIQUE REFERENCES proofs(proof_id),
    left_id INTEGER NOT NULL REFERENCES draft_cards(card_id),
    right_id INTEGER NOT NULL REFERENCES draft_cards(card_id),
    left_revision INTEGER NOT NULL,
    right_revision INTEGER NOT NULL,
    left_start INTEGER NOT NULL,
    left_end INTEGER NOT NULL CHECK (left_end > left_start),
    right_start INTEGER NOT NULL,
    right_end INTEGER NOT NULL CHECK (right_end > right_start),
    replacement TEXT NOT NULL,
    target_id INTEGER REFERENCES draft_cards(card_id),
    CHECK (left_id <> right_id),
    CHECK (target_id IS NULL OR target_id IN (left_id, right_id))
);
CREATE INDEX IF NOT EXISTS pending_left_open ON pending_replacements(left_id) WHERE target_id IS NULL;
CREATE INDEX IF NOT EXISTS pending_right_open ON pending_replacements(right_id) WHERE target_id IS NULL;
CREATE TABLE IF NOT EXISTS issued_sets (
    number INTEGER PRIMARY KEY,
    lesson_id TEXT NOT NULL REFERENCES lessons(lesson_id)
);
CREATE TABLE IF NOT EXISTS issued_cards (
    number INTEGER NOT NULL REFERENCES issued_sets(number),
    position INTEGER NOT NULL CHECK (position >= 1),
    card_id INTEGER NOT NULL REFERENCES cues(card_id),
    name TEXT NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (number, position),
    UNIQUE (number, card_id)
);
CREATE TABLE IF NOT EXISTS practice_sets (
    practice_number INTEGER PRIMARY KEY,
    lesson_id TEXT NOT NULL REFERENCES lessons(lesson_id),
    locked INTEGER NOT NULL DEFAULT 0 CHECK (locked IN (0, 1)),
    transcript TEXT,
    finished INTEGER NOT NULL DEFAULT 0 CHECK (finished IN (0, 1)),
    result_number INTEGER
);
CREATE TABLE IF NOT EXISTS practice_cards (
    practice_number INTEGER NOT NULL REFERENCES practice_sets(practice_number),
    position INTEGER NOT NULL CHECK (position >= 1),
    card_id INTEGER NOT NULL REFERENCES cues(card_id),
    name TEXT NOT NULL,
    body TEXT NOT NULL,
    omit_first INTEGER NOT NULL DEFAULT 0 CHECK (omit_first IN (0, 1)),
    PRIMARY KEY (practice_number, position),
    UNIQUE (practice_number, card_id)
);
CREATE TABLE IF NOT EXISTS practice_cuts (
    practice_number INTEGER NOT NULL REFERENCES practice_sets(practice_number),
    boundary INTEGER NOT NULL CHECK (boundary >= 1),
    offset INTEGER NOT NULL CHECK (offset >= 1),
    PRIMARY KEY (practice_number, boundary)
);
CREATE TABLE IF NOT EXISTS practice_credits (
    practice_number INTEGER NOT NULL REFERENCES practice_sets(practice_number),
    card_id INTEGER NOT NULL,
    start_offset INTEGER NOT NULL CHECK (start_offset >= 0),
    end_offset INTEGER NOT NULL CHECK (end_offset > start_offset),
    PRIMARY KEY (practice_number, card_id),
    FOREIGN KEY (practice_number, card_id)
        REFERENCES practice_cards(practice_number, card_id)
);
CREATE TABLE IF NOT EXISTS practice_results (
    result_number INTEGER PRIMARY KEY,
    practice_number INTEGER NOT NULL UNIQUE REFERENCES practice_sets(practice_number)
);

COMMIT;
