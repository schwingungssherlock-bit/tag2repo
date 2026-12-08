"""Mini-Test Tag 02: "Stromausfall" ist ein Sicherheitswort im SLA-Regelwerk."""
from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

API_PY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_PY))

try:
    import pytest  # type: ignore

    mark = pytest.mark.tag02
except Exception:
    def mark(fn):
        return fn

from flowdesk import db, sla

# Aktiver Basis-Vertrag (V-204): Eskalation darf hier nur vom Schlüsselwort kommen.
VERTRAG_ID = "V-204"


@mark
class StromausfallSicherheitswortTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = db.reset_datenbank(Path(self._tmp.name) / "stromausfall.db")
        self.kunde_id = self.conn.execute(
            "SELECT kunde_id FROM vertraege WHERE id = ?", (VERTRAG_ID,)
        ).fetchone()[0]

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _anfrage_anlegen(self, anf_id: str, betreff: str, text: str) -> None:
        self.conn.execute(
            "INSERT INTO anfragen (id, kunde_id, vertrag_id, quelle, betreff, text, kategorie, prioritaet, status, erstellt_am) "
            "VALUES (?, ?, ?, 'test', ?, ?, 'stoerung', 'normal', 'neu', '2026-12-08T08:00:00')",
            (anf_id, self.kunde_id, VERTRAG_ID, betreff, text),
        )
        self.conn.commit()

    def test_stromausfall_loest_sicherheit_und_eskalation_aus(self) -> None:
        self._anfrage_anlegen("ANF-9001", "Stromausfall im Technikraum", "Im Technikraum ist der Strom ausgefallen.")
        res = sla.sla_bewerten(self.conn, "ANF-9001", heute=date(2026, 12, 8))
        self.assertTrue(res["vertrag_gueltig"])
        self.assertTrue(res["sicherheitshinweis_pflicht"])
        self.assertTrue(res["eskalation_erforderlich"])

    def test_harmlose_anfrage_bleibt_unkritisch(self) -> None:
        self._anfrage_anlegen("ANF-9002", "Frage zur Rechnung", "Bitte um Kopie der letzten Rechnung.")
        res = sla.sla_bewerten(self.conn, "ANF-9002", heute=date(2026, 12, 8))
        self.assertFalse(res["sicherheitshinweis_pflicht"])
        self.assertFalse(res["eskalation_erforderlich"])


if __name__ == "__main__":
    unittest.main()
