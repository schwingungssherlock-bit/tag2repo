"""Eigene Tests Tag 03 (Pro): HMAC-Signatur über rohe Bytes und Replay-Fenster (300 s) im Störungs-Webhook."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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

    def test_ungueltiges_zeitstempelformat_wird_abgelehnt(self) -> None:
        with self.assertRaises(webhooks.WebhookValidierungsFehler):
            self._signiert_senden(self._payload(zeitstempel="gestern Mittag"), max_alter_sekunden=REPLAY_FENSTER)


if __name__ == "__main__":
    unittest.main()
