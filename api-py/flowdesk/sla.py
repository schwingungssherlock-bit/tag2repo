# STARTER-HINWEIS: Nutze die Prüftests `pytest -m tag01` & `pytest -m tag02` als Leitplanke.
# Deine Aufgabe an Tag 01–02 ist es, die Funktionen mit deinem KI-Assistenten zu lesen, zu prüfen und bei Bedarf selbst zu erweitern.
"""Tag 01 (Übersicht & Status) & Tag 02 (Deterministisches SLA-Regelwerk) für FlowDesk."""
from __future__ import annotations

import sqlite3
import urllib.request
from datetime import date
from typing import Any

from . import llm

SLA_REAKTIONSZEIT_H = {"Basis": 24, "Komfort": 8, "Kritisch": 2}
FREIGABE_GRENZE_EUR = {"Basis": 250.0, "Komfort": 500.0, "Kritisch": 500.0}
SICHERHEITS_WOERTER = ("wp-e04", "übertemperatur", "uebertemperatur", "sicherheitsabschaltung", "rauch", "wasser", "400 v", "stromausfall")


def uebersicht_berechnen(conn: sqlite3.Connection) -> dict[str, Any]:
    anfragen_gesamt = conn.execute("SELECT COUNT(*) FROM anfragen").fetchone()[0]
    offen = conn.execute("SELECT COUNT(*) FROM anfragen WHERE status != 'abgeschlossen'").fetchone()[0]
    vertraege_aktiv = conn.execute("SELECT COUNT(*) FROM vertraege WHERE status = 'aktiv'").fetchone()[0]
    sla_rows = conn.execute("SELECT sla_klasse, COUNT(*) AS anzahl FROM vertraege GROUP BY sla_klasse").fetchall()
    sla_verteilung = {r["sla_klasse"]: r["anzahl"] for r in sla_rows}
    return {
        "anfragen_gesamt": anfragen_gesamt,
        "anfragen_offen": offen,
        "vertraege_aktiv": vertraege_aktiv,
        "sla_verteilung": sla_verteilung,
    }


def system_status_pruefen(conn: sqlite3.Connection) -> dict[str, Any]:
    db_ok = conn.execute("SELECT 1").fetchone()[0] == 1
    cfg = llm.einstellungen()
    llm_ok = False
    try:
        if cfg.provider == "azure":
            health_url = f"{cfg.base_url}/models"
            req = urllib.request.Request(
                health_url,
                headers={"Authorization": f"Bearer {cfg.api_key}", "User-Agent": "FlowDesk/1.0"},
            )
        else:
            health_url = cfg.base_url.replace("/v1", "") + "/health"
            req = urllib.request.Request(health_url, headers={"User-Agent": "FlowDesk/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            llm_ok = resp.status == 200
    except Exception:
        llm_ok = False
    return {
        "status": "ok" if db_ok else "fehler",
        "datenbank_ok": db_ok,
        "llm_erreichbar": llm_ok,
        "modell": cfg.model,
    }


def sla_bewerten(
    conn: sqlite3.Connection,
    anfrage_id: str,
    *,
    geschaetzte_kosten_eur: float = 0.0,
    heute: date | None = None,
    ausserhalb_geschaeftszeit: bool = False,
) -> dict[str, Any]:
    anfrage = conn.execute("SELECT * FROM anfragen WHERE id = ?", (anfrage_id,)).fetchone()
    if not anfrage:
        raise KeyError(f"Anfrage {anfrage_id} nicht gefunden")

    vertrag = None
    if anfrage["vertrag_id"]:
        vertrag = conn.execute("SELECT * FROM vertraege WHERE id = ?", (anfrage["vertrag_id"],)).fetchone()

    volltext = f"{anfrage['betreff']} {anfrage['text']}".lower()
    ist_sicherheit = any(w in volltext for w in SICHERHEITS_WOERTER)
    stichtag = heute or date(2026, 12, 8)

    if not vertrag:
        return {
            "anfrage_id": anfrage_id,
            "sla_klasse": "Unbekannt",
            "reaktionszeit_stunden": 24,
            "vertrag_gueltig": False,
            "eskalation_erforderlich": True,
            "freigabe_erforderlich": True,
            "sicherheitshinweis_pflicht": ist_sicherheit,
            "begruendung": "Kein zugeordneter Vertrag – manuelle Prüfung durch Service-Team nötig.",
        }

    sla_klasse = vertrag["sla_klasse"]
    gueltig_bis = date.fromisoformat(vertrag["gueltig_bis"])
    vertrag_gueltig = vertrag["status"] == "aktiv" and gueltig_bis >= stichtag
    reaktionszeit = SLA_REAKTIONSZEIT_H.get(sla_klasse, 24)
    grenze = FREIGABE_GRENZE_EUR.get(sla_klasse, 250.0)

    freigabe = (not vertrag_gueltig) or (geschaetzte_kosten_eur > grenze) or ist_sicherheit
    eskalation = ist_sicherheit or (not vertrag_gueltig) or (sla_klasse == "Kritisch" and ausserhalb_geschaeftszeit)

    gruende = []
    if not vertrag_gueltig:
        gruende.append(f"Vertrag {vertrag['nummer']} ist abgelaufen ({vertrag['gueltig_bis']}).")
    if ist_sicherheit:
        gruende.append("Sicherheitsrelevante Störung erkannt – Sofort-Eskalation & Sicherheitshinweis Pflicht.")
    if geschaetzte_kosten_eur > grenze:
        gruende.append(f"Geschätzte Kosten ({geschaetzte_kosten_eur:.2f} EUR) überschreiten SLA-Grenze ({grenze:.2f} EUR).")
    if sla_klasse == "Kritisch" and ausserhalb_geschaeftszeit:
        gruende.append("24/7-Bereitschaft außerhalb regulärer Geschäftszeit alarmieren.")
    if not gruende:
        gruende.append(f"Reguläre Bearbeitung im SLA {sla_klasse} innerhalb von {reaktionszeit} Stunden.")

    return {
        "anfrage_id": anfrage_id,
        "vertrag_nummer": vertrag["nummer"],
        "sla_klasse": sla_klasse,
        "reaktionszeit_stunden": reaktionszeit,
        "vertrag_gueltig": vertrag_gueltig,
        "eskalation_erforderlich": eskalation,
        "freigabe_erforderlich": freigabe,
        "sicherheitshinweis_pflicht": ist_sicherheit,
        "begruendung": " ".join(gruende),
    }
