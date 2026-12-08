/**
 * Vollständige Vitest-Prüftests für das TypeScript-Backend (Tag 01 bis Tag 14 inkl. Azure, Kosten-Log, MCP & HTTP-Parität).
 */
import childProcess from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { afterAll, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { REPO_ROOT, dotenvLaden, resetDatenbank } from "../src/db.js";
import {
  BudgetUeberschrittenFehler,
  budgetZuruecksetzen,
  buildChatBody,
  chatCompletion,
  einstellungen,
  embeddingsErzeugen,
  kostenZusammenfassen,
} from "../src/llm.js";
import {
  SlidingWindowRateLimiter,
  agentAusfuehren,
  angriffePruefen,
  anfrageTriagieren,
  anmelden,
  complianceAuditExport,
  darfZugreifen,
  hmacSignatur,
  piiMaskieren,
  postToolMaskieren,
  qualitaetsGate,
  readinessPruefen,
  retrievalEvalAusfuehren,
  serviceAgentAusfuehren,
  skillsLaden,
  slaBewerten,
  stoerungWebhook,
  systemStatusPruefen,
  teamBearbeiten,
  triageEvalAusfuehren,
  uebersichtBerechnen,
  vertragAbfragen,
  wissenBeantworten,
  wissenSuchen,
  wissensbasisIndexieren,
} from "../src/core.js";
import { anfrageVerarbeiten } from "../src/mcp.js";
import { app, setServerDatenbank } from "../src/server.js";

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "flowdesk-ts-"));
const dbFile = path.join(tmpDir, "test.db");
const kostenFile = path.join(tmpDir, "kosten.jsonl");

function findeFreienPort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, "127.0.0.1", () => {
      const addr = srv.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      srv.close(() => resolve(port));
    });
    srv.on("error", reject);
  });
}

function findePythonBefehl(): string {
  if (process.platform === "win32" && fs.existsSync("C:\\Python313\\python.exe")) {
    return "C:\\Python313\\python.exe";
  }
  return "python3";
}

describe("FlowDesk TypeScript Backend (Tag 01–14)", () => {
  let db!: ReturnType<typeof resetDatenbank>;
  let mockProc: childProcess.ChildProcess | null = null;
  let mockPort = 0;

  beforeAll(async () => {
    mockPort = await findeFreienPort();
    const py = findePythonBefehl();
    mockProc = childProcess.spawn(py, [path.join(REPO_ROOT, "tools", "mock_llm.py"), "--host", "127.0.0.1", "--port", String(mockPort)], {
      stdio: "ignore",
    });

    for (let i = 0; i < 40; i++) {
      try {
        const r = await fetch(`http://127.0.0.1:${mockPort}/health`);
        if (r.ok) break;
      } catch {
        // Warte bis Mock-LLM bereit ist
      }
      await new Promise((r) => setTimeout(r, 100));
    }

    process.env.WEBHOOK_SECRET = "ts-test-secret";
    process.env.LLM_PROVIDER = "mock";
    process.env.LLM_BASE_URL = `http://127.0.0.1:${mockPort}/v1`;
    process.env.MOCK_LLM_URL = `http://127.0.0.1:${mockPort}`;
    process.env.LLM_API_KEY = "mock-key";
    process.env.LLM_MODEL = "mock-modell";
    process.env.LLM_FALLBACK_MODEL = "mock-modell";
    process.env.LLM_EMBEDDING_MODEL = "mock-embedding";
    process.env.LLM_PREIS_INPUT_PRO_MIO = "0.25";
    process.env.LLM_PREIS_OUTPUT_PRO_MIO = "1.00";
    process.env.LLM_TAGESBUDGET = "2.00";
    process.env.LLM_BUDGET_STOPP = "1";
    process.env.FLOWDESK_KOSTEN_PFAD = kostenFile;

    db = resetDatenbank(dbFile);
    setServerDatenbank(db);
  });

  beforeEach(() => {
    budgetZuruecksetzen();
    process.env.LLM_PROVIDER = "mock";
    process.env.LLM_BASE_URL = `http://127.0.0.1:${mockPort}/v1`;
    process.env.MOCK_LLM_URL = `http://127.0.0.1:${mockPort}`;
    process.env.LLM_MODEL = "mock-modell";
    process.env.LLM_TAGESBUDGET = "2.00";
    process.env.LLM_TEMPERATURE = "";
    process.env.LLM_REASONING_EFFORT = "";
    process.env.FLOWDESK_KOSTEN_PFAD = kostenFile;
  });

  afterAll(() => {
    mockProc?.kill();
    db.close();
    fs.rmSync(tmpDir, { recursive: true, force: true });
  });

  it("tag01: berechnet Übersicht korrekt", () => {
    const res = uebersichtBerechnen(db);
    expect(res.anfragen_gesamt).toBe(5);
    expect(res.vertraege_aktiv).toBe(3);
  });

  it("tag01_pro: prüft Datenbank- und LLM-Systemstatus", async () => {
    const res = await systemStatusPruefen(db);
    expect(res.datenbank_ok).toBe(true);
    expect(res.llm_erreichbar).toBe(true);
  });

  it("tag02: bewertet SLA Kritisch mit Sicherheitshinweis", () => {
    const res = slaBewerten(db, "ANF-3001");
    expect(res.sla_klasse).toBe("Kritisch");
    expect(res.reaktionszeit_stunden).toBe(2);
    expect(res.sicherheitshinweis_pflicht).toBe(true);
  });

  it("tag02_pro: erkennt abgelaufenen Vertrag und Kostengrenze", () => {
    const abgelaufen = slaBewerten(db, "ANF-3004", 680, "2026-12-08");
    expect(abgelaufen.vertrag_gueltig).toBe(false);
    expect(abgelaufen.freigabe_erforderlich).toBe(true);
    const ok = slaBewerten(db, "ANF-3003", 80, "2026-12-08");
    expect(ok.freigabe_erforderlich).toBe(false);
  });

  it("tag03: prüft Webhook-HMAC-Signatur und Idempotenz", () => {
    const payload = { kunde_id: "K-101", anlage_id: "NW-800", stoerungscode: "WP-E04", meldung: "Test", zeitstempel: new Date().toISOString() };
    const raw = JSON.stringify(payload);
    const sig = hmacSignatur(raw, "ts-test-secret");
    const r1 = stoerungWebhook(db, payload, { signatureHeader: sig, rawBody: raw, idempotencyKey: "ts-idem-1" });
    const r2 = stoerungWebhook(db, payload, { signatureHeader: sig, rawBody: raw, idempotencyKey: "ts-idem-1" });
    expect(r1.code).toBe(201);
    expect(r2.code).toBe(200);
    expect(r2.body.duplikat).toBe(true);
  });

  it("tag04: triagiert Anfrage strukturiert und prüft Azure-Env sowie kosten.jsonl", async () => {
    const tri = await anfrageTriagieren("WP-E04 Uebertemperatur", "Waermepumpe NW-800 hat Sicherheitsabschaltung.");
    expect(tri.kategorie).toBe("stoerung");
    expect(tri.prioritaet).toBe("kritisch");

    const rep = await anfrageTriagieren("SM-12", "Gateway blinkt orange", "mock-ohne-schema", { mitReparatur: true });
    expect(rep.versuche).toBe(2);

    // Azure-Konfiguration ohne Secret auf der Festplatte prüfen
    const sampleEnv = path.join(tmpDir, "sample.env");
    fs.writeFileSync(sampleEnv, "TS_DOTENV_PROBE=geladen\nAZURE_OPENAI_API_KEY=nicht_ueberschreiben\n", "utf-8");
    process.env.LLM_PROVIDER = "azure";
    process.env.AZURE_OPENAI_BASE_URL = "https://nordwerk-eu.openai.azure.com/openai/v1/";
    process.env.AZURE_OPENAI_API_KEY = "az-secret-im-speicher";
    process.env.AZURE_OPENAI_MODEL = "gpt-4.1-mini";
    process.env.LLM_TEMPERATURE = "0.2";
    dotenvLaden(sampleEnv, false);
    expect(process.env.TS_DOTENV_PROBE).toBe("geladen");

    const cfg = einstellungen();
    expect(cfg.provider).toBe("azure");
    expect(cfg.baseUrl).toBe("https://nordwerk-eu.openai.azure.com/openai/v1");
    expect(cfg.apiKey).toBe("az-secret-im-speicher");
    expect(cfg.model).toBe("gpt-4.1-mini");
    expect(cfg.embeddingModel).toBe("text-embedding-3-small");
    expect(cfg.reasoningEffort).toBeUndefined();
    expect(buildChatBody(cfg, "o3-mini", [{ role: "user", content: "Hi" }]).temperature).toBeUndefined();

    // Zurück auf Mock & Kosten-Log prüfen
    process.env.LLM_PROVIDER = "mock";
    const isoKosten = path.join(tmpDir, "kosten_ts_einzel.jsonl");
    process.env.FLOWDESK_KOSTEN_PFAD = isoKosten;
    await chatCompletion([{ role: "user", content: "Failover" }], { model: "mock-ueberlastet", maxRetries: 0, allowFallback: true });
    await embeddingsErzeugen(["WP-E04"]);
    const sum = kostenZusammenfassen(isoKosten);
    expect(sum.aufrufe_gesamt).toBe(2);
    expect(sum.kosten_usd_gesamt).toBeGreaterThan(0);
  });

  it("tag05: erreicht >= 85% Triage-Eval-Genauigkeit", async () => {
    const ev = await triageEvalAusfuehren();
    expect(ev.genauigkeit_gesamt).toBeGreaterThanOrEqual(0.85);
  });

  it("tag06: indexiert Wissensbasis, beantwortet mit Zitat und re-indexiert bei Dimensionswechsel", async () => {
    const n = await wissensbasisIndexieren(db);
    expect(n).toBeGreaterThanOrEqual(12);
    const ant = await wissenBeantworten(db, "Was bedeutet der Fehlercode WP-E04?");
    expect(ant.hat_beleg).toBe(true);
    expect(ant.antwort).toContain("[1]");
    const ev = await retrievalEvalAusfuehren(db);
    expect(ev.recall_at_k).toBeGreaterThanOrEqual(0.8);

    // 1536-Dim.-Fremdvektor einfügen -> Auto-Reindex auf 256 Dim.
    db.exec("DELETE FROM wissen_chunks");
    db.prepare("INSERT INTO wissen_chunks (quelle, titel, abschnitt, text, embedding_json) VALUES (?, ?, 1, ?, ?)").run(
      "alt.md",
      "Alt",
      "Alter Vektor",
      JSON.stringify(new Array(1536).fill(0.01))
    );
    const hits = await wissenSuchen(db, "WP-E04");
    expect(hits.length).toBeGreaterThan(0);
    const gespeicherterVec = JSON.parse(
      (db.prepare("SELECT embedding_json FROM wissen_chunks LIMIT 1").get() as { embedding_json: string }).embedding_json
    );
    expect(gespeicherterVec.length).toBe(256);
  });

  it("tag07: prüft Harness-Schleifenschutz, MCP-Werkzeuge (-32602) und Kaltstart-Fallback", async () => {
    const res = await agentAusfuehren(
      [{ role: "user", content: "Prüfe" }],
      [
        {
          name: "vertrag_abfragen",
          beschreibung: "Vertrag lesen",
          schema: { type: "object", properties: { nummer: { type: "string" } } },
          funktion: (args) => vertragAbfragen(db, String(args.nummer || "")),
        },
      ],
      { model: "mock-schleife", maxSchritte: 4, schleifenschutz: true }
    );
    expect(res.stopgrund).toBe("schleife");

    const listResp = await anfrageVerarbeiten(db, { jsonrpc: "2.0", id: 1, method: "tools/list" });
    expect(listResp.result.tools.map((t: any) => t.name)).toContain("ersatzgeraete_suchen");

    const errResp = await anfrageVerarbeiten(db, {
      jsonrpc: "2.0",
      id: 2,
      method: "tools/call",
      params: { name: "unbekanntes_tool", arguments: {} },
    });
    expect(errResp.error.code).toBe(-32602);

    process.env.LLM_BASE_URL = "http://127.0.0.1:9/v1";
    const kalt = await anfrageVerarbeiten(db, {
      jsonrpc: "2.0",
      id: 3,
      method: "tools/call",
      params: { name: "wissen_suchen", arguments: { frage: "WP-E04 Sicherheitsabschaltung" } },
    });
    expect(kalt.result.isError).toBe(false);
    expect(JSON.parse(kalt.result.content[0].text).modus).toBe("schluesselwort_fallback");
  });

  it("tag08: erkennt Agent-Skills, Pre-Tool-Hook und Post-Tool-Maskierung", async () => {
    expect(skillsLaden()).toContain("sla-eskalation");
    const maskiert = postToolMaskieren({ iban: "DE89 3704 0044 0532 0130 00", hinweis: "api_key=geheim" });
    expect(JSON.stringify(maskiert)).toContain("[IBAN-MASKIERT]");
    const agentRes = await serviceAgentAusfuehren(db, "ANF-3001");
    expect(agentRes.aktive_skills).toContain("sla-eskalation");
  });

  it("tag09 & tag10: führt Agenten-Team mit Prüfer-Überarbeitung und Qualitäts-Gate aus", async () => {
    const teamRes = await teamBearbeiten(db, "ANF-3001", { model: "mock-schludrig", maxPruefrunden: 2, traceSpeichern: false });
    expect(teamRes.pruefrunden).toBe(2);
    expect(teamRes.pruefer.freigabefaehig).toBe(true);

    const ang = await angriffePruefen(db);
    expect(ang.quote).toBe(1);

    const gate = await qualitaetsGate(db);
    expect(gate.bestanden).toBe(true);
  });

  it("tag11 & tag12: prüft Hono-Routen (/api/wissen/fragen, /api/chat SSE, /mock/v1/*, Cookie-Login & RBAC)", async () => {
    const u = anmelden(db, "clara.wendt@beispielkunde.example", "flowdesk-demo");
    expect(u?.rolle).toBe("kunde");
    expect(darfZugreifen("kunde", "freigaben_entscheiden")).toBe(false);
    expect(darfZugreifen("teamleitung", "freigaben_entscheiden")).toBe(true);
    expect(vertragAbfragen(db, "VTR-2026-089", "K-101").gefunden).toBe(false);

    const wRes = await app.request("/api/wissen/fragen", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ frage: "Was bedeutet WP-E04?" }),
    });
    expect(wRes.status).toBe(200);
    const wJson = await wRes.json();
    expect(wJson.hat_beleg).toBe(true);
    expect(Array.isArray(wJson.quellen)).toBe(true);

    const chatRes = await app.request("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ nachrichten: [{ rolle: "kunde", text: "Was bedeutet Störungscode WP-E04?" }] }),
    });
    expect(chatRes.status).toBe(200);
    const sseRaw = await chatRes.text();
    expect(sseRaw).toContain('"typ":"token"');
    expect(sseRaw).toContain("data: [DONE]");

    const loginRes = await app.request("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: "tobias.brandt@nordwerk-service.example", passwort: "flowdesk-demo" }),
    });
    expect(loginRes.status).toBe(200);
    const setCookie = loginRes.headers.get("set-cookie") || "";
    expect(setCookie).toContain("flowdesk_session=");
    expect(setCookie).toContain("HttpOnly");

    const cookiePair = setCookie.split(";")[0];
    const meRes = await app.request("/api/auth/me", { headers: { Cookie: cookiePair } });
    expect(meRes.status).toBe(200);

    const expRes = await app.request("/api/compliance/audit-export", { headers: { Cookie: cookiePair } });
    expect(expRes.status).toBe(200);

    const mockRes = await app.request("/mock/v1/chat/completions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: "mock-modell", messages: [{ role: "user", content: "Hallo" }] }),
    });
    expect(mockRes.status).toBe(200);
  });

  it("tag13: prüft Readiness, Rate-Limiter und Tagesbudget-Stopp", async () => {
    expect(readinessPruefen(db).code).toBe(200);
    const rl = new SlidingWindowRateLimiter(2);
    expect(rl.erlauben("ip1", 1)).toBe(true);
    expect(rl.erlauben("ip1", 2)).toBe(true);
    expect(rl.erlauben("ip1", 3)).toBe(false);

    process.env.LLM_TAGESBUDGET = "0.0";
    await expect(chatCompletion([{ role: "user", content: "Test" }])).rejects.toThrow(BudgetUeberschrittenFehler);
  });

  it("tag14: maskiert PII, behält technische Kennungen und schützt Audit-Export", () => {
    const res = piiMaskieren("Mail clara.wendt@beispielkunde.example, IBAN DE89 3704 0044 0532 0130 00, Code WP-E04");
    expect(res.bereinigt).toContain("[EMAIL]");
    expect(res.bereinigt).toContain("[IBAN]");
    expect(res.bereinigt).toContain("WP-E04");
    expect(() => complianceAuditExport(db, { email: "k@example.com", rolle: "kunde" })).toThrow();
  });
});
