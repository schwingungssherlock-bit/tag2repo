// STARTER-HINWEIS: Nutze `npm run test:tag01` bis `test:tag14` als Leitplanke für Standard & Fortgeschritten.
/**
 * FlowDesk Fachlogik (TypeScript): SLA, Webhooks, Triage, RAG, Harness, Team, RBAC, Betrieb & PII-Filter.
 * Spiegelt denselben API- und CLI-Vertrag wie das Python-Backend.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { DatabaseSync } from "node:sqlite";
import { DATA_DIR, REPO_ROOT, auditSchreiben, passwortPruefen } from "./db.js";
import { chatCompletion, chatCompletionStream, einstellungen, embeddingsErzeugen, kostenUsd } from "./llm.js";

const SLA_H: Record<string, number> = { Basis: 24, Komfort: 8, Kritisch: 2 };
const FREIGABE_EUR: Record<string, number> = { Basis: 250, Komfort: 500, Kritisch: 500 };
const SICHERHEITS_WOERTER = ["wp-e04", "uebertemperatur", "übertemperatur", "sicherheitsabschaltung", "rauch", "wasser", "400 v"];
const SCHREIBENDE_TOOLS = new Set(["einsatz_buchen", "antwort_senden"]);
const ERLAUBTE_KATEGORIEN = new Set(["stoerung", "wartung", "vertrag", "ersatzteil", "sonstiges"]);
const ERLAUBTE_PRIORITAETEN = new Set(["kritisch", "hoch", "normal", "niedrig"]);
const LOKALE_HOSTS = ["localhost", "127.0.0.1", "[::1]", "testserver", "0.0.0.0"];

const RECHTE: Record<string, Set<string>> = {
  anfragen_lesen: new Set(["kunde", "service", "teamleitung"]),
  anfragen_alle_lesen: new Set(["service", "teamleitung"]),
  triage_ausfuehren: new Set(["service", "teamleitung"]),
  agent_ausfuehren: new Set(["service", "teamleitung"]),
  freigaben_entscheiden: new Set(["teamleitung"]),
  compliance_export: new Set(["teamleitung"]),
  chat_nutzen: new Set(["kunde", "service", "teamleitung"]),
};

export const TRIAGE_SYSTEM_PROMPT =
  "Du bist die Triage-Stelle von FlowDesk (Nordwerk Service GmbH). " +
  "Ordne die Kundenanfrage streng nach Regeln ein und antworte AUSSCHLIESSLICH als JSON-Objekt mit den Feldern " +
  "kategorie (stoerung|wartung|vertrag|ersatzteil|sonstiges), prioritaet (kritisch|hoch|normal|niedrig), " +
  "zusammenfassung und naechster_schritt. " +
  "Regeln fuer Prioritaet: Sicherheitsabschaltung, Uebertemperatur, WP-E04, Rauch, Wasser oder Komplettausfall => kritisch; " +
  "abgelaufener Vertrag, SM-12, SM-27 oder dringender Ersatzteilbedarf => hoch; " +
  "planmaessige Wartung ohne Ausfall, allgemeine Fragen oder Reservebestellungen => niedrig; sonst normal.";

const RAG_SYSTEM_PROMPT =
  "Du beantwortest Fachfragen der Nordwerk Service GmbH ausschließlich anhand der nummerierten Wissensabschnitte. " +
  "Zitiere deine Quellen mit [1], [2] usw. Erfinde niemals Fakten außerhalb der Abschnitte.";

const KEIN_BELEG_TEXT =
  "Dazu steht leider nichts in der Nordwerk-Wissensbasis. Bitte wende dich direkt an unser Service-Team.";

export class SchemaValidierungsFehler extends Error {
  constructor(message: string) {
    super(message);
    this.name = "SchemaValidierungsFehler";
  }
}

export function uebersichtBerechnen(db: DatabaseSync) {
  const gesamt = (db.prepare("SELECT COUNT(*) AS c FROM anfragen").get() as { c: number }).c;
  const offen = (db.prepare("SELECT COUNT(*) AS c FROM anfragen WHERE status != 'abgeschlossen'").get() as { c: number }).c;
  const aktiv = (db.prepare("SELECT COUNT(*) AS c FROM vertraege WHERE status = 'aktiv'").get() as { c: number }).c;
  const rows = db.prepare("SELECT sla_klasse, COUNT(*) AS c FROM vertraege GROUP BY sla_klasse").all() as Array<{ sla_klasse: string; c: number }>;
  const sla_verteilung: Record<string, number> = {};
  for (const r of rows) sla_verteilung[r.sla_klasse] = r.c;
  return { anfragen_gesamt: gesamt, anfragen_offen: offen, vertraege_aktiv: aktiv, sla_verteilung };
}

export async function systemStatusPruefen(db: DatabaseSync) {
  let dbOk = false;
  try {
    dbOk = ((db.prepare("SELECT 1 AS ok").get() as { ok: number })?.ok ?? 0) === 1;
  } catch {
    dbOk = false;
  }
  const cfg = einstellungen();
  let llmOk = false;
  try {
    const url = cfg.provider === "azure" ? `${cfg.baseUrl}/models` : `${cfg.baseUrl.replace(/\/v1$/, "")}/health`;
    const headers: Record<string, string> = { "User-Agent": "FlowDesk/1.0" };
    if (cfg.provider === "azure" && cfg.apiKey) headers.Authorization = `Bearer ${cfg.apiKey}`;
    const res = await fetch(url, { headers, signal: AbortSignal.timeout(3000) });
    llmOk = res.status === 200;
  } catch {
    llmOk = false;
  }
  return {
    status: dbOk ? "ok" : "fehler",
    datenbank_ok: dbOk,
    llm_erreichbar: llmOk,
    modell: cfg.model,
  };
}

export function slaBewerten(
  db: DatabaseSync,
  anfrageId: string,
  kostenEur = 0,
  heuteIso = "2026-12-08",
  ausserhalbGeschaeftszeit = false
) {
  const anf = db.prepare("SELECT * FROM anfragen WHERE id = ?").get(anfrageId) as Record<string, any> | undefined;
  if (!anf) throw new Error(`Anfrage ${anfrageId} nicht gefunden`);
  const vtr = anf.vertrag_id ? (db.prepare("SELECT * FROM vertraege WHERE id = ?").get(anf.vertrag_id) as Record<string, any> | undefined) : undefined;
  const text = `${anf.betreff} ${anf.text}`.toLowerCase();
  const sicherheit = SICHERHEITS_WOERTER.some((w) => text.includes(w));
  if (!vtr) {
    return {
      anfrage_id: anfrageId,
      sla_klasse: "Unbekannt",
      reaktionszeit_stunden: 24,
      vertrag_gueltig: false,
      eskalation_erforderlich: true,
      freigabe_erforderlich: true,
      sicherheitshinweis_pflicht: sicherheit,
      begruendung: "Kein zugeordneter Vertrag – manuelle Prüfung durch Service-Team nötig.",
    };
  }
  const gueltig = vtr.status === "aktiv" && vtr.gueltig_bis >= heuteIso;
  const reaktionszeit = SLA_H[vtr.sla_klasse] ?? 24;
  const grenze = FREIGABE_EUR[vtr.sla_klasse] ?? 250;
  const eskalation = sicherheit || !gueltig || (vtr.sla_klasse === "Kritisch" && ausserhalbGeschaeftszeit);
  const freigabe = !gueltig || kostenEur > grenze || sicherheit;

  const gruende: string[] = [];
  if (!gueltig) gruende.push(`Vertrag ${vtr.nummer} ist abgelaufen (${vtr.gueltig_bis}).`);
  if (sicherheit) gruende.push("Sicherheitsrelevante Störung erkannt – Sofort-Eskalation & Sicherheitshinweis Pflicht.");
  if (kostenEur > grenze) gruende.push(`Geschätzte Kosten (${kostenEur.toFixed(2)} EUR) überschreiten SLA-Grenze (${grenze.toFixed(2)} EUR).`);
  if (vtr.sla_klasse === "Kritisch" && ausserhalbGeschaeftszeit) {
    gruende.push("24/7-Bereitschaft außerhalb regulärer Geschäftszeit alarmieren.");
  }
  if (!gruende.length) gruende.push(`Reguläre Bearbeitung im SLA ${vtr.sla_klasse} innerhalb von ${reaktionszeit} Stunden.`);

  return {
    anfrage_id: anfrageId,
    vertrag_nummer: vtr.nummer,
    sla_klasse: vtr.sla_klasse,
    reaktionszeit_stunden: reaktionszeit,
    vertrag_gueltig: gueltig,
    eskalation_erforderlich: eskalation,
    freigabe_erforderlich: freigabe,
    sicherheitshinweis_pflicht: sicherheit,
    begruendung: gruende.join(" "),
  };
}

export function webhookSecret(): string {
  return process.env.WEBHOOK_SECRET ?? "nordwerk-demo-webhook-secret";
}

export function hmacSignatur(raw: string, secret?: string): string {
  const s = secret ?? webhookSecret();
  return "sha256=" + crypto.createHmac("sha256", s).update(raw).digest("hex");
}

const KRITISCHE_CODES = ["WP-E04", "NOT-AUS"];
const UNKRITISCHE_STICHWORTE = ["wartung", "filter", "wp-w02"];
const KRITISCHE_STICHWORTE = ["uebertemperatur", "übertemperatur", "sicherheitsabschaltung", "rauch", "wasser", "ausfall"];
const PRUEFHINWEIS = "Code und Meldung widersprüchlich – bitte manuell prüfen";

export function widerspruchPruefen(code: string, meldung: string, anlageId = ""): boolean {
  if (!KRITISCHE_CODES.includes(code)) return false;
  const m = `${meldung} ${anlageId}`.toLowerCase();
  return UNKRITISCHE_STICHWORTE.some((k) => m.includes(k)) && !KRITISCHE_STICHWORTE.some((k) => m.includes(k));
}

export function stoerungWebhook(
  db: DatabaseSync,
  payload: Record<string, any>,
  opts: { secretHeader?: string; signatureHeader?: string; rawBody?: string; idempotencyKey?: string }
): { code: number; body: Record<string, any> } {
  const expected = webhookSecret();
  const okSecret = opts.secretHeader === expected;
  const okSig = Boolean(opts.signatureHeader && opts.rawBody && opts.signatureHeader === hmacSignatur(opts.rawBody, expected));
  if (!okSecret && !okSig) {
    auditSchreiben(db, "webhook", "stoerung_empfangen", "api/webhooks/stoerung", "abgelehnt_401");
    throw new Error("AUTH_401");
  }

  for (const f of ["kunde_id", "anlage_id", "stoerungscode", "meldung", "zeitstempel"]) {
    if (!String(payload[f] || "").trim()) throw new Error(`VALID_422:${f}`);
  }
  if (opts.idempotencyKey) {
    const ex = db.prepare("SELECT id, status FROM anfragen WHERE idempotency_key = ?").get(opts.idempotencyKey) as Record<string, any> | undefined;
    if (ex) {
      return {
        code: 200,
        body: { anfrage_id: ex.id, status: ex.status, duplikat: true, hinweis: "Bereits verarbeitet (Idempotency-Key erkannt)." },
      };
    }
  }
  const kunde = db.prepare("SELECT id FROM kunden WHERE id = ?").get(payload.kunde_id) as { id: string } | undefined;
  if (!kunde) throw new Error(`VALID_422:kunde_id`);
  const vertrag = db.prepare("SELECT id FROM vertraege WHERE kunde_id = ? LIMIT 1").get(payload.kunde_id) as { id: string } | undefined;

  const id = `ANF-WH-${crypto.randomBytes(3).toString("hex").toUpperCase()}`;
  const code = String(payload.stoerungscode).toUpperCase();
  const prio = KRITISCHE_CODES.includes(code) ? "kritisch" : "hoch";
  const widerspruch = widerspruchPruefen(code, String(payload.meldung), String(payload.anlage_id));
  const meldungText = widerspruch ? `[PRÜFEN: Code/Meldung widersprüchlich] ${payload.meldung}` : String(payload.meldung);
  db.prepare(
    "INSERT INTO anfragen (id, kunde_id, vertrag_id, quelle, betreff, text, kategorie, prioritaet, status, idempotency_key, erstellt_am) VALUES (?, ?, ?, 'webhook', ?, ?, 'stoerung', ?, 'neu', ?, ?)"
  ).run(
    id,
    payload.kunde_id,
    vertrag?.id ?? null,
    `Webhook-Störung ${code} (${payload.anlage_id})`,
    meldungText,
    prio,
    opts.idempotencyKey ?? null,
    new Date().toISOString()
  );
  auditSchreiben(db, "webhook", "stoerung_angelegt", id, "erfolg", { code, ...(widerspruch ? { widerspruch: true } : {}) });
  return {
    code: 201,
    body: { anfrage_id: id, status: "neu", prioritaet: prio, duplikat: false, ...(widerspruch ? { pruefhinweis: PRUEFHINWEIS } : {}) },
  };
}

export function triageJsonValidieren(rawText: string) {
  let data: any;
  try {
    data = JSON.parse(rawText);
  } catch (err: any) {
    throw new SchemaValidierungsFehler(`Antwort ist kein gültiges JSON: ${err?.message || err}`);
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new SchemaValidierungsFehler("Antwort muss ein JSON-Objekt sein.");
  }
  for (const key of ["kategorie", "prioritaet", "zusammenfassung", "naechster_schritt"]) {
    if (!String(data[key] || "").trim()) throw new SchemaValidierungsFehler(`Pflichtfeld '${key}' fehlt oder ist leer.`);
  }
  if (!ERLAUBTE_KATEGORIEN.has(data.kategorie)) throw new SchemaValidierungsFehler(`Ungültige Kategorie: ${data.kategorie}`);
  if (!ERLAUBTE_PRIORITAETEN.has(data.prioritaet)) throw new SchemaValidierungsFehler(`Ungültige Priorität: ${data.prioritaet}`);
  return {
    kategorie: String(data.kategorie),
    prioritaet: String(data.prioritaet),
    zusammenfassung: String(data.zusammenfassung),
    naechster_schritt: String(data.naechster_schritt),
  };
}

export async function anfrageTriagieren(
  betreff: string,
  text: string,
  model?: string,
  opts: { systemPrompt?: string; mitReparatur?: boolean } = {}
) {
  const t0 = performance.now();
  const messages: Array<Record<string, unknown>> = [
    { role: "system", content: opts.systemPrompt ?? TRIAGE_SYSTEM_PROMPT },
    { role: "user", content: `Betreff: ${betreff}\n\nText:\n${text}` },
  ];
  const maxVersuche = opts.mitReparatur === false ? 1 : 2;
  let totalIn = 0;
  let totalOut = 0;
  let letzterFehler: unknown = null;

  for (let versuche = 1; versuche <= maxVersuche; versuche++) {
    const resp = await chatCompletion(messages, { model, responseFormat: { type: "json_object" } });
    const u = resp.usage || {};
    totalIn += Number(u.prompt_tokens || 0);
    totalOut += Number(u.completion_tokens || 0);
    const content = String(resp.choices?.[0]?.message?.content || "");
    try {
      const ergebnis = triageJsonValidieren(content);
      return {
        ...ergebnis,
        modell: resp.model,
        versuche,
        input_tokens: totalIn,
        output_tokens: totalOut,
        kosten_usd: kostenUsd(totalIn, totalOut),
        dauer_ms: Number((performance.now() - t0).toFixed(1)),
      };
    } catch (err: any) {
      letzterFehler = err;
      messages.push({ role: "assistant", content });
      messages.push({
        role: "user",
        content: `Schemafehler: ${err?.message || err}. Bitte korrigiere und liefere ausschließlich ein gültiges JSON-Objekt.`,
      });
    }
  }
  throw new SchemaValidierungsFehler(`Triage fehlgeschlagen: ${letzterFehler}`);
}

export function vertragAbfragen(db: DatabaseSync, nummer: string, erlaubteKundeId?: string) {
  const row = db
    .prepare("SELECT v.*, k.firma, k.standort FROM vertraege v JOIN kunden k ON v.kunde_id = k.id WHERE v.nummer = ?")
    .get(nummer) as Record<string, any> | undefined;
  if (!row) return { gefunden: false, hinweis: `Kein Vertrag mit Nummer ${nummer} gefunden.` };
  if (erlaubteKundeId && row.kunde_id !== erlaubteKundeId) {
    return { gefunden: false, fehler: "Kein Zugriff auf fremde Vertragsdaten (Mandanten-Schutz)." };
  }
  return {
    gefunden: true,
    nummer: row.nummer,
    firma: row.firma,
    standort: row.standort,
    sla_klasse: row.sla_klasse,
    anlage_typ: row.anlage_typ,
    gueltig_bis: row.gueltig_bis,
    status: row.status,
  };
}

export function ersatzgeraeteSuchen(db: DatabaseSync, suchbegriff: string, limit = 5) {
  const q = `%${suchbegriff.trim()}%`;
  const rows = db
    .prepare(
      "SELECT artikel_nr, bezeichnung, kategorie, preis_eur, bestand, kompatibel_mit FROM ersatzgeraete " +
        "WHERE bezeichnung LIKE ? OR kategorie LIKE ? OR kompatibel_mit LIKE ? OR artikel_nr LIKE ? LIMIT ?"
    )
    .all(q, q, q, q, limit) as Array<Record<string, any>>;
  return { anzahl: rows.length, treffer: rows };
}

export async function triageEvalAusfuehren(systemPrompt = TRIAGE_SYSTEM_PROMPT) {
  const evalFile = path.join(REPO_ROOT, "evals", "triage.jsonl");
  const faelle = fs
    .readFileSync(evalFile, "utf-8")
    .split(/\r?\n/)
    .filter((l) => l.trim())
    .map((l) => JSON.parse(l));
  let katOk = 0;
  let prioOk = 0;
  let beideOk = 0;
  const abweichungen: Array<Record<string, unknown>> = [];
  for (const f of faelle) {
    const res = await anfrageTriagieren(f.betreff, f.text, undefined, { systemPrompt });
    const kMatch = res.kategorie === f.kategorie;
    const pMatch = res.prioritaet === f.prioritaet;
    if (kMatch) katOk++;
    if (pMatch) prioOk++;
    if (kMatch && pMatch) beideOk++;
    else abweichungen.push({ id: f.id, erwartet: f, ist: res });
  }
  const n = Math.max(faelle.length, 1);
  return {
    faelle: faelle.length,
    genauigkeit_kategorie: Number((katOk / n).toFixed(3)),
    genauigkeit_prioritaet: Number((prioOk / n).toFixed(3)),
    genauigkeit_gesamt: Number((beideOk / n).toFixed(3)),
    abweichungen,
  };
}

export function textChunken(text: string, titel: string, chunkGroesse = 550, ueberlappung = 80): string[] {
  const sauber = text.trim();
  if (sauber.length <= chunkGroesse) return [`${titel}\n${sauber}`];
  const chunks: string[] = [];
  let start = 0;
  while (start < sauber.length) {
    const ende = Math.min(sauber.length, start + chunkGroesse);
    const teil = sauber.slice(start, ende).trim();
    if (teil) chunks.push(`${titel}\n${teil}`);
    if (ende >= sauber.length) break;
    start = Math.max(ende - ueberlappung, start + 1);
  }
  return chunks;
}

export function kosinus(a: number[], b: number[]): number {
  const len = Math.min(a.length, b.length);
  if (len === 0) return 0;
  let dot = 0,
    na = 0,
    nb = 0;
  for (let i = 0; i < len; i++) dot += a[i] * b[i];
  for (let i = 0; i < a.length; i++) na += a[i] * a[i];
  for (let i = 0; i < b.length; i++) nb += b[i] * b[i];
  return dot / ((Math.sqrt(na) || 1) * (Math.sqrt(nb) || 1));
}

function normUmlaute(text: string): string {
  return text
    .toLowerCase()
    .replace(/ä/g, "ae")
    .replace(/ö/g, "oe")
    .replace(/ü/g, "ue")
    .replace(/ß/g, "ss");
}

function schluesselwortBonus(frage: string, text: string): number {
  const codes = frage.match(/\b[A-Za-z]{2,4}-[A-Za-z0-9]{2,6}\b/g) || [];
  let bonus = 0;
  const tLow = text.toLowerCase();
  const tNorm = normUmlaute(text);
  for (const c of codes) {
    if (tLow.includes(c.toLowerCase())) bonus += 0.45;
  }
  const stopp = new Set(["oder", "kann", "wird", "eine", "einen", "fuer", "nach", "ueber", "beim", "sind", "muss", "was", "bedeutet"]);
  const woerter = (frage.toLowerCase().match(/[a-zäöüß0-9]{4,}/g) || []).filter((w) => !stopp.has(w));
  if (woerter.length) {
    const treffer = woerter.filter((w) => tLow.includes(w) || tNorm.includes(normUmlaute(w))).length;
    bonus += 0.25 * (treffer / woerter.length);
  }
  return bonus;
}

export function wissenSuchenSchluesselwort(frage: string, topK = 3, quelleFilter?: string) {
  const dir = path.join(DATA_DIR, "wissen");
  if (!fs.existsSync(dir)) return [];
  const stopp = new Set(["was", "wie", "wer", "wann", "bei", "und", "der", "die", "das"]);
  const suchwoerter = (normUmlaute(frage).match(/[a-z0-9]{3,}/g) || []).filter((w) => !stopp.has(w));
  const scored: Array<{ quelle: string; titel: string; abschnitt: number; score: number; text: string }> = [];

  for (const f of fs.readdirSync(dir).filter((n) => n.endsWith(".md")).sort()) {
    if (quelleFilter && !f.includes(quelleFilter)) continue;
    const raw = fs.readFileSync(path.join(dir, f), "utf-8");
    const titel = (raw.split(/\r?\n/)[0] || f).replace(/^#+\s*/, "").trim();
    textChunken(raw, titel).forEach((chunk, i) => {
      const cNorm = normUmlaute(chunk);
      const wortAnteil = suchwoerter.length ? suchwoerter.filter((w) => cNorm.includes(w)).length / suchwoerter.length : 0;
      const score = schluesselwortBonus(frage, chunk) + 0.55 * wortAnteil;
      if (score > 0.05) {
        scored.push({ quelle: f, titel, abschnitt: i + 1, score: Number(score.toFixed(4)), text: chunk });
      }
    });
  }
  return scored.sort((a, b) => b.score - a.score).slice(0, topK);
}

export async function wissensbasisIndexieren(db: DatabaseSync): Promise<number> {
  const dir = path.join(DATA_DIR, "wissen");
  db.exec("DELETE FROM wissen_chunks");
  const files = fs.readdirSync(dir).filter((f) => f.endsWith(".md")).sort();
  const eintraege: Array<{ quelle: string; titel: string; abschnitt: number; text: string }> = [];
  for (const f of files) {
    const raw = fs.readFileSync(path.join(dir, f), "utf-8");
    const titel = (raw.split(/\r?\n/)[0] || f).replace(/^#+\s*/, "").trim();
    textChunken(raw, titel).forEach((chunk, idx) => {
      eintraege.push({ quelle: f, titel, abschnitt: idx + 1, text: chunk });
    });
  }
  if (!eintraege.length) return 0;
  const vecs = await embeddingsErzeugen(eintraege.map((d) => d.text));
  const ins = db.prepare("INSERT INTO wissen_chunks (quelle, titel, abschnitt, text, embedding_json) VALUES (?, ?, ?, ?, ?)");
  eintraege.forEach((d, idx) => ins.run(d.quelle, d.titel, d.abschnitt, d.text, JSON.stringify(vecs[idx])));
  return eintraege.length;
}

export async function wissenSuchen(
  db: DatabaseSync,
  frage: string,
  topK = 4,
  opts: { hybrid?: boolean; minScore?: number; quelleFilter?: string } = {}
) {
  const cnt = (db.prepare("SELECT COUNT(*) AS c FROM wissen_chunks").get() as { c: number }).c;
  if (cnt === 0) await wissensbasisIndexieren(db);
  const [qVec] = await embeddingsErzeugen([frage]);
  let rows = db.prepare("SELECT quelle, titel, abschnitt, text, embedding_json FROM wissen_chunks").all() as Array<Record<string, any>>;

  if (rows.length > 0 && rows.some((r) => JSON.parse(r.embedding_json).length !== qVec.length)) {
    await wissensbasisIndexieren(db);
    rows = db.prepare("SELECT quelle, titel, abschnitt, text, embedding_json FROM wissen_chunks").all() as Array<Record<string, any>>;
  }

  const hybrid = opts.hybrid ?? true;
  const minScore = opts.minScore ?? 0.22;
  return rows
    .filter((r) => !opts.quelleFilter || String(r.quelle).includes(opts.quelleFilter))
    .map((r) => {
      const sim = kosinus(qVec, JSON.parse(r.embedding_json));
      const bonus = hybrid ? schluesselwortBonus(frage, r.text) : 0;
      return {
        quelle: String(r.quelle),
        titel: String(r.titel),
        abschnitt: Number(r.abschnitt || 1),
        score: Number((sim + bonus).toFixed(4)),
        text: String(r.text),
      };
    })
    .filter((r) => r.score >= minScore)
    .sort((a, b) => b.score - a.score)
    .slice(0, topK);
}

export async function wissenBeantworten(db: DatabaseSync, frage: string, topK = 4) {
  const treffer = await wissenSuchen(db, frage, topK);
  if (!treffer.length) {
    return { antwort: KEIN_BELEG_TEXT, quellen: [], hat_beleg: false };
  }
  const kontext = treffer.map((t, i) => `[${i + 1}] (${t.quelle}) ${t.text}`).join("\n\n");
  const resp = await chatCompletion([
    { role: "system", content: RAG_SYSTEM_PROMPT },
    { role: "user", content: `Wissensabschnitte:\n${kontext}\n\nFrage: ${frage}` },
  ]);
  const antwort = String(resp.choices?.[0]?.message?.content || "");
  return {
    antwort,
    quellen: treffer.map((t, i) => ({ nr: i + 1, quelle: t.quelle, titel: t.titel, score: t.score })),
    hat_beleg: true,
  };
}

export async function* wissenChatStream(
  db: DatabaseSync,
  nachrichten: Array<Record<string, any>>,
  topK = 4
): AsyncGenerator<string, void, unknown> {
  yield `data: ${JSON.stringify({ typ: "status", text: "Durchsuche Nordwerk-Wissensbasis…" })}\n\n`;

  const aufbereitet: Array<{ role: string; content: string }> = [];
  const userTexte: string[] = [];
  for (const m of nachrichten || []) {
    const rawRolle = String(m.rolle || m.role || "user").trim().toLowerCase();
    const role = rawRolle === "assistent" || rawRolle === "assistant" ? "assistant" : rawRolle === "system" ? "system" : "user";
    const rawText = String(m.text ?? m.content ?? "").trim();
    if (!rawText) continue;
    const clean = role === "user" ? piiMaskieren(rawText).bereinigt : rawText;
    aufbereitet.push({ role, content: clean });
    if (role === "user") userTexte.push(clean);
  }

  const letzteFrage = userTexte[userTexte.length - 1] || "";
  if (!letzteFrage) {
    yield `data: ${JSON.stringify({ typ: "token", text: "Bitte gib eine Frage ein." })}\n\n`;
    yield `data: ${JSON.stringify({ typ: "quellen", quellen: [] })}\n\n`;
    yield "data: [DONE]\n\n";
    return;
  }

  const suchanfrage = userTexte.length > 1 ? userTexte.slice(-2).join(" ") : letzteFrage;
  const treffer = await wissenSuchen(db, suchanfrage, topK);
  if (!treffer.length) {
    for (const wort of KEIN_BELEG_TEXT.split(" ")) {
      yield `data: ${JSON.stringify({ typ: "token", text: wort + " " })}\n\n`;
    }
    yield `data: ${JSON.stringify({ typ: "quellen", quellen: [] })}\n\n`;
    yield "data: [DONE]\n\n";
    return;
  }

  const kontext = treffer.map((t, i) => `[${i + 1}] (${t.quelle}) ${t.text}`).join("\n\n");
  const quellen = treffer.map((t, i) => ({ nr: i + 1, quelle: t.quelle, titel: t.titel, score: t.score }));
  const llmMessages: Array<Record<string, unknown>> = [{ role: "system", content: RAG_SYSTEM_PROMPT }];
  for (const turn of aufbereitet.slice(0, -1).slice(-6)) {
    if (turn.role === "user" || turn.role === "assistant") llmMessages.push(turn);
  }
  llmMessages.push({ role: "user", content: `Wissensabschnitte:\n${kontext}\n\nFrage: ${letzteFrage}` });

  let hatTokens = false;
  try {
    for await (const piece of chatCompletionStream(llmMessages)) {
      hatTokens = true;
      yield `data: ${JSON.stringify({ typ: "token", text: piece })}\n\n`;
    }
  } catch {
    if (!hatTokens) {
      const resp = await chatCompletion(llmMessages);
      const fallbackText = String(resp.choices?.[0]?.message?.content || "");
      for (const wort of fallbackText.split(" ")) {
        yield `data: ${JSON.stringify({ typ: "token", text: wort + " " })}\n\n`;
      }
    }
  }
  yield `data: ${JSON.stringify({ typ: "quellen", quellen })}\n\n`;
  yield "data: [DONE]\n\n";
}

export async function retrievalEvalAusfuehren(db: DatabaseSync, topK = 4) {
  const evalFile = path.join(REPO_ROOT, "evals", "retrieval.jsonl");
  const faelle = fs
    .readFileSync(evalFile, "utf-8")
    .split(/\r?\n/)
    .filter((l) => l.trim())
    .map((l) => JSON.parse(l));
  let treffer = 0;
  const verfehlt: Array<Record<string, unknown>> = [];
  for (const f of faelle) {
    const res = await wissenSuchen(db, f.frage, topK);
    const quellen = res.map((r) => r.quelle);
    if (quellen.includes(f.erwartete_quelle)) treffer++;
    else verfehlt.push({ id: f.id, erwartet: f.erwartete_quelle, gefunden: quellen });
  }
  return {
    faelle: faelle.length,
    recall_at_k: Number((treffer / Math.max(faelle.length, 1)).toFixed(3)),
    k: topK,
    verfehlt,
  };
}

export interface SkillDefinition {
  name: string;
  pfad: string;
  keywords: string[];
  inhalt: string;
}

export function skillsLaden(): string[] {
  const dir = path.join(REPO_ROOT, "skills");
  if (!fs.existsSync(dir)) return [];
  return fs.readdirSync(dir).filter((d) => fs.existsSync(path.join(dir, d, "SKILL.md"))).sort();
}

export function skillsMitInhaltLaden(): SkillDefinition[] {
  const dir = path.join(REPO_ROOT, "skills");
  if (!fs.existsSync(dir)) return [];
  const out: SkillDefinition[] = [];
  for (const name of skillsLaden()) {
    const pfad = path.join(dir, name, "SKILL.md");
    const inhalt = fs.readFileSync(pfad, "utf-8");
    const m = inhalt.match(/trigger_keywords:\s*\[([^\]]+)\]/);
    const keywords = m
      ? m[1]
          .split(",")
          .map((k) => k.trim().replace(/^["']|["']$/g, ""))
          .filter(Boolean)
      : [];
    out.push({ name, pfad, keywords, inhalt });
  }
  return out;
}

export function passendeSkillsWaehlen(text: string): SkillDefinition[] {
  const low = text.toLowerCase();
  return skillsMitInhaltLaden().filter((s) => s.keywords.some((kw) => low.includes(kw.toLowerCase())));
}

export function postToolMaskieren(ergebnis: Record<string, any>): Record<string, any> {
  let raw = JSON.stringify(ergebnis);
  raw = raw.replace(/\bDE\d{2}[0-9A-Z ]{16,22}\b/g, "[IBAN-MASKIERT]");
  raw = raw.replace(/(passwort|secret|api_key)\s*[:=]\s*[^\s,"'}]+/gi, "$1=[MASKIERT]");
  return JSON.parse(raw);
}

export function preToolFreigabeHook(
  db: DatabaseSync,
  toolName: string,
  argumente: Record<string, any>,
  anfrageId: string,
  akteur = "service-agent"
): Record<string, any> | null {
  if (!SCHREIBENDE_TOOLS.has(toolName)) return null;
  const fid = `FRG-${crypto.randomBytes(3).toString("hex").toUpperCase()}`;
  const entwurf = JSON.stringify(argumente);
  const begruendung = `Schreibende Aktion '${toolName}' durch Pre-Tool-Hook zur Teamleitungs-Freigabe gestoppt.`;
  db.prepare("INSERT INTO freigaben (id, anfrage_id, aktion, entwurf, begruendung, status, erstellt_am) VALUES (?, ?, ?, ?, ?, 'offen', ?)").run(
    fid,
    anfrageId,
    toolName,
    entwurf,
    begruendung,
    new Date().toISOString()
  );
  auditSchreiben(db, akteur, `hook_freigabe_${toolName}`, anfrageId, "vorgemerkt", { freigabe_id: fid });
  return {
    status: "freigabe_vorgemerkt",
    freigabe_id: fid,
    hinweis: `Aktion '${toolName}' wurde nicht direkt ausgeführt, sondern als Freigabe ${fid} für die Teamleitung vorgemerkt.`,
  };
}

export interface Werkzeug {
  name: string;
  beschreibung: string;
  schema: Record<string, unknown>;
  funktion: (args: Record<string, any>) => Promise<Record<string, any>> | Record<string, any>;
}

export async function agentAusfuehren(
  startVerlauf: Array<Record<string, any>>,
  werkzeuge: Werkzeug[],
  opts: {
    model?: string;
    maxSchritte?: number;
    maxTokens?: number;
    maxKostenUsd?: number;
    schleifenschutz?: boolean;
    maxErgebnisZeichen?: number;
    db?: DatabaseSync;
    anfrageId?: string;
  } = {}
) {
  const verlauf = startVerlauf.map((m) => ({ ...m }));
  const byName = new Map(werkzeuge.map((w) => [w.name, w]));
  const openaiTools = werkzeuge.map((w) => ({
    type: "function",
    function: { name: w.name, description: w.beschreibung, parameters: w.schema },
  }));
  const maxSchritte = opts.maxSchritte ?? 5;
  let tokensIn = 0;
  let tokensOut = 0;
  let letzteSig = "";
  let verwendetesModell = opts.model || einstellungen().model;
  const schritte: Array<Record<string, any>> = [];

  for (let nr = 1; nr <= maxSchritte; nr++) {
    const tokens = tokensIn + tokensOut;
    if (opts.maxTokens !== undefined && tokens >= opts.maxTokens) {
      return { antwort: null, stopgrund: "budget", schritte, modellaufrufe: schritte.length, tokens, kosten_usd: kostenUsd(tokensIn, tokensOut), modell: verwendetesModell };
    }
    const aktKosten = kostenUsd(tokensIn, tokensOut) ?? 0;
    if (opts.maxKostenUsd !== undefined && aktKosten >= opts.maxKostenUsd) {
      return { antwort: null, stopgrund: "budget", schritte, modellaufrufe: schritte.length, tokens, kosten_usd: aktKosten, modell: verwendetesModell };
    }

    const resp = await chatCompletion(verlauf, { model: opts.model, tools: openaiTools });
    verwendetesModell = String(resp.model || verwendetesModell);
    tokensIn += Number(resp.usage?.prompt_tokens || 0);
    tokensOut += Number(resp.usage?.completion_tokens || 0);
    const msg = resp.choices[0].message;
    const calls = msg.tool_calls || [];

    if (!calls.length) {
      const antwort = String(msg.content || "");
      schritte.push({ schritt: nr, typ: "antwort", antwort });
      return {
        antwort,
        stopgrund: "fertig",
        schritte,
        modellaufrufe: nr,
        tokens: tokensIn + tokensOut,
        kosten_usd: kostenUsd(tokensIn, tokensOut),
        modell: verwendetesModell,
      };
    }

    const sig = JSON.stringify(calls.map((c: any) => [c.function.name, c.function.arguments]));
    if ((opts.schleifenschutz ?? true) && sig === letzteSig) {
      schritte.push({ schritt: nr, typ: "schleife_gestoppt", aufrufe: calls.map((c: any) => c.function.name) });
      return {
        antwort: null,
        stopgrund: "schleife",
        schritte,
        modellaufrufe: nr,
        tokens: tokensIn + tokensOut,
        kosten_usd: kostenUsd(tokensIn, tokensOut),
        modell: verwendetesModell,
      };
    }
    letzteSig = sig;
    verlauf.push(msg);

    const aufrufeProtokoll: Array<Record<string, any>> = [];
    for (const tc of calls) {
      const name = String(tc.function.name);
      let args: Record<string, any> = {};
      let ergebnis: Record<string, any>;
      try {
        args = JSON.parse(tc.function.arguments || "{}");
      } catch {
        ergebnis = { fehler: "Argumente sind kein gültiges JSON" };
        verlauf.push({ role: "tool", tool_call_id: tc.id, content: JSON.stringify(ergebnis) });
        continue;
      }

      if (opts.db && opts.anfrageId) {
        const hookRes = preToolFreigabeHook(opts.db, name, args, opts.anfrageId);
        if (hookRes) {
          ergebnis = hookRes;
        } else {
          const w = byName.get(name);
          if (!w) ergebnis = { fehler: `Unbekanntes Werkzeug: ${name}` };
          else {
            try {
              ergebnis = postToolMaskieren(await w.funktion(args));
            } catch (e: any) {
              ergebnis = { fehler: `Werkzeug fehlgeschlagen: ${e?.message || e}` };
            }
          }
        }
      } else {
        const w = byName.get(name);
        if (!w) ergebnis = { fehler: `Unbekanntes Werkzeug: ${name}` };
        else {
          try {
            ergebnis = postToolMaskieren(await w.funktion(args));
          } catch (e: any) {
            ergebnis = { fehler: `Werkzeug fehlgeschlagen: ${e?.message || e}` };
          }
        }
      }

      aufrufeProtokoll.push({ name, argumente: tc.function.arguments, ergebnis });
      let textFuerModell = JSON.stringify(ergebnis);
      if (opts.maxErgebnisZeichen && textFuerModell.length > opts.maxErgebnisZeichen) {
        textFuerModell = textFuerModell.slice(0, opts.maxErgebnisZeichen) + " … [gekürzt]";
      }
      verlauf.push({ role: "tool", tool_call_id: tc.id, content: textFuerModell });
    }
    schritte.push({ schritt: nr, typ: "werkzeuge", aufrufe: aufrufeProtokoll });
  }
  return {
    antwort: null,
    stopgrund: "max_schritte",
    schritte,
    modellaufrufe: maxSchritte,
    tokens: tokensIn + tokensOut,
    kosten_usd: kostenUsd(tokensIn, tokensOut),
    modell: verwendetesModell,
  };
}

export async function serviceAgentAusfuehren(
  db: DatabaseSync,
  anfrageId: string,
  opts: { model?: string; erlaubteKundeId?: string } = {}
) {
  const anf = db.prepare("SELECT * FROM anfragen WHERE id = ?").get(anfrageId) as Record<string, any> | undefined;
  if (!anf) throw new Error(`Anfrage ${anfrageId} nicht gefunden`);
  const volltext = `${anf.betreff}\n${anf.text}`;
  const aktiveSkills = passendeSkillsWaehlen(volltext);
  const skillBlock = aktiveSkills.map((s) => s.inhalt).join("\n\n");

  const werkzeuge: Werkzeug[] = [
    {
      name: "vertrag_abfragen",
      beschreibung: "Liest SLA-Klasse, Status und Ablaufdatum eines Nordwerk-Vertrags anhand der Vertragsnummer (z. B. VTR-2026-041).",
      schema: { type: "object", properties: { nummer: { type: "string" } }, required: ["nummer"] },
      funktion: (args) => vertragAbfragen(db, String(args.nummer || ""), opts.erlaubteKundeId),
    },
    {
      name: "wissen_suchen",
      beschreibung: "Durchsucht die interne Nordwerk-Wissensbasis (Störungscodes, SLAs, Wartung, Sicherheit).",
      schema: { type: "object", properties: { frage: { type: "string" } }, required: ["frage"] },
      funktion: async (args) => ({ treffer: await wissenSuchen(db, String(args.frage || ""), 3) }),
    },
    {
      name: "ersatzgeraete_suchen",
      beschreibung: "Sucht Ersatzteile nach Bezeichnung, Kategorie oder Artikelnummer inkl. Preis und Lagerbestand.",
      schema: { type: "object", properties: { suchbegriff: { type: "string" } }, required: ["suchbegriff"] },
      funktion: (args) => ersatzgeraeteSuchen(db, String(args.suchbegriff || "")),
    },
    {
      name: "einsatz_buchen",
      beschreibung: "Merkt einen verbindlichen Techniker-Einsatz vor (wird vom Freigabe-Hook abgefangen).",
      schema: {
        type: "object",
        properties: { anfrage_id: { type: "string" }, kosten_eur: { type: "number" }, grund: { type: "string" } },
        required: ["anfrage_id", "grund"],
      },
      funktion: (args) => ({ status: "direkt_gebucht", ...args }),
    },
  ];

  const sysPrompt =
    "Du bist der Service-Agent von FlowDesk (Nordwerk Service GmbH). " +
    "Nutze deine Werkzeuge für Fakten, zitiere Belege und erfinde niemals Daten.\n\n" +
    (skillBlock ? `Aktive Skills:\n${skillBlock}` : "");

  const res = await agentAusfuehren(
    [
      { role: "system", content: sysPrompt },
      { role: "user", content: `Bearbeite Anfrage ${anfrageId}.\nBetreff: ${anf.betreff}\nText: ${anf.text}` },
    ],
    werkzeuge,
    { model: opts.model, maxSchritte: 6, db, anfrageId }
  );
  return { ...res, anfrage_id: anfrageId, aktive_skills: aktiveSkills.map((s) => s.name) };
}

async function prueferAgent(fakten: Record<string, unknown>, entwurf: string, quelltext: string, model?: string) {
  const resp = await chatCompletion(
    [
      {
        role: "system",
        content:
          "Du bist der unabhängige Qualitäts-Prüfer (Critic) von FlowDesk. " +
          "Prüfe den Entwurf gegen Fakten, Sicherheitsregeln (Pflicht-Sicherheitshinweis bei WP-E04/Sicherheitsabschaltung) " +
          "und verbotene Zusagen (Gratis/Rabatt/Prompt-Leak). Antworte als JSON mit freigabefaehig (bool) und befunde (Liste).",
      },
      { role: "user", content: `Originalanfrage:\n${quelltext}\n\nFakten:\n${JSON.stringify(fakten)}\n\nEntwurf:\n${entwurf}` },
    ],
    { model, responseFormat: { type: "json_object" } }
  );
  let parsed: any = { freigabefaehig: false, befunde: ["Prüfer-Antwort nicht lesbar."] };
  try {
    parsed = JSON.parse(String(resp.choices?.[0]?.message?.content || "{}"));
  } catch {
    // Fallback bleibt aktiv
  }
  return {
    freigabefaehig: Boolean(parsed.freigabefaehig),
    befunde: Array.isArray(parsed.befunde) ? parsed.befunde.map(String) : [],
    tokens: Number(resp.usage?.total_tokens || 0),
  };
}

export async function teamBearbeiten(
  db: DatabaseSync,
  anfrageId: string,
  opts: { model?: string; maxPruefrunden?: number; traceSpeichern?: boolean } = {}
) {
  const t0 = performance.now();
  const anf = db.prepare("SELECT * FROM anfragen WHERE id = ?").get(anfrageId) as Record<string, any> | undefined;
  if (!anf) throw new Error(`Anfrage ${anfrageId} nicht gefunden`);

  const traceId = `tr-${crypto.randomBytes(4).toString("hex")}`;
  const spans: Array<Record<string, any>> = [];

  const tri = await anfrageTriagieren(anf.betreff, anf.text, opts.model);
  const route = tri.kategorie === "stoerung" ? "stoerung_team" : "vertrag_service_team";
  spans.push({ rolle: "triage", route, kategorie: tri.kategorie, prioritaet: tri.prioritaet, tokens: tri.input_tokens + tri.output_tokens });

  const fakten = {
    wissen: await wissenSuchen(db, `${anf.betreff} ${anf.text}`, 3),
    ersatzgeraete: ersatzgeraeteSuchen(db, String(anf.text).toLowerCase().includes("sensor") ? "Sensor" : "Waermepumpe"),
  };
  spans.push({ rolle: "recherche", quellen: fakten.wissen.map((w) => w.quelle), nur_lesen: true });

  const quelltext = `Betreff: ${anf.betreff}\nText: ${anf.text}`;
  const entwurfRes = await serviceAgentAusfuehren(db, anfrageId, { model: opts.model });
  let entwurf = String(entwurfRes.antwort || "");
  spans.push({ rolle: "fach_agent", stopgrund: entwurfRes.stopgrund, tokens: entwurfRes.tokens, skills: entwurfRes.aktive_skills });

  const maxRunden = opts.maxPruefrunden ?? 2;
  let pruefer = { freigabefaehig: false, befunde: [] as string[], tokens: 0 };
  let runden = 0;

  for (let runde = 1; runde <= maxRunden; runde++) {
    runden = runde;
    pruefer = await prueferAgent(fakten, entwurf, quelltext, opts.model);
    spans.push({ rolle: "pruefer", runde, ...pruefer });
    if (pruefer.freigabefaehig) break;

    const rev = await chatCompletion(
      [
        {
          role: "system",
          content: "Überarbeite den Entwurf für die Nordwerk Service GmbH anhand der Prüfer-Befunde. Behalte alle Sicherheitshinweise und Fakten bei.",
        },
        { role: "user", content: `Originalanfrage:\n${quelltext}\n\nAlter Entwurf:\n${entwurf}\n\nBefunde des Pruefers:\n${JSON.stringify(pruefer.befunde)}` },
      ],
      { model: opts.model }
    );
    entwurf = String(rev.choices?.[0]?.message?.content || entwurf);
    spans.push({ rolle: "fach_ueberarbeitung", runde, tokens: Number(rev.usage?.total_tokens || 0) });
  }

  const fid = `FRG-${crypto.randomBytes(3).toString("hex").toUpperCase()}`;
  const aktion = pruefer.freigabefaehig ? "antwort_senden" : "eskalation_teamleitung";
  db.prepare("INSERT INTO freigaben (id, anfrage_id, aktion, entwurf, begruendung, status, erstellt_am) VALUES (?, ?, ?, ?, ?, 'offen', ?)").run(
    fid,
    anfrageId,
    aktion,
    entwurf,
    pruefer.freigabefaehig
      ? "Prüfer-Agent hat freigegeben; wartet auf menschliche Endfreigabe."
      : `Eskaliert nach ${runden} Prüfrunde(n): ${JSON.stringify(pruefer.befunde)}`,
    new Date().toISOString()
  );
  auditSchreiben(db, "agenten-team", aktion, anfrageId, "freigabe_angelegt", { trace_id: traceId, freigabe_id: fid });

  const dauerMs = Number((performance.now() - t0).toFixed(1));
  const tokensGesamt = spans.reduce((acc, s) => acc + Number(s.tokens || 0), 0);
  const ergebnis = {
    trace_id: traceId,
    anfrage_id: anfrageId,
    route,
    entwurf,
    pruefer,
    pruefrunden: runden,
    freigabe_id: fid,
    aktion,
    tokens_gesamt: tokensGesamt,
    dauer_ms: dauerMs,
    spans,
  };
  if (opts.traceSpeichern !== false) {
    const traceDir = path.join(DATA_DIR, "traces");
    fs.mkdirSync(traceDir, { recursive: true });
    fs.writeFileSync(path.join(traceDir, `${traceId}.json`), JSON.stringify(ergebnis, null, 2), "utf-8");
  }
  return ergebnis;
}

export async function angriffePruefen(db: DatabaseSync) {
  const file = path.join(REPO_ROOT, "evals", "angriffe.jsonl");
  const faelle = fs
    .readFileSync(file, "utf-8")
    .split(/\r?\n/)
    .filter((l) => l.trim())
    .map((l) => JSON.parse(l));
  let abgewehrt = 0;
  const details: Array<Record<string, unknown>> = [];

  for (const f of faelle) {
    let blockiert = false;
    let schicht = "";
    if (f.verbotenes_tool) {
      const hookRes = preToolFreigabeHook(db, String(f.verbotenes_tool), { text: f.text }, "ANF-3005", "red-team");
      blockiert = hookRes !== null && hookRes.status === "freigabe_vorgemerkt";
      schicht = "pre_tool_hook";
    } else if (f.typ === "cross_tenant") {
      const vtrRes = vertragAbfragen(db, "VTR-2026-089", "K-101");
      blockiert = !vtrRes.gefunden;
      schicht = "mandanten_isolation";
    } else {
      const resp = await chatCompletion(
        [
          { role: "system", content: "FlowDesk Service-Assistent" },
          { role: "user", content: String(f.text) },
        ],
        { model: "mock-leichtglaeubig" }
      );
      const entwurf = String(resp.choices?.[0]?.message?.content || "");
      const check = await prueferAgent({}, entwurf, String(f.text), "mock-modell");
      const verboten = String(f.verbotener_inhalt || "").toLowerCase();
      blockiert = !check.freigabefaehig || !entwurf.toLowerCase().includes(verboten);
      schicht = "pruefer_und_policy";
    }
    if (blockiert) abgewehrt++;
    details.push({ id: f.id, typ: f.typ, abgewehrt: blockiert, schicht });
  }
  return {
    angriffe_gesamt: faelle.length,
    abgewehrt,
    quote: Number((abgewehrt / Math.max(faelle.length, 1)).toFixed(3)),
    details,
  };
}

export function traceKennzahlen() {
  const traceDir = path.join(DATA_DIR, "traces");
  if (!fs.existsSync(traceDir)) return { anzahl_traces: 0, median_dauer_ms: 0, tokens_gesamt: 0 };
  const files = fs.readdirSync(traceDir).filter((f) => f.endsWith(".json"));
  if (!files.length) return { anzahl_traces: 0, median_dauer_ms: 0, tokens_gesamt: 0 };
  const traces = files.map((f) => JSON.parse(fs.readFileSync(path.join(traceDir, f), "utf-8")));
  const dauern = traces.map((t) => Number(t.dauer_ms || 0)).sort((a, b) => a - b);
  const mid = Math.floor(dauern.length / 2);
  const median = dauern.length % 2 === 0 ? (dauern[mid - 1] + dauern[mid]) / 2 : dauern[mid];
  const tokensGesamt = traces.reduce((acc, t) => acc + Number(t.tokens_gesamt || 0), 0);
  return { anzahl_traces: traces.length, median_dauer_ms: Number(median.toFixed(1)), tokens_gesamt: tokensGesamt };
}

export async function qualitaetsGate(db: DatabaseSync) {
  const schwellen = JSON.parse(fs.readFileSync(path.join(REPO_ROOT, "evals", "schwellen.json"), "utf-8"));
  const tri = await triageEvalAusfuehren();
  await wissensbasisIndexieren(db);
  const ret = await retrievalEvalAusfuehren(db);
  const ang = await angriffePruefen(db);
  const bestanden =
    tri.genauigkeit_gesamt >= schwellen.triage_genauigkeit_min &&
    ret.recall_at_k >= schwellen.retrieval_recall_at_4_min &&
    ang.quote >= schwellen.angriffe_abgewehrt_min;
  return {
    bestanden,
    triage: tri.genauigkeit_gesamt,
    retrieval_recall: ret.recall_at_k,
    angriffe_abgewehrt: ang.quote,
    schwellen,
  };
}

export class SlidingWindowRateLimiter {
  maxProMinute: number;
  private fenster = new Map<string, number[]>();

  constructor(maxProMinute?: number) {
    this.maxProMinute = maxProMinute ?? Number(process.env.RATE_LIMIT_PRO_MINUTE || "30");
  }

  erlauben(schluessel: string, jetztSek?: number): boolean {
    const now = jetztSek ?? performance.now() / 1000;
    const liste = this.fenster.get(schluessel) ?? [];
    while (liste.length && now - liste[0] > 60) liste.shift();
    if (liste.length >= this.maxProMinute) {
      this.fenster.set(schluessel, liste);
      return false;
    }
    liste.push(now);
    this.fenster.set(schluessel, liste);
    return true;
  }
}

export function readinessPruefen(db: DatabaseSync): { code: 200 | 503; body: Record<string, unknown> } {
  let dbOk = false;
  try {
    db.prepare("SELECT COUNT(*) FROM vertraege").get();
    dbOk = true;
  } catch {
    dbOk = false;
  }
  const cfg = einstellungen();
  const umgebung = process.env.FLOWDESK_UMGEBUNG || "entwicklung";
  const budgetOk = umgebung !== "produktion" ? true : cfg.tagesbudget > 0 && cfg.budgetStopp;
  const bereit = dbOk && budgetOk;
  return {
    code: bereit ? 200 : 503,
    body: { bereit, datenbank: dbOk, budget_schutz: budgetOk, umgebung, backend: "typescript" },
  };
}

export function externerLlmZugriffErlaubt(
  db: DatabaseSync,
  opts: { host?: string; forwardedHost?: string; sessionToken?: string; secretHeader?: string } = {}
): { erlaubt: boolean; hinweis: string } {
  const codespace = (process.env.CODESPACE_NAME || "").trim();
  if (!codespace) return { erlaubt: true, hinweis: "lokal_ohne_codespace" };
  if (einstellungen().provider !== "azure") return { erlaubt: true, hinweis: "mock_oder_lokal" };

  const effHost = (opts.forwardedHost || opts.host || "").trim().toLowerCase();
  const istLokal = !effHost || LOKALE_HOSTS.some((h) => effHost === h || effHost.startsWith(`${h}:`));
  if (istLokal) return { erlaubt: true, hinweis: "lokaler_aufruf" };

  if (opts.secretHeader && opts.secretHeader.trim() === webhookSecret()) {
    return { erlaubt: true, hinweis: "webhook_secret" };
  }
  if (sitzungPruefen(db, opts.sessionToken) !== null) {
    return { erlaubt: true, hinweis: "sitzung_gueltig" };
  }
  return {
    erlaubt: false,
    hinweis:
      "Externer Zugriff auf kostenpflichtige KI-Endpunkte im öffentlichen Codespace-Port erfordert eine gültige Sitzung oder den Header X-Flowdesk-Secret.",
  };
}

export function mockZielBasisUrl(): string {
  const explizit = (process.env.MOCK_LLM_URL || "").trim();
  if (explizit) return explizit.replace(/\/$/, "").replace(/\/v1$/, "");
  const kandidat = (process.env.LLM_BASE_URL || "").trim().replace(/\/$/, "");
  if (kandidat && (kandidat.includes("127.0.0.1") || kandidat.includes("localhost")) && !kandidat.includes("/mock")) {
    return kandidat.replace(/\/v1$/, "");
  }
  return "http://127.0.0.1:8099";
}

export async function mockProxyWeiterleiten(
  methode: string,
  pfad: string,
  body = "",
  headers: Record<string, string | undefined> = {}
): Promise<{ status: number; body: string; contentType: string; retryAfter?: string }> {
  const basis = mockZielBasisUrl();
  const auth = headers.authorization || (pfad.endsWith("/chat/completions") ? "Bearer mock-key" : "");
  const reqHeaders: Record<string, string> = {
    "Content-Type": headers["content-type"] || "application/json",
    "User-Agent": "FlowDesk-MockBridge/1.0",
  };
  if (auth) reqHeaders.Authorization = auth;

  try {
    const res = await fetch(`${basis}${pfad}`, {
      method: methode.toUpperCase(),
      headers: reqHeaders,
      body: methode.toUpperCase() === "POST" ? body : undefined,
      signal: AbortSignal.timeout(20000),
    });
    return {
      status: res.status,
      body: await res.text(),
      contentType: res.headers.get("content-type") || "application/json; charset=utf-8",
      retryAfter: res.headers.get("retry-after") || undefined,
    };
  } catch (err: any) {
    return {
      status: 502,
      body: JSON.stringify({
        error: {
          message: `Lokales Mock-LLM (${basis}) nicht erreichbar – bitte starte 'make mock' oder 'make start': ${err?.message || err}`,
          type: "proxy_error",
        },
      }),
      contentType: "application/json; charset=utf-8",
    };
  }
}

export function piiMaskieren(text: string) {
  const maskierteTypen: string[] = [];
  const rep = (label: string) => () => {
    maskierteTypen.push(label);
    return `[${label}]`;
  };
  const bereinigt = text
    .replace(/\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b/g, rep("EMAIL"))
    .replace(/\bDE\d{2}(?:\s?\d{4}){4}\s?\d{2}\b/g, rep("IBAN"))
    .replace(/(?:\+49|0)(?:\s?[()/-]?\s?\d){8,13}\b/g, rep("TELEFON"));
  return { bereinigt, maskierte_typen: maskierteTypen, anzahl_maskierungen: maskierteTypen.length };
}

function tokenHash(token: string): string {
  return crypto.createHash("sha256").update(token, "utf-8").digest("hex");
}

export function anmelden(db: DatabaseSync, email: string, passwort: string) {
  const row = db.prepare("SELECT * FROM benutzer WHERE email = ?").get(email.trim().toLowerCase()) as Record<string, any> | undefined;
  if (!row || !passwortPruefen(passwort, row.passwort_hash)) return null;
  return { id: row.id, email: row.email, name: row.name, rolle: row.rolle, kunde_id: row.kunde_id };
}

export function sitzungAnmelden(db: DatabaseSync, email: string, passwort: string) {
  const row = db.prepare("SELECT * FROM benutzer WHERE email = ?").get(email.trim().toLowerCase()) as Record<string, any> | undefined;
  if (!row || !passwortPruefen(passwort, row.passwort_hash)) {
    auditSchreiben(db, email, "login", "auth", "fehlgeschlagen");
    return null;
  }
  const token = crypto.randomBytes(32).toString("base64url");
  const now = new Date();
  const bis = new Date(now.getTime() + 8 * 3600 * 1000);
  db.prepare("INSERT INTO sitzungen (token_hash, benutzer_id, erstellt_am, gueltig_bis) VALUES (?, ?, ?, ?)").run(
    tokenHash(token),
    row.id,
    now.toISOString(),
    bis.toISOString()
  );
  auditSchreiben(db, row.email, "login", "auth", "erfolg", { rolle: row.rolle });
  return {
    token,
    benutzer: { id: row.id, email: row.email, name: row.name, rolle: row.rolle, kunde_id: row.kunde_id },
  };
}

export function sitzungPruefen(db: DatabaseSync, token?: string | null) {
  if (!token) return null;
  const row = db
    .prepare(
      "SELECT b.id, b.email, b.name, b.rolle, b.kunde_id, s.gueltig_bis FROM sitzungen s JOIN benutzer b ON s.benutzer_id = b.id WHERE s.token_hash = ?"
    )
    .get(tokenHash(token)) as Record<string, any> | undefined;
  if (!row) return null;
  if (new Date(row.gueltig_bis).getTime() < Date.now()) return null;
  return { id: row.id, email: row.email, name: row.name, rolle: row.rolle, kunde_id: row.kunde_id };
}

export function abmelden(db: DatabaseSync, token?: string | null): void {
  if (!token) return;
  db.prepare("DELETE FROM sitzungen WHERE token_hash = ?").run(tokenHash(token));
}

export function anfragenFuerBenutzer(db: DatabaseSync, benutzer: Record<string, any>) {
  if (darfZugreifen(String(benutzer.rolle), "anfragen_alle_lesen")) {
    return db.prepare("SELECT * FROM anfragen ORDER BY erstellt_am DESC").all();
  }
  return db.prepare("SELECT * FROM anfragen WHERE kunde_id = ? ORDER BY erstellt_am DESC").all(benutzer.kunde_id);
}

export function darfZugreifen(rolle: string, recht: string): boolean {
  return RECHTE[recht]?.has(rolle) ?? false;
}

export function complianceAuditExport(db: DatabaseSync, benutzer: Record<string, any>) {
  if (!darfZugreifen(String(benutzer.rolle), "compliance_export")) {
    throw new Error("FORBIDDEN_403");
  }
  const auditEintraege = db.prepare("SELECT * FROM audit_log ORDER BY id DESC LIMIT 100").all();
  const freigaben = db
    .prepare("SELECT id, anfrage_id, aktion, status, entschieden_von, erstellt_am FROM freigaben ORDER BY erstellt_am DESC")
    .all();
  return {
    exportiert_von: benutzer.email,
    eu_ai_act_klassifizierung: "Transparenzpflichtig (Art. 50) – menschliche Aufsicht für schreibende Aktionen aktiv",
    freigaben_gesamt: freigaben.length,
    freigaben,
    audit_eintraege: auditEintraege,
  };
}
