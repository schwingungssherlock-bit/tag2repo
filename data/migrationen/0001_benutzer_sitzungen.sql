-- Migration 0001 (Tag 12): Benutzerkonten, Rollen (RBAC) und Sitzungen
CREATE TABLE IF NOT EXISTS benutzer (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    rolle TEXT NOT NULL CHECK (rolle IN ('kunde', 'service', 'teamleitung')),
    kunde_id TEXT REFERENCES kunden(id),
    passwort_hash TEXT NOT NULL,
    erstellt_am TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sitzungen (
    token_hash TEXT PRIMARY KEY,
    benutzer_id TEXT NOT NULL REFERENCES benutzer(id) ON DELETE CASCADE,
    erstellt_am TEXT NOT NULL,
    gueltig_bis TEXT NOT NULL
);
