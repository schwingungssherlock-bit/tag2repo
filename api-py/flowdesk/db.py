"""SQLite-Datenbankzugriff, Seed-Daten und nummerierte Migrationen für FlowDesk."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .llm import dotenv_laden

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"

dotenv_laden(override=False)


def db_pfad() -> Path:
    raw = os.environ.get("FLOWDESK_DB_PFAD", "data/flowdesk.db")
    p = Path(raw)
    return p if p.is_absolute() else REPO_ROOT / p


def verbinden(pfad: Path | str | None = None) -> sqlite3.Connection:
    target = Path(pfad) if pfad else db_pfad()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def passwort_hashen(passwort: str, salt: str | None = None) -> str:
    s = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", passwort.encode("utf-8"), s.encode("utf-8"), 60_000)
    return f"pbkdf2_sha256${s}${dk.hex()}"


def passwort_pruefen(passwort: str, gespeichert: str) -> bool:
    try:
        _, salt, expected = gespeichert.split("$", 2)
    except ValueError:
        return False
    actual = passwort_hashen(passwort, salt).split("$", 2)[2]
    return secrets.compare_digest(actual, expected)


def migrationen_anwenden(conn: sqlite3.Connection) -> list[str]:
    mig_dir = DATA_DIR / "migrationen"
    angewendet: list[str] = []
    if not mig_dir.exists():
        return angewendet
    vorhanden = {row["version"] for row in conn.execute("SELECT version FROM schema_version").fetchall()}
    for sql_file in sorted(mig_dir.glob("*.sql")):
        ver = sql_file.stem
        if ver in vorhanden:
            continue
        conn.executescript(sql_file.read_text(encoding="utf-8"))
        conn.execute(
            "INSERT INTO schema_version (version, angewendet_am) VALUES (?, ?)",
            (ver, datetime.now(timezone.utc).isoformat()),
        )
        conn.commit()
        angewendet.append(ver)
    return angewendet


def demo_benutzer_anlegen(conn: sqlite3.Connection) -> None:
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "benutzer" not in tables:
        return
    now = datetime.now(timezone.utc).isoformat()
    demo_pw = passwort_hashen("flowdesk-demo")
    konten = [
        ("U-1", "clara.wendt@beispielkunde.example", "Clara Wendt", "kunde", "K-101"),
        ("U-2", "markus.krause@beispielkunde.example", "Markus Krause", "kunde", "K-102"),
        ("U-3", "jana.richter@nordwerk-service.example", "Jana Richter", "service", None),
        ("U-4", "tobias.brandt@nordwerk-service.example", "Tobias Brandt", "teamleitung", None),
    ]
    for uid, email, name, rolle, kid in konten:
        conn.execute(
            "INSERT OR IGNORE INTO benutzer (id, email, name, rolle, kunde_id, passwort_hash, erstellt_am) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (uid, email, name, rolle, kid, demo_pw, now),
        )
    conn.commit()


def reset_datenbank(pfad: Path | str | None = None, mit_migrationen: bool = True) -> sqlite3.Connection:
    target = Path(pfad) if pfad else db_pfad()
    if target.exists():
        target.unlink()
    conn = verbinden(target)
    conn.executescript((DATA_DIR / "schema.sql").read_text(encoding="utf-8"))
    seed = json.loads((DATA_DIR / "seed" / "seed_data.json").read_text(encoding="utf-8"))

    for k in seed["kunden"]:
        conn.execute(
            "INSERT INTO kunden (id, firma, ansprechperson, email, standort) VALUES (?, ?, ?, ?, ?)",
            (k["id"], k["firma"], k["ansprechperson"], k["email"], k["standort"]),
        )
    for v in seed["vertraege"]:
        conn.execute(
            "INSERT INTO vertraege (id, kunde_id, nummer, sla_klasse, anlage_typ, gueltig_bis, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (v["id"], v["kunde_id"], v["nummer"], v["sla_klasse"], v["anlage_typ"], v["gueltig_bis"], v["status"]),
        )
    for a in seed["anfragen"]:
        conn.execute(
            "INSERT INTO anfragen (id, kunde_id, vertrag_id, quelle, betreff, text, kategorie, prioritaet, status, erstellt_am) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (a["id"], a["kunde_id"], a["vertrag_id"], a["quelle"], a["betreff"], a["text"], a["kategorie"], a["prioritaet"], a["status"], a["erstellt_am"]),
        )
    for e in seed["ersatzgeraete"]:
        conn.execute(
            "INSERT INTO ersatzgeraete (id, artikel_nr, bezeichnung, kategorie, preis_eur, bestand, kompatibel_mit) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (e["id"], e["artikel_nr"], e["bezeichnung"], e["kategorie"], e["preis_eur"], e["bestand"], e["kompatibel_mit"]),
        )
    conn.commit()
    if mit_migrationen:
        migrationen_anwenden(conn)
        demo_benutzer_anlegen(conn)
    return conn


def audit_schreiben(conn: sqlite3.Connection, akteur: str, aktion: str, ressource: str, ergebnis: str, details: dict[str, Any] | None = None) -> None:
    conn.execute(
        "INSERT INTO audit_log (zeitpunkt, akteur, aktion, ressource, ergebnis, details_json) VALUES (?, ?, ?, ?, ?, ?)",
        (datetime.now(timezone.utc).isoformat(), akteur, aktion, ressource, ergebnis, json.dumps(details or {}, ensure_ascii=False)),
    )
    conn.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true")
    args = parser.parse_args()
    if args.reset:
        c = reset_datenbank()
        c.close()
        print(f"FlowDesk Datenbank neu initialisiert: {db_pfad()}")
