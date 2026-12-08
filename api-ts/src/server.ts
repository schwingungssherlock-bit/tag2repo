/**
 * FlowDesk Hono HTTP-Server (TypeScript-Backend, Port 8000 – volle Parität mit api-py/flowdesk/main.py).
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { serve } from "@hono/node-server";
import { Hono } from "hono";
import type { Context } from "hono";
import { getCookie } from "hono/cookie";
import { cors } from "hono/cors";
import { REPO_ROOT, auditSchreiben, resetDatenbank, verbinden } from "./db.js";
import { einstellungen } from "./llm.js";
import {
  SlidingWindowRateLimiter,
  abmelden,
  anfrageTriagieren,
  anfragenFuerBenutzer,
  complianceAuditExport,
  darfZugreifen,
  externerLlmZugriffErlaubt,
  mockProxyWeiterleiten,
  piiMaskieren,
  readinessPruefen,
  serviceAgentAusfuehren,
  sitzungAnmelden,
  sitzungPruefen,
  slaBewerten,
  stoerungWebhook,
  systemStatusPruefen,
  teamBearbeiten,
  uebersichtBerechnen,
  wissenBeantworten,
  wissenChatStream,
} from "./core.js";

export const app = new Hono();
app.use("*", cors({ origin: "*", credentials: true }));

let db = verbinden();
const hasTable = db.prepare("SELECT COUNT(*) AS c FROM sqlite_master WHERE type='table' AND name='anfragen'").get() as { c: number };
if (hasTable.c === 0) {
  db.close();
  db = resetDatenbank();
}

export function setServerDatenbank(neueDb: ReturnType<typeof verbinden>): void {
  db = neueDb;
}

const rateLimiter = new SlidingWindowRateLimiter();

function externenZugriffPruefen(c: Context) {
  return externerLlmZugriffErlaubt(db, {
    host: c.req.header("host"),
    forwardedHost: c.req.header("x-forwarded-host"),
    sessionToken: getCookie(c, "flowdesk_session"),
    secretHeader: c.req.header("x-flowdesk-secret"),
  });
}

app.get("/health", (c) => {
  const cfg = einstellungen();
  return c.json({ status: "ok", backend: "typescript", modell: cfg.model, provider: cfg.provider });
});

app.get("/bereit", (c) => {
  const res = readinessPruefen(db);
  return c.json(res.body, res.code);
});

// --- Ein-Port-Brücke für das lokale Mock-LLM (Tag 04 / Tag 05 / Tag 07 über Port 8000) ---
app.get("/mock/health", async () => {
  const res = await mockProxyWeiterleiten("GET", "/health");
  return new Response(res.body, { status: res.status, headers: { "Content-Type": res.contentType } });
});

app.get("/mock/v1/health", async () => {
  const res = await mockProxyWeiterleiten("GET", "/health");
  return new Response(res.body, { status: res.status, headers: { "Content-Type": res.contentType } });
});

app.post("/mock/v1/chat/completions", async (c) => {
  const raw = await c.req.text();
  const res = await mockProxyWeiterleiten("POST", "/v1/chat/completions", raw, {
    authorization: c.req.header("authorization"),
    "content-type": c.req.header("content-type"),
  });
  const headers: Record<string, string> = { "Content-Type": res.contentType };
  if (res.retryAfter) headers["Retry-After"] = res.retryAfter;
  return new Response(res.body, { status: res.status, headers });
});

app.post("/mock/v1/embeddings", async (c) => {
  const raw = await c.req.text();
  const res = await mockProxyWeiterleiten("POST", "/v1/embeddings", raw, {
    authorization: c.req.header("authorization"),
    "content-type": c.req.header("content-type"),
  });
  return new Response(res.body, { status: res.status, headers: { "Content-Type": res.contentType } });
});

app.get("/api/uebersicht", (c) => c.json(uebersichtBerechnen(db)));
app.get("/api/status", async (c) => c.json(await systemStatusPruefen(db)));

app.get("/api/anfragen", (c) => {
  const user = sitzungPruefen(db, getCookie(c, "flowdesk_session"));
  if (user) return c.json(anfragenFuerBenutzer(db, user));
  return c.json(db.prepare("SELECT * FROM anfragen ORDER BY erstellt_am DESC").all());
});

app.post("/api/anfragen/:id/sla-bewerten", async (c) => {
  const body = await c.req.json().catch(() => ({}));
  try {
    return c.json(
      slaBewerten(
        db,
        c.req.param("id"),
        Number(body.geschaetzte_kosten_eur || 0),
        "2026-12-08",
        Boolean(body.ausserhalb_geschaeftszeit)
      )
    );
  } catch (err: any) {
    return c.json({ detail: String(err?.message || err) }, 404);
  }
});

app.post("/api/webhooks/stoerung", async (c) => {
  const raw = await c.req.text();
  try {
    const res = stoerungWebhook(db, JSON.parse(raw), {
      secretHeader: c.req.header("x-flowdesk-secret"),
      signatureHeader: c.req.header("x-flowdesk-signature"),
      rawBody: raw,
      idempotencyKey: c.req.header("x-idempotency-key"),
    });
    return c.json(res.body, res.code as 200 | 201);
  } catch (err: any) {
    if (String(err?.message).startsWith("AUTH_401")) return c.json({ detail: "Ungültiges oder fehlendes Webhook-Secret / Signatur." }, 401);
    return c.json({ detail: String(err?.message || "Ungültige Anfrage") }, 422);
  }
});

app.post("/api/anfragen/:id/triage", async (c) => {
  const guard = externenZugriffPruefen(c);
  if (!guard.erlaubt) return c.json({ detail: guard.hinweis }, 401);
  const anf = db.prepare("SELECT * FROM anfragen WHERE id = ?").get(c.req.param("id")) as Record<string, any> | undefined;
  if (!anf) return c.json({ detail: "Anfrage nicht gefunden" }, 404);
  const clean = piiMaskieren(anf.text).bereinigt;
  return c.json(await anfrageTriagieren(anf.betreff, clean));
});

app.post("/api/wissen/fragen", async (c) => {
  const guard = externenZugriffPruefen(c);
  if (!guard.erlaubt) return c.json({ detail: guard.hinweis }, 401);
  const body = await c.req.json().catch(() => ({}));
  const frage = String(body.frage || "").trim();
  if (!frage) return c.json({ detail: "Feld 'frage' darf nicht leer sein" }, 422);
  return c.json(await wissenBeantworten(db, frage));
});

app.post("/api/anfragen/:id/agent", async (c) => {
  const guard = externenZugriffPruefen(c);
  if (!guard.erlaubt) return c.json({ detail: guard.hinweis }, 401);
  try {
    return c.json(await serviceAgentAusfuehren(db, c.req.param("id")));
  } catch (err: any) {
    return c.json({ detail: String(err?.message || err) }, 404);
  }
});

app.post("/api/anfragen/:id/team", async (c) => {
  const guard = externenZugriffPruefen(c);
  if (!guard.erlaubt) return c.json({ detail: guard.hinweis }, 401);
  try {
    return c.json(await teamBearbeiten(db, c.req.param("id")));
  } catch (err: any) {
    return c.json({ detail: String(err?.message || err) }, 404);
  }
});

app.get("/api/freigaben", (c) => {
  return c.json(db.prepare("SELECT * FROM freigaben ORDER BY erstellt_am DESC").all());
});

app.post("/api/freigaben/:id/entscheiden", async (c) => {
  const user = sitzungPruefen(db, getCookie(c, "flowdesk_session"));
  if (user && !darfZugreifen(String(user.rolle), "freigaben_entscheiden")) {
    return c.json({ detail: "Nur die Rolle 'teamleitung' darf Freigaben entscheiden." }, 403);
  }
  const body = await c.req.json().catch(() => ({}));
  const statusNeu = String(body.status || "");
  if (statusNeu !== "freigegeben" && statusNeu !== "abgelehnt") {
    return c.json({ detail: "Status muss 'freigegeben' oder 'abgelehnt' sein." }, 422);
  }
  const entscheider = user ? String(user.email) : "teamleitung-demo";
  const fid = c.req.param("id");
  db.prepare("UPDATE freigaben SET status = ?, entschieden_von = ? WHERE id = ?").run(statusNeu, entscheider, fid);
  auditSchreiben(db, entscheider, `freigabe_${statusNeu}`, fid, "erfolg");
  return c.json({ id: fid, status: statusNeu, entschieden_von: entscheider });
});

app.post("/api/chat", async (c) => {
  const guard = externenZugriffPruefen(c);
  if (!guard.erlaubt) return c.json({ detail: guard.hinweis }, 401);
  const clientIp = c.req.header("x-forwarded-for")?.split(",")[0]?.trim() || "lokal";
  if (!rateLimiter.erlauben(clientIp)) {
    return c.json({ detail: "Zu viele Anfragen pro Minute – bitte kurz warten." }, 429);
  }
  const body = await c.req.json().catch(() => ({}));
  const nachrichten = Array.isArray(body.nachrichten) ? body.nachrichten : [];

  const encoder = new TextEncoder();
  const stream = new ReadableStream({
    async start(controller) {
      try {
        for await (const sseLine of wissenChatStream(db, nachrichten)) {
          controller.enqueue(encoder.encode(sseLine));
        }
      } finally {
        controller.close();
      }
    },
  });
  return new Response(stream, {
    status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8", "Cache-Control": "no-cache" },
  });
});

app.post("/api/auth/login", async (c) => {
  const body = await c.req.json().catch(() => ({}));
  const res = sitzungAnmelden(db, String(body.email || ""), String(body.passwort || ""));
  if (!res) return c.json({ detail: "Ungültige Zugangsdaten" }, 401);
  c.header("Set-Cookie", `flowdesk_session=${res.token}; HttpOnly; Path=/; SameSite=Lax`);
  return c.json(res.benutzer);
});

app.get("/api/auth/me", (c) => {
  const user = sitzungPruefen(db, getCookie(c, "flowdesk_session"));
  if (!user) return c.json({ detail: "Nicht angemeldet" }, 401);
  return c.json(user);
});

app.post("/api/auth/logout", (c) => {
  abmelden(db, getCookie(c, "flowdesk_session"));
  c.header("Set-Cookie", "flowdesk_session=; HttpOnly; Path=/; Max-Age=0; SameSite=Lax");
  return c.json({ status: "abgemeldet" });
});

app.get("/api/compliance/audit-export", (c) => {
  const user = sitzungPruefen(db, getCookie(c, "flowdesk_session"));
  if (!user) return c.json({ detail: "Anmeldung erforderlich" }, 401);
  try {
    return c.json(complianceAuditExport(db, user));
  } catch {
    return c.json({ detail: "Compliance-Export ist nur für die Rolle 'teamleitung' erlaubt." }, 403);
  }
});

// Ausgeliefertes Frontend im Staging-Container (Tag 13)
const WEB_DIST = path.join(REPO_ROOT, "web", "dist");
const MIME_TYPEN: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".ico": "image/x-icon",
};

app.get("*", (c) => {
  if (!fs.existsSync(WEB_DIST)) return c.json({ detail: "Nicht gefunden" }, 404);
  const reqPath = c.req.path === "/" ? "index.html" : c.req.path.replace(/^\/+/, "");
  const sichererPfad = path.resolve(WEB_DIST, reqPath);
  if (!sichererPfad.startsWith(WEB_DIST)) return c.json({ detail: "Unzulässiger Pfad" }, 400);
  const ziel = fs.existsSync(sichererPfad) && fs.statSync(sichererPfad).isFile() ? sichererPfad : path.join(WEB_DIST, "index.html");
  if (!fs.existsSync(ziel)) return c.json({ detail: "Nicht gefunden" }, 404);
  const ext = path.extname(ziel).toLowerCase();
  return new Response(fs.readFileSync(ziel), {
    status: 200,
    headers: { "Content-Type": MIME_TYPEN[ext] || "application/octet-stream" },
  });
});

const entryPfad = process.argv[1] ? path.resolve(process.argv[1]) : "";
if (entryPfad === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT || 8000);
  console.log(`FlowDesk TypeScript-Backend startet auf http://0.0.0.0:${port}`);
  serve({ fetch: app.fetch, port, hostname: "0.0.0.0" });
}
