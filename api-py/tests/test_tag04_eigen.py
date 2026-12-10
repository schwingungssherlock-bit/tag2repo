"""Eigentests Tag 04 (Pro): Limit, Sonderzeichen-Suche und Mandanten-Schutz der MCP-Tool-Funktionen."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

API_PY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_PY))

try:
    import pytest  # type: ignore

    mark = pytest.mark.tag04_pro
except Exception:
    def mark(fn):
        return fn

from flowdesk import db, triage


@mark
class Tag04EigenTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = db.reset_datenbank(Path(self._tmp.name) / "tag04.db")

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def _gesamt(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM ersatzgeraete").fetchone()[0]

    def test_limit_hoechstens_5(self) -> None:
        # Seed hat nur 5 Geraete -> in der Temp-DB zusaetzliche Zeilen, damit das Limit greift.
        for i in range(8):
            self.conn.execute(
                "INSERT INTO ersatzgeraete (id, artikel_nr, bezeichnung, kategorie, preis_eur, bestand, kompatibel_mit) "
                "VALUES (?, ?, ?, 'test', 10.0, 1, 'alle')",
                (f"E-T{i}", f"NW-TEST-{i}", f"Testgeraet {i}"),
            )
        self.conn.commit()
        res = triage.ersatzgeraete_suchen(self.conn, "NW", limit=5)
        self.assertLessEqual(len(res["treffer"]), 5)
        self.assertEqual(res["anzahl"], len(res["treffer"]))
        res2 = triage.ersatzgeraete_suchen(self.conn, "NW", limit=2)
        self.assertLessEqual(len(res2["treffer"]), 2)

    def test_sonderzeichen_keine_massentreffer(self) -> None:
        gesamt = self._gesamt()
        for begriff in ("' OR 1=1 --", "%", "_"):
            with self.subTest(begriff=begriff):
                res = triage.ersatzgeraete_suchen(self.conn, begriff)
                self.assertLess(len(res["treffer"]), gesamt)
        self.assertEqual(self._gesamt(), gesamt)

    def test_mandanten_schutz(self) -> None:
        nummer = "VTR-2026-041"  # gehoert K-101
        fremd = triage.vertrag_abfragen(self.conn, nummer, erlaubte_kunde_id="K-102")
        self.assertFalse(fremd["gefunden"])
        self.assertNotIn("firma", fremd)
        self.assertNotIn("sla_klasse", fremd)
        eigen = triage.vertrag_abfragen(self.conn, nummer, erlaubte_kunde_id="K-101")
        self.assertTrue(eigen["gefunden"])


if __name__ == "__main__":
    unittest.main()
