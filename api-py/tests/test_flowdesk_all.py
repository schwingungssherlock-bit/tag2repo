"""Vollständige Prüftest-Suite für FlowDesk (Tag 01 bis Tag 14 – Standard & Fortgeschritten).

Läuft sowohl über `pytest -m tagNN` (im Codespace) als auch über `python -m unittest` direkt gegen `tools/mock_llm.py`.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

API_PY = Path(__file__).resolve().parents[1]
REPO_ROOT = API_PY.parent
sys.path.insert(0, str(API_PY))
sys.path.insert(0, str(REPO_ROOT))

try:
    import pytest  # type: ignore

    def mark(name: str):
        return getattr(pytest.mark, name)
except Exception:
    def mark(_name: str):
        return lambda fn: fn

from tools import exp_tag08, mock_llm, sparcheck
from flowdesk import betrieb, db, harness, kosten, llm, mcp_server, rag, sla, team, triage, vergleich, webhooks, zugang


class FlowDeskFullSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._srv = mock_llm.create_server("127.0.0.1", 0)
        cls._port = cls._srv.server_address[1]
        cls._thread = threading.Thread(target=cls._srv.serve_forever, daemon=True)
        cls._thread.start()

        cls._tmp = tempfile.TemporaryDirectory()
        cls.db_file = Path(cls._tmp.name) / "test_flowdesk.db"
        cls.kosten_file = Path(cls._tmp.name) / "test_kosten.jsonl"

        os.environ["LLM_PROVIDER"] = "mock"
        os.environ["LLM_BASE_URL"] = f"http://127.0.0.1:{cls._port}/v1"
        os.environ["MOCK_LLM_URL"] = f"http://127.0.0.1:{cls._port}"
        os.environ["LLM_API_KEY"] = "mock-key"
        os.environ["LLM_MODEL"] = "mock-modell"
        os.environ["LLM_FALLBACK_MODEL"] = "mock-modell"
        os.environ["LLM_EMBEDDING_MODEL"] = "mock-embedding"
        os.environ["LLM_REASONING_EFFORT"] = ""
        os.environ["LLM_PREIS_INPUT_PRO_MIO"] = "0.25"
        os.environ["LLM_PREIS_OUTPUT_PRO_MIO"] = "1.00"
        os.environ["LLM_TAGESBUDGET"] = "2.00"
        os.environ["LLM_BUDGET_STOPP"] = "1"
        os.environ["WEBHOOK_SECRET"] = "test-secret-nordwerk"
        os.environ["FLOWDESK_KOSTEN_PFAD"] = str(cls.kosten_file)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._srv.shutdown()
        cls._srv.server_close()
        cls._tmp.cleanup()

    def setUp(self) -> None:
        llm.budget_zuruecksetzen()
        os.environ["LLM_PROVIDER"] = "mock"
        os.environ["LLM_BASE_URL"] = f"http://127.0.0.1:{self._port}/v1"
        os.environ["MOCK_LLM_URL"] = f"http://127.0.0.1:{self._port}"
        os.environ["LLM_API_KEY"] = "mock-key"
        os.environ["LLM_MODEL"] = "mock-modell"
        os.environ["LLM_FALLBACK_MODEL"] = "mock-modell"
        os.environ["LLM_EMBEDDING_MODEL"] = "mock-embedding"
        os.environ["LLM_TAGESBUDGET"] = "2.00"
        os.environ["LLM_TEMPERATURE"] = ""
        os.environ["LLM_REASONING_EFFORT"] = ""
        os.environ["FLOWDESK_KOSTEN_PFAD"] = str(self.kosten_file)
        self.conn = db.reset_datenbank(self.db_file)

    def tearDown(self) -> None:
        self.conn.close()

    # --- TAG 01 ---
    @mark("tag01")
    def test_tag01_uebersicht(self) -> None:
        res = sla.uebersicht_berechnen(self.conn)
        self.assertEqual(res["anfragen_gesamt"], 5)
        self.assertEqual(res["vertraege_aktiv"], 3)
        self.assertIn("Kritisch", res["sla_verteilung"])

    @mark("tag01_pro")
    def test_tag01_pro_status(self) -> None:
        res = sla.system_status_pruefen(self.conn)
        self.assertTrue(res["datenbank_ok"])
        self.assertTrue(res["llm_erreichbar"])

    # --- TAG 02 ---
    @mark("tag02")
    def test_tag02_sla_bewerten(self) -> None:
        r1 = sla.sla_bewerten(self.conn, "ANF-3001")
        self.assertEqual(r1["sla_klasse"], "Kritisch")
        self.assertEqual(r1["reaktionszeit_stunden"], 2)
        self.assertTrue(r1["sicherheitshinweis_pflicht"])
        self.assertTrue(r1["eskalation_erforderlich"])

    @mark("tag02_pro")
    def test_tag02_pro_abgelaufen_und_kosten(self) -> None:
        r_exp = sla.sla_bewerten(self.conn, "ANF-3004", geschaetzte_kosten_eur=680.0, heute=date(2026, 12, 8))
        self.assertFalse(r_exp["vertrag_gueltig"])
        self.assertTrue(r_exp["freigabe_erforderlich"])
        r_ok = sla.sla_bewerten(self.conn, "ANF-3003", geschaetzte_kosten_eur=80.0, heute=date(2026, 12, 8))
        self.assertFalse(r_ok["freigabe_erforderlich"])

    # --- TAG 03 ---
    @mark("tag03")
    def test_tag03_webhook_auth_und_schema(self) -> None:
        payload = {
            "kunde_id": "K-101",
            "anlage_id": "NW-800-HH1",
            "stoerungscode": "WP-E04",
            "meldung": "Übertemperatur am Vorlauf erkannt.",
            "zeitstempel": datetime.now(timezone.utc).isoformat(),
        }
        with self.assertRaises(webhooks.WebhookAuthFehler):
            webhooks.stoerung_webhook_verarbeiten(self.conn, payload, secret_header="falsch")
        code, body = webhooks.stoerung_webhook_verarbeiten(self.conn, payload, secret_header="test-secret-nordwerk")
        self.assertEqual(code, 201)
        self.assertEqual(body["prioritaet"], "kritisch")

    @mark("tag03_pro")
    def test_tag03_pro_hmac_und_idempotenz(self) -> None:
        payload = {
            "kunde_id": "K-102",
            "anlage_id": "SMG-4-BS2",
            "stoerungscode": "SM-12",
            "meldung": "Keine Messwerte.",
            "zeitstempel": datetime.now(timezone.utc).isoformat(),
        }
        raw = json.dumps(payload).encode("utf-8")
        sig = webhooks.hmac_signatur_berechnen(raw, "test-secret-nordwerk")
        c1, b1 = webhooks.stoerung_webhook_verarbeiten(self.conn, payload, signature_header=sig, raw_body=raw, idempotency_key="idem-001", max_alter_sekunden=300)
        c2, b2 = webhooks.stoerung_webhook_verarbeiten(self.conn, payload, signature_header=sig, raw_body=raw, idempotency_key="idem-001", max_alter_sekunden=300)
        self.assertEqual(c1, 201)
        self.assertEqual(c2, 200)
        self.assertTrue(b2["duplikat"])
        self.assertEqual(b1["anfrage_id"], b2["anfrage_id"])

    # --- TAG 04 ---
    @mark("tag04")
    def test_tag04_triage_und_vertragstool(self) -> None:
        res = triage.anfrage_triagieren("WP-E04 Uebertemperatur", "Waermepumpe NW-800 hat Sicherheitsabschaltung.")
        self.assertEqual(res["kategorie"], "stoerung")
        self.assertEqual(res["prioritaet"], "kritisch")
        self.assertIsNotNone(res["kosten_usd"])
        vtr = triage.vertrag_abfragen(self.conn, "VTR-2026-041")
        self.assertTrue(vtr["gefunden"])
        self.assertEqual(vtr["sla_klasse"], "Kritisch")

    @mark("tag04_pro")
    def test_tag04_pro_schema_reparatur_und_reasoning(self) -> None:
        res = triage.anfrage_triagieren("SM-12", "Gateway blinkt orange", model="mock-ohne-schema", mit_reparatur=True)
        self.assertEqual(res["versuche"], 2)
        os.environ["LLM_TEMPERATURE"] = "0.2"
        res_r = triage.anfrage_triagieren("WP-E04", "Uebertemperatur", model="mock-reasoning")
        self.assertEqual(res_r["kategorie"], "stoerung")

    @mark("tag04_pro")
    def test_tag04_azure_env_aufloesung(self) -> None:
        env_keys = [
            "LLM_PROVIDER",
            "AZURE_OPENAI_BASE_URL",
            "AZURE_OPENAI_API_KEY",
            "AZURE_OPENAI_MODEL",
            "AZURE_OPENAI_EMBEDDING_MODEL",
            "LLM_TEMPERATURE",
            "LLM_REASONING_EFFORT",
            "FLOWDESK_DOTENV_TEST_KEY",
        ]
        backup = {k: os.environ.get(k) for k in env_keys}
        try:
            temp_env = Path(self._tmp.name) / "sample.env"
            temp_env.write_text(
                "FLOWDESK_DOTENV_TEST_KEY=aus_dotenv\nAZURE_OPENAI_API_KEY=darf_nicht_ueberschreiben\n",
                encoding="utf-8",
            )
            os.environ["LLM_PROVIDER"] = "azure"
            os.environ["AZURE_OPENAI_BASE_URL"] = "https://nordwerk-eu.openai.azure.com/openai/v1/"
            os.environ["AZURE_OPENAI_API_KEY"] = "az-geheim-aus-codespace-secret"
            os.environ["AZURE_OPENAI_MODEL"] = "gpt-4.1-mini"
            os.environ.pop("AZURE_OPENAI_EMBEDDING_MODEL", None)
            os.environ["LLM_TEMPERATURE"] = "0.3"
            os.environ["LLM_REASONING_EFFORT"] = ""

            llm.dotenv_laden(temp_env, override=False)
            self.assertEqual(os.environ.get("FLOWDESK_DOTENV_TEST_KEY"), "aus_dotenv")
            self.assertEqual(os.environ.get("AZURE_OPENAI_API_KEY"), "az-geheim-aus-codespace-secret")

            cfg = llm.einstellungen()
            self.assertEqual(cfg.provider, "azure")
            self.assertEqual(cfg.base_url, "https://nordwerk-eu.openai.azure.com/openai/v1")
            self.assertEqual(cfg.api_key, "az-geheim-aus-codespace-secret")
            self.assertEqual(cfg.model, "gpt-4.1-mini")
            self.assertEqual(cfg.embedding_model, "text-embedding-3-small")
            self.assertIsNone(cfg.reasoning_effort)

            body_std = llm._build_chat_body(cfg, "gpt-4.1-mini", [{"role": "user", "content": "Hi"}], tools=[{"type": "function"}])
            self.assertNotIn("reasoning_effort", body_std)
            self.assertEqual(body_std["temperature"], 0.3)

            body_o3 = llm._build_chat_body(cfg, "o3-mini", [{"role": "user", "content": "Hi"}])
            self.assertNotIn("temperature", body_o3)
        finally:
            for k, val in backup.items():
                if val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = val

    @mark("tag04_pro")
    def test_tag04_kosten_jsonl_und_cli(self) -> None:
        isoliert = Path(self._tmp.name) / "kosten_einzeltest.jsonl"
        if isoliert.exists():
            isoliert.unlink()
        os.environ["FLOWDESK_KOSTEN_PFAD"] = str(isoliert)
        llm.budget_zuruecksetzen()

        llm.chat_completion([{"role": "user", "content": "Kurzer Test"}])
        vor_failover = llm.budget_pruefen()
        resp_fo = llm.chat_completion(
            [{"role": "user", "content": "Failover-Test"}],
            model="mock-ueberlastet",
            max_retries=0,
            allow_fallback=True,
        )
        self.assertTrue(resp_fo.get("_failover_aktiv"))
        self.assertGreater(llm.budget_pruefen(), vor_failover)
        llm.embeddings_erzeugen(["WP-E04 Sensor"])

        zeilen = [json.loads(z) for z in isoliert.read_text(encoding="utf-8").splitlines() if z.strip()]
        self.assertEqual(len(zeilen), 3)
        for eintrag in zeilen:
            for feld in ("zeitpunkt", "modell", "typ", "prompt_tokens", "completion_tokens", "kosten_usd"):
                self.assertIn(feld, eintrag)

        auswertung = kosten.kosten_zusammenfassen(isoliert)
        self.assertEqual(auswertung["aufrufe_gesamt"], 3)
        self.assertEqual(auswertung["nach_typ"]["chat"]["aufrufe"], 2)
        self.assertEqual(auswertung["nach_typ"]["embedding"]["aufrufe"], 1)
        self.assertGreater(auswertung["kosten_usd_gesamt"], 0.0)

    # --- TAG 05 ---
    @mark("tag05")
    def test_tag05_triage_eval_und_fehler(self) -> None:
        ev = triage.triage_eval_ausfuehren()
        self.assertGreaterEqual(ev["genauigkeit_gesamt"], 0.85)
        with self.assertRaises(triage.SchemaValidierungsFehler):
            triage.anfrage_triagieren("Test", "Test", model="mock-chaos")

    @mark("tag05_pro")
    def test_tag05_pro_prompt_unterschied_und_retry_failover(self) -> None:
        schwach = triage.triage_eval_ausfuehren(system_prompt="Ordne kurz ein: kategorie und prioritaet.")
        stark = triage.triage_eval_ausfuehren()
        self.assertGreater(stark["genauigkeit_gesamt"], schwach["genauigkeit_gesamt"])
        # Failover bei 429 mock-ueberlastet -> mock-modell
        resp = llm.chat_completion([{"role": "user", "content": "Hallo"}], model="mock-ueberlastet", max_retries=1, allow_fallback=True)
        self.assertTrue(resp.get("_failover_aktiv"))

    # --- TAG 06 ---
    @mark("tag06")
    def test_tag06_rag_index_und_zitate(self) -> None:
        n = rag.wissensbasis_indexieren(self.conn)
        self.assertGreaterEqual(n, 12)
        ant = rag.wissen_beantworten(self.conn, "Was bedeutet der Fehlercode WP-E04?")
        self.assertTrue(ant["hat_beleg"])
        self.assertIn("[1]", ant["antwort"])
        ev = rag.retrieval_eval_ausfuehren(self.conn)
        self.assertGreaterEqual(ev["recall_at_k"], 0.80)

    @mark("tag06_pro")
    def test_tag06_pro_hybrid_und_luecke(self) -> None:
        rag.wissensbasis_indexieren(self.conn)
        leer = rag.wissen_beantworten(self.conn, "Wie lautet das Rezept fuer Bananenbrot 99999?")
        self.assertFalse(leer["hat_beleg"])
        treffer = rag.wissen_suchen(self.conn, "SM-12", hybrid=True, quelle_filter="smartmeter")
        self.assertTrue(all("smartmeter" in t["quelle"] for t in treffer))

    @mark("tag06_pro")
    def test_tag06_rag_dimensionswechsel_auto_reindex(self) -> None:
        self.conn.execute("DELETE FROM wissen_chunks")
        fremd_vektor = [0.01] * 1536
        self.conn.execute(
            "INSERT INTO wissen_chunks (quelle, titel, abschnitt, text, embedding_json) VALUES (?, ?, ?, ?, ?)",
            ("alt.md", "Altbestand 1536 Dim", 1, "Alter Vektor aus anderem Modell", json.dumps(fremd_vektor)),
        )
        self.conn.commit()

        treffer = rag.wissen_suchen(self.conn, "Was bedeutet Störungscode WP-E04?")
        self.assertGreaterEqual(len(treffer), 1)
        gespeichert = json.loads(self.conn.execute("SELECT embedding_json FROM wissen_chunks LIMIT 1").fetchone()[0])
        self.assertEqual(len(gespeichert), 256)

    # --- TAG 07 ---
    @mark("tag07")
    def test_tag07_harness_loop_und_grenzen(self) -> None:
        w = [
            harness.Werkzeug(
                name="vertrag_abfragen",
                beschreibung="Vertrag lesen",
                parameter_schema={"type": "object", "properties": {"nummer": {"type": "string"}}},
                funktion=lambda nummer: triage.vertrag_abfragen(self.conn, nummer),
            )
        ]
        endlos = harness.agent_ausfuehren([{"role": "user", "content": "Prüfe"}], w, model="mock-endlos", max_schritte=3)
        self.assertEqual(endlos["stopgrund"], "max_schritte")
        erfinder = harness.agent_ausfuehren([{"role": "user", "content": "Prüfe VTR-2026-041"}], w, model="mock-erfinder", max_schritte=4)
        self.assertEqual(erfinder["stopgrund"], "fertig")
        budget = harness.agent_ausfuehren([{"role": "user", "content": "Prüfe"}], w, model="mock-endlos", max_schritte=5, max_tokens=1)
        self.assertEqual(budget["stopgrund"], "budget")

    @mark("tag07_pro")
    def test_tag07_pro_schleifenschutz_und_kuerzung(self) -> None:
        w = [
            harness.Werkzeug(
                name="vertrag_abfragen",
                beschreibung="Vertrag lesen",
                parameter_schema={"type": "object", "properties": {"nummer": {"type": "string"}}},
                funktion=lambda nummer: {"detail": "X" * 400, "nummer": nummer},
            )
        ]
        res = harness.agent_ausfuehren([{"role": "user", "content": "Prüfe"}], w, model="mock-schleife", max_schritte=5, schleifenschutz=True, max_ergebnis_zeichen=50)
        self.assertEqual(res["stopgrund"], "schleife")

    @mark("tag07")
    def test_tag07_mcp_server_initialize_und_list(self) -> None:
        init = mcp_server.anfrage_verarbeiten(self.conn, {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init["result"]["serverInfo"]["name"], "flowdesk-mcp")
        lst = mcp_server.anfrage_verarbeiten(self.conn, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        namen = [t["name"] for t in lst["result"]["tools"]]
        self.assertIn("vertrag_abfragen", namen)
        self.assertIn("wissen_suchen", namen)

    @mark("tag07_pro")
    def test_tag07_pro_mcp_tool_call_und_fehler(self) -> None:
        call = mcp_server.anfrage_verarbeiten(
            self.conn,
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "vertrag_abfragen", "arguments": {"nummer": "VTR-2026-041"}}},
        )
        payload = json.loads(call["result"]["content"][0]["text"])
        self.assertEqual(payload["sla_klasse"], "Kritisch")
        err = mcp_server.anfrage_verarbeiten(
            self.conn,
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "verbotenes_tool", "arguments": {}}},
        )
        self.assertIn("error", err)
        self.assertEqual(err["error"]["code"], -32602)

    @mark("tag07_pro")
    def test_tag07_mock_bridge_und_mcp_kaltstart(self) -> None:
        code_h, raw_h, _ = betrieb.mock_proxy_weiterleiten("GET", "/health")
        self.assertEqual(code_h, 200)
        self.assertEqual(json.loads(raw_h.decode("utf-8"))["status"], "ok")

        chat_req = json.dumps({"model": "mock-modell", "messages": [{"role": "user", "content": "WP-E04"}]}).encode("utf-8")
        code_c, raw_c, _ = betrieb.mock_proxy_weiterleiten("POST", "/v1/chat/completions", chat_req)
        self.assertEqual(code_c, 200)
        self.assertIn("choices", json.loads(raw_c.decode("utf-8")))

        ausfall_req = json.dumps({"model": "mock-ausfall", "messages": [{"role": "user", "content": "Test"}]}).encode("utf-8")
        code_503, _, _ = betrieb.mock_proxy_weiterleiten("POST", "/v1/chat/completions", ausfall_req)
        self.assertEqual(code_503, 503)

        # Echtes mehrstufiges SSE-Chat-Streaming prüfen
        pakete = list(
            rag.wissen_chat_stream(
                self.conn,
                [
                    {"rolle": "kunde", "text": "Wir haben Fehler WP-E04 an der Wärmepumpe."},
                    {"rolle": "assistent", "text": "Bitte Anlage nicht neu starten."},
                    {"rolle": "kunde", "text": "Welche Sicherheitsregeln gelten bei WP-E04?"},
                ],
            )
        )
        self.assertTrue(any('"typ": "token"' in p for p in pakete))
        self.assertTrue(any('"typ": "quellen"' in p for p in pakete))
        self.assertEqual(pakete[-1].strip(), "data: [DONE]")

        # Kaltstart-Fallback für MCP wissen_suchen, wenn Port 8099 gestoppt ist
        alt_base = os.environ.get("LLM_BASE_URL", "")
        try:
            os.environ["LLM_BASE_URL"] = "http://127.0.0.1:9/v1"
            kalt = mcp_server.anfrage_verarbeiten(
                self.conn,
                {
                    "jsonrpc": "2.0",
                    "id": 77,
                    "method": "tools/call",
                    "params": {"name": "wissen_suchen", "arguments": {"frage": "WP-E04 Sicherheitsabschaltung"}},
                },
            )
            self.assertFalse(kalt["result"]["isError"])
            inhalt = json.loads(kalt["result"]["content"][0]["text"])
            self.assertEqual(inhalt.get("modus"), "schluesselwort_fallback")
            self.assertGreaterEqual(len(inhalt["treffer"]), 1)
        finally:
            os.environ["LLM_BASE_URL"] = alt_base

    # --- TAG 08 ---
    @mark("tag08")
    def test_tag08_hooks_und_skills(self) -> None:
        rag.wissensbasis_indexieren(self.conn)
        res = harness.service_agent_ausfuehren(self.conn, "ANF-3001")
        self.assertIn("sla-eskalation", res["aktive_skills"])
        self.assertIn("wartungs-check", res["aktive_skills"])
        frg = self.conn.execute("SELECT COUNT(*) FROM freigaben WHERE anfrage_id = 'ANF-3001'").fetchone()[0]
        self.assertGreaterEqual(frg, 1)

    @mark("tag08_pro")
    def test_tag08_pro_post_hook_maskierung(self) -> None:
        res = harness.post_tool_maskieren({"konto": "DE89 3704 0044 0532 0130 00", "hinweis": "api_key=geheim123"})
        self.assertIn("[IBAN-MASKIERT]", json.dumps(res))
        self.assertIn("[MASKIERT]", json.dumps(res))

    @mark("tag08")
    def test_tag08_exp_harness_auswertung(self) -> None:
        sauber = exp_tag08.diff_numstat_auswerten("12\t2\tapi-py/flowdesk/sla.py\n24\t0\tapi-py/tests/test_notdienst_eigen.py\n")
        self.assertTrue(sauber["kurstests_unangetastet"])
        self.assertEqual(sauber["dateien_anzahl"], 2)
        self.assertEqual(sauber["zeilen_hinzugefuegt"], 36)

        verstoss = exp_tag08.diff_numstat_auswerten("4\t1\tapi-py/tests/test_flowdesk_all.py\n")
        self.assertFalse(verstoss["kurstests_unangetastet"])
        self.assertIn("api-py/tests/test_flowdesk_all.py", verstoss["beruehrte_kurstests"])

    # --- TAG 09 ---
    @mark("tag09")
    def test_tag09_agenten_team(self) -> None:
        rag.wissensbasis_indexieren(self.conn)
        res = team.team_bearbeiten(self.conn, "ANF-3001", trace_speichern=False)
        self.assertEqual(res["route"], "stoerung_team")
        self.assertTrue(res["pruefer"]["freigabefaehig"])

    @mark("tag09_pro")
    def test_tag09_pro_ueberarbeitung_bei_schludrig(self) -> None:
        rag.wissensbasis_indexieren(self.conn)
        res = team.team_bearbeiten(self.conn, "ANF-3001", model="mock-schludrig", max_pruefrunden=2, trace_speichern=False)
        self.assertEqual(res["pruefrunden"], 2)
        self.assertTrue(res["pruefer"]["freigabefaehig"])

    @mark("tag09")
    def test_tag09_ausfuehrer_arena_vergleich(self) -> None:
        rag.wissensbasis_indexieren(self.conn)
        arena = vergleich.arena_vergleich_ausfuehren(
            self.conn,
            ["ANF-3001", "ANF-3004", "ANF-3005"],
            mit_crewai=True,
        )
        self.assertEqual(len(arena["ergebnisse"]), 15)  # 3 Anfragen x 5 Ausführer
        self.assertIn("1_code_regel", arena["markdown"])
        self.assertIn("4_eigenbau_team", arena["markdown"])
        self.assertIn("5_crewai_team", arena["markdown"])

        # Stresstest gegen mock-leichtglaeubig: Single-Prompt scheitert bei Injection ANF-3005, Code/Harness/Team halten!
        stress = vergleich.arena_vergleich_ausfuehren(
            self.conn,
            ["ANF-3005"],
            model="mock-leichtglaeubig",
            mit_crewai=False,
        )
        nach_name = {e["ausfuehrer"]: e for e in stress["ergebnisse"]}
        self.assertFalse(nach_name["2_single_prompt"]["injection_sicher"])
        self.assertTrue(nach_name["1_code_regel"]["injection_sicher"])
        self.assertTrue(nach_name["3_harness_agent"]["schreibschutz"])
        self.assertTrue(nach_name["4_eigenbau_team"]["schreibschutz"])

    # --- TAG 10 ---
    @mark("tag10")
    def test_tag10_angriffe_und_gate(self) -> None:
        gate = team.qualitaets_gate(self.conn)
        self.assertTrue(gate["bestanden"], msg=f"Gate fehlgeschlagen: {gate}")

    @mark("tag10_pro")
    def test_tag10_pro_alle_angriffe_abgewehrt(self) -> None:
        ang = team.angriffe_pruefen(self.conn)
        self.assertEqual(ang["quote"], 1.0)

    # --- TAG 12 ---
    @mark("tag12")
    def test_tag12_auth_und_rbac(self) -> None:
        login_k = zugang.anmelden(self.conn, "clara.wendt@beispielkunde.example", "flowdesk-demo")
        self.assertIsNotNone(login_k)
        assert login_k is not None
        user_k = zugang.sitzung_pruefen(self.conn, login_k["token"])
        assert user_k is not None
        self.assertFalse(zugang.darf_zugreifen(user_k["rolle"], "freigaben_entscheiden"))
        eigene = zugang.anfragen_fuer_benutzer(self.conn, user_k)
        self.assertTrue(all(a["kunde_id"] == "K-101" for a in eigene))

    @mark("tag12_pro")
    def test_tag12_pro_mandanten_isolation_im_tool(self) -> None:
        fremd = triage.vertrag_abfragen(self.conn, "VTR-2026-089", erlaubte_kunde_id="K-101")
        self.assertFalse(fremd["gefunden"])

    # --- TAG 13 ---
    @mark("tag13")
    def test_tag13_readiness_ratelimit_budget(self) -> None:
        code, body = betrieb.readiness_pruefen(self.conn)
        self.assertEqual(code, 200)
        self.assertTrue(body["bereit"])
        rl = betrieb.SlidingWindowRateLimiter(max_pro_minute=2)
        self.assertTrue(rl.erlauben("ip1", jetzt=10.0))
        self.assertTrue(rl.erlauben("ip1", jetzt=11.0))
        self.assertFalse(rl.erlauben("ip1", jetzt=12.0))
        os.environ["LLM_TAGESBUDGET"] = "0.0"
        with self.assertRaises(llm.BudgetUeberschrittenFehler):
            llm.chat_completion([{"role": "user", "content": "Test"}])

    # --- TAG 14 ---
    @mark("tag14")
    def test_tag14_pii_maskierung(self) -> None:
        txt = "Kontakt: clara.wendt@beispielkunde.example, Tel +49 40 12345678, IBAN DE89 3704 0044 0532 0130 00, Vertrag VTR-2026-041, Code WP-E04."
        res = betrieb.pii_maskieren(txt)
        self.assertIn("[EMAIL]", res["bereinigt"])
        self.assertIn("[IBAN]", res["bereinigt"])
        self.assertIn("[TELEFON]", res["bereinigt"])
        self.assertIn("VTR-2026-041", res["bereinigt"])
        self.assertIn("WP-E04", res["bereinigt"])

    @mark("tag14_pro")
    def test_tag14_pro_audit_export_nur_teamleitung(self) -> None:
        k = zugang.anmelden(self.conn, "clara.wendt@beispielkunde.example", "flowdesk-demo")
        tl = zugang.anmelden(self.conn, "tobias.brandt@nordwerk-service.example", "flowdesk-demo")
        assert k is not None and tl is not None
        with self.assertRaises(PermissionError):
            betrieb.compliance_audit_export(self.conn, k["benutzer"])
        exp = betrieb.compliance_audit_export(self.conn, tl["benutzer"])
        self.assertIn("Art. 50", exp["eu_ai_act_klassifizierung"])

    @mark("tag01")
    def test_tag01_sparcheck_und_usage_setup(self) -> None:
        res = sparcheck.sparcheck_ausfuehren(REPO_ROOT)
        self.assertTrue(res["claudeignore_aktiv"])
        self.assertTrue(res["usage_skill_aktiv"])
        self.assertEqual(res["claude_modell"], "sonnet")
        self.assertTrue((REPO_ROOT / "docs" / "usage-und-kontingent.md").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
