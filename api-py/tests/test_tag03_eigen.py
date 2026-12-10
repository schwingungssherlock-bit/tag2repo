"""Eigene Tests Tag 03 (Pro): HMAC-Signatur über rohe Bytes und Replay-Fenster (300 s) im Störungs-Webhook."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

API_PY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(API_PY))

try:
    import pytest  # type: ignore

    mark = pytest.mark.tag03_pro
except Exception:
    def mark(fn):
        return fn

from flowdesk import db, webhooks

TEST_SECRET = "eigen-test-secret-tag03"
REPLAY_FENSTER = 300


@mark
class WebhookSignaturUndReplayTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = db.reset_datenbank(Path(self._tmp.name) / "tag03_eigen.db")
        self._secret_alt = os.environ.get("WEBHOOK_SECRET")
        os.environ["WEBHOOK_SECRET"] = TEST_SECRET

    def tearDown(self) -> None:
        if self._secret_alt is None:
            os.environ.pop("WEBHOOK_SECRET", None)
        else:
            os.environ["WEBHOOK_SECRET"] = self._secret_alt
        self.conn.close()
        self._tmp.cleanup()

    def _payload(self, alter_sekunden: float = 0, zeitstempel: str | None = None) -> dict:
        ts = zeitstempel or (datetime.now(timezone.utc) - timedelta(seconds=alter_sekunden)).isoformat()
        return {
            "kunde_id": "K-101",
            "anlage_id": "NW-800-HH1",
            "stoerungscode": "WP-E04",
            "meldung": "Übertemperatur am Vorlauf erkannt.",
            "zeitstempel": ts,
        }

    def _signiert_senden(self, payload: dict, **kwargs):
        # Bewusst ohne secret_header: Es zählt ausschließlich die Signatur über die rohen Bytes.
        raw = json.dumps(payload).encode("utf-8")
        sig = webhooks.hmac_signatur_berechnen(raw, TEST_SECRET)
        return webhooks.stoerung_webhook_verarbeiten(self.conn, payload, signature_header=sig, raw_body=raw, **kwargs)

    def test_gueltige_signatur_wird_akzeptiert(self) -> None:
        code, body = self._signiert_senden(self._payload())
        self.assertEqual(code, 201)
        self.assertFalse(body["duplikat"])

    def test_manipulierter_body_wird_abgelehnt(self) -> None:
        payload = self._payload()
        raw = json.dumps(payload).encode("utf-8")
        sig = webhooks.hmac_signatur_berechnen(raw, TEST_SECRET)
        manipuliert = json.dumps({**payload, "anlage_id": "FREMD-ANLAGE"}).encode("utf-8")
        with self.assertRaises(webhooks.WebhookAuthFehler):
            webhooks.stoerung_webhook_verarbeiten(
                self.conn, json.loads(manipuliert), signature_header=sig, raw_body=manipuliert
            )
        with self.assertRaises(webhooks.WebhookAuthFehler):
            webhooks.stoerung_webhook_verarbeiten(
                self.conn, payload, signature_header="sha256=" + "0" * 64, raw_body=raw
            )

    def test_replay_fenster_290s_ok_310s_abgelehnt(self) -> None:
        code, _ = self._signiert_senden(self._payload(alter_sekunden=290), max_alter_sekunden=REPLAY_FENSTER)
        self.assertEqual(code, 201)
        with self.assertRaises(webhooks.WebhookValidierungsFehler):
            self._signiert_senden(self._payload(alter_sekunden=310), max_alter_sekunden=REPLAY_FENSTER)

    def test_widerspruch_code_meldung_bleibt_kritisch_mit_pruefhinweis(self) -> None:
        payload = {**self._payload(), "meldung": "Filterwartung"}
        code, body = self._signiert_senden(payload)
        self.assertEqual(code, 201)
        self.assertEqual(body["prioritaet"], "kritisch")
        self.assertIn("pruefhinweis", body)
        text = self.conn.execute("SELECT text FROM anfragen WHERE id = ?", (body["anfrage_id"],)).fetchone()["text"]
        self.assertTrue(text.startswith("[PRÜFEN"))

    def test_widerspruch_wird_auch_in_anlage_id_erkannt(self) -> None:
        payload = {**self._payload(), "anlage_id": "Filterwartung", "meldung": "ist fällig"}
        code, body = self._signiert_senden(payload)
        self.assertEqual(code, 201)
        self.assertEqual(body["prioritaet"], "kritisch")
        self.assertIn("pruefhinweis", body)

    def test_echte_uebertemperatur_hat_keinen_pruefhinweis(self) -> None:
        code, body = self._signiert_senden(self._payload())
        self.assertEqual(code, 201)
        self.assertEqual(body["prioritaet"], "kritisch")
        self.assertNotIn("pruefhinweis", body)

    def test_ungueltiges_zeitstempelformat_wird_abgelehnt(self) -> None:
        with self.assertRaises(webhooks.WebhookValidierungsFehler):
            self._signiert_senden(self._payload(zeitstempel="gestern Mittag"), max_alter_sekunden=REPLAY_FENSTER)


@mark
class AnfragenPrioritaetsFilterTest(unittest.TestCase):
    """GET /api/anfragen?prioritaet=... (optional, ohne Parameter unverändert)."""

    @classmethod
    def setUpClass(cls) -> None:
        # flowdesk.main öffnet beim Import eine DB: vorher auf eine Temp-DB zeigen, damit keine echte DB berührt wird.
        cls._tmp = tempfile.TemporaryDirectory()
        cls._pfad_alt = os.environ.get("FLOWDESK_DB_PFAD")
        os.environ["FLOWDESK_DB_PFAD"] = str(Path(cls._tmp.name) / "import.db")
        from fastapi.testclient import TestClient

        from flowdesk import main

        cls.main = main
        cls.client = TestClient(main.app)

    @classmethod
    def tearDownClass(cls) -> None:
        if cls._pfad_alt is None:
            os.environ.pop("FLOWDESK_DB_PFAD", None)
        else:
            os.environ["FLOWDESK_DB_PFAD"] = cls._pfad_alt
        cls._tmp.cleanup()

    def setUp(self) -> None:
        self._dbdir = tempfile.TemporaryDirectory()
        self.conn = db.reset_datenbank(Path(self._dbdir.name) / "filter.db")
        # Seed enthält ggf. keine kritische Anfrage: dann legt der Test selbst eine an.
        if not self.conn.execute("SELECT 1 FROM anfragen WHERE prioritaet = 'kritisch'").fetchone():
            self.conn.execute(
                "INSERT INTO anfragen (id, kunde_id, vertrag_id, quelle, betreff, text, kategorie, prioritaet, status, erstellt_am) "
                "VALUES ('ANF-TEST-KRIT', 'K-101', NULL, 'test', 'Testfall kritisch', 'Anlage steht.', 'stoerung', 'kritisch', 'neu', ?)",
                (datetime.now(timezone.utc).isoformat(),),
            )
            self.conn.commit()
        patcher = patch.object(self.main, "CONN", self.conn)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self) -> None:
        self.conn.close()
        self._dbdir.cleanup()

    def test_mit_filter_liefert_nur_diese_prioritaet(self) -> None:
        erwartet = [r["id"] for r in self.conn.execute(
            "SELECT id FROM anfragen WHERE prioritaet = 'kritisch' ORDER BY erstellt_am DESC").fetchall()]
        res = self.client.get("/api/anfragen", params={"prioritaet": "kritisch"})
        self.assertEqual(res.status_code, 200)
        daten = res.json()
        self.assertGreater(len(daten), 0)
        self.assertTrue(all(a["prioritaet"] == "kritisch" for a in daten))
        self.assertEqual([a["id"] for a in daten], erwartet)

    def test_ohne_filter_verhaelt_sich_wie_bisher(self) -> None:
        erwartet = [dict(r) for r in self.conn.execute("SELECT * FROM anfragen ORDER BY erstellt_am DESC").fetchall()]
        res = self.client.get("/api/anfragen")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), erwartet)

    def test_ungueltiger_wert_liefert_422_mit_klarer_meldung(self) -> None:
        for wert in ("dringend", "", "Kritisch"):
            with self.subTest(wert=wert):
                res = self.client.get("/api/anfragen", params={"prioritaet": wert})
                self.assertEqual(res.status_code, 422)
                detail = res.json()["detail"]
                for erlaubt in ("kritisch", "hoch", "normal", "niedrig"):
                    self.assertIn(erlaubt, detail)


if __name__ == "__main__":
    unittest.main()
