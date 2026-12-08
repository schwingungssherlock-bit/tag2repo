-- Migration 0002 (Tag 12): Persistente Kundengespräche und Nachrichten
CREATE TABLE IF NOT EXISTS gespraeche (
    id TEXT PRIMARY KEY,
    benutzer_id TEXT NOT NULL REFERENCES benutzer(id) ON DELETE CASCADE,
    titel TEXT NOT NULL,
    erstellt_am TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nachrichten (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gespraech_id TEXT NOT NULL REFERENCES gespraeche(id) ON DELETE CASCADE,
    rolle TEXT NOT NULL CHECK (rolle IN ('kunde', 'assistent', 'system')),
    text TEXT NOT NULL,
    quellen_json TEXT NOT NULL DEFAULT '[]',
    erstellt_am TEXT NOT NULL
);
