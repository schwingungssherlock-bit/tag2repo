-- FlowDesk Basis-Datenbankschema (Nordwerk Service GmbH · SQLite)
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS kunden (
    id TEXT PRIMARY KEY,
    firma TEXT NOT NULL,
    ansprechperson TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    standort TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vertraege (
    id TEXT PRIMARY KEY,
    kunde_id TEXT NOT NULL REFERENCES kunden(id),
    nummer TEXT NOT NULL UNIQUE,
    sla_klasse TEXT NOT NULL CHECK (sla_klasse IN ('Basis', 'Komfort', 'Kritisch')),
    anlage_typ TEXT NOT NULL,
    gueltig_bis TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'aktiv'
);

CREATE TABLE IF NOT EXISTS anfragen (
    id TEXT PRIMARY KEY,
    kunde_id TEXT NOT NULL REFERENCES kunden(id),
    vertrag_id TEXT REFERENCES vertraege(id),
    quelle TEXT NOT NULL DEFAULT 'portal',
    betreff TEXT NOT NULL,
    text TEXT NOT NULL,
    kategorie TEXT NOT NULL DEFAULT 'offen',
    prioritaet TEXT NOT NULL DEFAULT 'normal',
    status TEXT NOT NULL DEFAULT 'neu',
    idempotency_key TEXT UNIQUE,
    erstellt_am TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ersatzgeraete (
    id TEXT PRIMARY KEY,
    artikel_nr TEXT NOT NULL UNIQUE,
    bezeichnung TEXT NOT NULL,
    kategorie TEXT NOT NULL,
    preis_eur REAL NOT NULL,
    bestand INTEGER NOT NULL DEFAULT 0,
    kompatibel_mit TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS freigaben (
    id TEXT PRIMARY KEY,
    anfrage_id TEXT NOT NULL REFERENCES anfragen(id),
    aktion TEXT NOT NULL,
    entwurf TEXT NOT NULL,
    begruendung TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'offen' CHECK (status IN ('offen', 'freigegeben', 'abgelehnt')),
    entschieden_von TEXT,
    erstellt_am TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    zeitpunkt TEXT NOT NULL,
    akteur TEXT NOT NULL,
    aktion TEXT NOT NULL,
    ressource TEXT NOT NULL,
    ergebnis TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS wissen_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    quelle TEXT NOT NULL,
    titel TEXT NOT NULL,
    abschnitt INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS schema_version (
    version TEXT PRIMARY KEY,
    angewendet_am TEXT NOT NULL
);
