/**
 * Anbieterneutraler OpenAI-kompatibler Client für das TypeScript-Backend inkl. Azure-Support, Kosten-Log & SSE-Stream.
 */
import fs from "node:fs";
import path from "node:path";
import { REPO_ROOT, dotenvLaden } from "./db.js";

dotenvLaden(undefined, false);

const OHNE_TEMPERATUR = ["mock-reasoning", "o1", "o3", "o4", "gpt-5", "gpt-6"];

export interface LLMEinstellungen {
  provider: string;
  baseUrl: string;
  apiKey: string;
  model: string;
  fallbackModel: string;
  embeddingModel: string;
  embeddingBaseUrl: string;
  embeddingApiKey: string;
  temperature?: number;
  reasoningEffort?: string;
  preisInputProMio?: number;
  preisOutputProMio?: number;
  tagesbudget: number;
  budgetStopp: boolean;
}

export class BudgetUeberschrittenFehler extends Error {
  constructor(message: string) {
    super(message);
    this.name = "BudgetUeberschrittenFehler";
  }
}

export class LLMAufrufFehler extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(`LLM-Fehler ${status}: ${message}`);
    this.name = "LLMAufrufFehler";
    this.status = status;
  }
}

let gesamtKostenUsd = 0;

export function kostenPfad(): string {
  const raw = (process.env.FLOWDESK_KOSTEN_PFAD || "").trim();
  if (raw) return path.isAbsolute(raw) ? raw : path.join(REPO_ROOT, raw);
  return path.join(REPO_ROOT, "kosten.jsonl");
}

export function einstellungen(): LLMEinstellungen {
  dotenvLaden(undefined, false);
  const optNum = (k: string) => {
    const v = (process.env[k] || "").trim();
    return v ? Number(v) : undefined;
  };

  const rawProvider = (process.env.LLM_PROVIDER || "").trim().toLowerCase();
  const rawBase = (process.env.LLM_BASE_URL || "").trim();
  const istAzure =
    rawProvider === "azure" ||
    (!rawProvider && (rawBase.toLowerCase().includes(".openai.azure.com") || rawBase.toLowerCase().includes(".services.ai.azure.com")));

  let provider: string;
  let baseUrl: string;
  let apiKey: string;
  let model: string;
  let fallbackModel: string;
  let embeddingModel: string;

  if (istAzure) {
    provider = "azure";
    baseUrl = ((process.env.AZURE_OPENAI_BASE_URL || "").trim() || rawBase || "http://127.0.0.1:8099/v1").replace(/\/$/, "");
    if (baseUrl.toLowerCase().includes(".openai.azure.com") && !baseUrl.toLowerCase().includes("/openai")) {
      baseUrl = `${baseUrl}/openai/v1`;
    }
    apiKey = (process.env.AZURE_OPENAI_API_KEY || "").trim() || (process.env.LLM_API_KEY || "").trim() || "mock-key";
    model = (process.env.AZURE_OPENAI_MODEL || "").trim() || (process.env.LLM_MODEL || "").trim() || "gpt-4.1-mini";
    const rawFb = (process.env.LLM_FALLBACK_MODEL || "").trim();
    fallbackModel = !rawFb || rawFb === "mock-modell" ? model : rawFb;
    const azEmb = (process.env.AZURE_OPENAI_EMBEDDING_MODEL || "").trim();
    const llmEmb = (process.env.LLM_EMBEDDING_MODEL || "").trim();
    if (azEmb) {
      embeddingModel = azEmb;
    } else if (llmEmb && (model.startsWith("mock") || llmEmb !== "mock-embedding")) {
      embeddingModel = llmEmb;
    } else {
      embeddingModel = model.startsWith("mock") ? "mock-embedding" : "text-embedding-3-small";
    }
  } else {
    baseUrl = (rawBase || "http://127.0.0.1:8099/v1").replace(/\/$/, "");
    apiKey = process.env.LLM_API_KEY || "mock-key";
    model = (process.env.LLM_MODEL || "mock-modell").trim() || "mock-modell";
    fallbackModel = (process.env.LLM_FALLBACK_MODEL || "mock-modell").trim() || "mock-modell";
    embeddingModel =
      (process.env.LLM_EMBEDDING_MODEL || "").trim() || (model.startsWith("mock") ? "mock-embedding" : "text-embedding-3-small");
    provider = rawProvider || (model.startsWith("mock") ? "mock" : "openai");
  }

  const embeddingBaseUrl = ((process.env.LLM_EMBEDDING_BASE_URL || "").trim() || baseUrl).replace(/\/$/, "");
  const embeddingApiKey = (process.env.LLM_EMBEDDING_API_KEY || "").trim() || apiKey;

  return {
    provider,
    baseUrl,
    apiKey,
    model,
    fallbackModel,
    embeddingModel,
    embeddingBaseUrl,
    embeddingApiKey,
    temperature: optNum("LLM_TEMPERATURE"),
    reasoningEffort: (process.env.LLM_REASONING_EFFORT || "").trim() || undefined,
    preisInputProMio: optNum("LLM_PREIS_INPUT_PRO_MIO"),
    preisOutputProMio: optNum("LLM_PREIS_OUTPUT_PRO_MIO"),
    tagesbudget: Number(process.env.LLM_TAGESBUDGET || "2.00"),
    budgetStopp: (process.env.LLM_BUDGET_STOPP || "1") === "1",
  };
}

export function kostenUsd(inTok: number, outTok: number): number | null {
  const cfg = einstellungen();
  if (cfg.preisInputProMio === undefined || cfg.preisOutputProMio === undefined) return null;
  return Number(((inTok * cfg.preisInputProMio + outTok * cfg.preisOutputProMio) / 1_000_000).toFixed(8));
}

export function kostenProtokollieren(modell: string, typ: string, promptTokens: number, completionTokens: number): number {
  const betrag = kostenUsd(promptTokens, completionTokens) ?? 0;
  gesamtKostenUsd += betrag;
  const eintrag = {
    zeitpunkt: new Date().toISOString(),
    modell,
    typ,
    prompt_tokens: Math.trunc(promptTokens),
    completion_tokens: Math.trunc(completionTokens),
    kosten_usd: betrag,
  };
  try {
    const ziel = kostenPfad();
    fs.mkdirSync(path.dirname(ziel), { recursive: true });
    fs.appendFileSync(ziel, JSON.stringify(eintrag) + "\n", "utf-8");
  } catch {
    // Schreibfehler auf schreibgeschützten Dateisystemen ignorieren
  }
  return betrag;
}

export function kostenZusammenfassen(pfad?: string) {
  const ziel = pfad ?? kostenPfad();
  if (!fs.existsSync(ziel)) {
    return {
      datei: ziel,
      aufrufe_gesamt: 0,
      prompt_tokens_gesamt: 0,
      completion_tokens_gesamt: 0,
      tokens_gesamt: 0,
      kosten_usd_gesamt: 0,
      nach_typ: {} as Record<string, { aufrufe: number; tokens: number; kosten_usd: number }>,
      nach_modell: {} as Record<string, { aufrufe: number; tokens: number; kosten_usd: number }>,
      hinweis: "Noch keine Einträge in kosten.jsonl vorhanden – führe zuerst einen KI-Aufruf aus.",
    };
  }
  let aufrufe = 0;
  let promptSum = 0;
  let compSum = 0;
  let usdSum = 0;
  const nachTyp: Record<string, { aufrufe: number; tokens: number; kosten_usd: number }> = {};
  const nachModell: Record<string, { aufrufe: number; tokens: number; kosten_usd: number }> = {};

  for (const raw of fs.readFileSync(ziel, "utf-8").split(/\r?\n/)) {
    const line = raw.trim();
    if (!line) continue;
    try {
      const row = JSON.parse(line);
      aufrufe++;
      const pTok = Number(row.prompt_tokens || 0);
      const cTok = Number(row.completion_tokens || 0);
      const usd = Number(row.kosten_usd || 0);
      const typ = String(row.typ || "unbekannt");
      const modell = String(row.modell || "unbekannt");
      promptSum += pTok;
      compSum += cTok;
      usdSum += usd;

      nachTyp[typ] ??= { aufrufe: 0, tokens: 0, kosten_usd: 0 };
      nachTyp[typ].aufrufe += 1;
      nachTyp[typ].tokens += pTok + cTok;
      nachTyp[typ].kosten_usd = Number((nachTyp[typ].kosten_usd + usd).toFixed(8));

      nachModell[modell] ??= { aufrufe: 0, tokens: 0, kosten_usd: 0 };
      nachModell[modell].aufrufe += 1;
      nachModell[modell].tokens += pTok + cTok;
      nachModell[modell].kosten_usd = Number((nachModell[modell].kosten_usd + usd).toFixed(8));
    } catch {
      continue;
    }
  }
  return {
    datei: ziel,
    aufrufe_gesamt: aufrufe,
    prompt_tokens_gesamt: promptSum,
    completion_tokens_gesamt: compSum,
    tokens_gesamt: promptSum + compSum,
    kosten_usd_gesamt: Number(usdSum.toFixed(8)),
    nach_typ: nachTyp,
    nach_modell: nachModell,
    hinweis: "Kostenübersicht erfolgreich aus kosten.jsonl berechnet.",
  };
}

export function budgetZuruecksetzen(): void {
  gesamtKostenUsd = 0;
}

export function budgetPruefen(): number {
  const cfg = einstellungen();
  if (cfg.budgetStopp && gesamtKostenUsd >= cfg.tagesbudget) {
    throw new BudgetUeberschrittenFehler(
      `Tagesbudget erreicht (${gesamtKostenUsd.toFixed(4)} USD >= ${cfg.tagesbudget.toFixed(2)} USD).`
    );
  }
  return gesamtKostenUsd;
}

export function buildChatBody(
  cfg: LLMEinstellungen,
  modelName: string,
  messages: Array<Record<string, unknown>>,
  opts: { tools?: unknown[]; responseFormat?: unknown; stream?: boolean } = {}
): Record<string, unknown> {
  const body: Record<string, unknown> = { model: modelName, messages };
  if (opts.tools?.length) body.tools = opts.tools;
  if (opts.responseFormat) body.response_format = opts.responseFormat;
  if (cfg.reasoningEffort) {
    body.reasoning_effort = cfg.reasoningEffort;
  } else if (opts.tools?.length && (modelName.startsWith("mock-reasoning") || modelName.startsWith("mock-gpt6"))) {
    body.reasoning_effort = "none";
  }
  const low = modelName.toLowerCase();
  if (cfg.temperature !== undefined && !OHNE_TEMPERATUR.some((p) => low.startsWith(p))) {
    body.temperature = cfg.temperature;
  }
  if (opts.stream) body.stream = true;
  return body;
}

function standardHeaders(apiKey: string, accept = "application/json"): Record<string, string> {
  const h: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: accept,
    "User-Agent": "FlowDesk/1.0",
  };
  if (apiKey) h.Authorization = `Bearer ${apiKey}`;
  return h;
}

export async function chatCompletion(
  messages: Array<Record<string, unknown>>,
  opts: { model?: string; tools?: unknown[]; responseFormat?: unknown; maxRetries?: number; allowFallback?: boolean } = {}
): Promise<Record<string, any>> {
  budgetPruefen();
  const cfg = einstellungen();
  const targetModel = opts.model || cfg.model;

  const retries = opts.maxRetries ?? 2;
  let lastErr: LLMAufrufFehler | null = null;
  for (let i = 0; i <= retries; i++) {
    let res: Response;
    try {
      res = await fetch(`${cfg.baseUrl}/chat/completions`, {
        method: "POST",
        headers: standardHeaders(cfg.apiKey),
        body: JSON.stringify(buildChatBody(cfg, targetModel, messages, opts)),
      });
    } catch (err: any) {
      lastErr = new LLMAufrufFehler(503, String(err?.message || err));
      if (i < retries) await new Promise((r) => setTimeout(r, 40 * 2 ** i));
      continue;
    }
    if (res.ok) {
      const data = (await res.json()) as Record<string, any>;
      const u = data.usage || {};
      kostenProtokollieren(String(data.model || targetModel), "chat", u.prompt_tokens || 0, u.completion_tokens || 0);
      return data;
    }
    lastErr = new LLMAufrufFehler(res.status, await res.text());
    if (![429, 502, 503].includes(res.status)) throw lastErr;
    if (i < retries) await new Promise((r) => setTimeout(r, 40 * 2 ** i));
  }

  if (opts.allowFallback !== false && cfg.fallbackModel && cfg.fallbackModel !== targetModel) {
    const res = await fetch(`${cfg.baseUrl}/chat/completions`, {
      method: "POST",
      headers: standardHeaders(cfg.apiKey),
      body: JSON.stringify(buildChatBody(cfg, cfg.fallbackModel, messages, opts)),
    });
    if (res.ok) {
      const data = (await res.json()) as Record<string, any>;
      data._failover_aktiv = true;
      const u = data.usage || {};
      kostenProtokollieren(String(data.model || cfg.fallbackModel), "chat", u.prompt_tokens || 0, u.completion_tokens || 0);
      return data;
    }
  }
  throw lastErr ?? new LLMAufrufFehler(500, "Unbekannter LLM-Fehler");
}

export async function* chatCompletionStream(
  messages: Array<Record<string, unknown>>,
  opts: { model?: string; allowFallback?: boolean } = {}
): AsyncGenerator<string, void, unknown> {
  budgetPruefen();
  const cfg = einstellungen();
  const targetModel = opts.model || cfg.model;

  async function* streamVonModell(mName: string): AsyncGenerator<string, void, unknown> {
    let res: Response;
    try {
      res = await fetch(`${cfg.baseUrl}/chat/completions`, {
        method: "POST",
        headers: standardHeaders(cfg.apiKey, "text/event-stream"),
        body: JSON.stringify(buildChatBody(cfg, mName, messages, { stream: true })),
      });
    } catch (err: any) {
      throw new LLMAufrufFehler(503, String(err?.message || err));
    }
    if (!res.ok || !res.body) {
      throw new LLMAufrufFehler(res.status || 503, await res.text().catch(() => "Stream fehlgeschlagen"));
    }

    const promptEst = messages.reduce((acc, m) => acc + Math.max(1, Math.floor(JSON.stringify(m).length / 4)), 0);
    const ctype = (res.headers.get("content-type") || "").toLowerCase();
    if (!ctype.includes("text/event-stream")) {
      const data = (await res.json()) as Record<string, any>;
      const text = String(data.choices?.[0]?.message?.content || "");
      const u = data.usage || {};
      kostenProtokollieren(String(data.model || mName), "chat", u.prompt_tokens || promptEst, u.completion_tokens || Math.max(1, Math.floor(text.length / 4)));
      for (const wort of text.split(" ")) yield wort + " ";
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let gesammelt = "";
    let usageIn: number | undefined;
    let usageOut: number | undefined;
    let effModel = mName;

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() || "";
      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (!line.startsWith("data:")) continue;
        const payload = line.slice(5).trim();
        if (payload === "[DONE]") break;
        try {
          const chunk = JSON.parse(payload);
          if (chunk.model) effModel = String(chunk.model);
          if (chunk.usage) {
            usageIn = Number(chunk.usage.prompt_tokens || promptEst);
            usageOut = Number(chunk.usage.completion_tokens || 0);
          }
          const piece = chunk.choices?.[0]?.delta?.content;
          if (piece) {
            gesammelt += String(piece);
            yield String(piece);
          }
        } catch {
          continue;
        }
      }
    }
    const compTok = usageOut ?? (gesammelt ? Math.max(1, Math.floor(gesammelt.length / 4)) : 0);
    kostenProtokollieren(effModel, "chat", usageIn ?? promptEst, compTok);
  }

  try {
    yield* streamVonModell(targetModel);
  } catch (err: any) {
    if (
      opts.allowFallback !== false &&
      err instanceof LLMAufrufFehler &&
      [429, 502, 503].includes(err.status) &&
      cfg.fallbackModel &&
      cfg.fallbackModel !== targetModel
    ) {
      yield* streamVonModell(cfg.fallbackModel);
      return;
    }
    throw err;
  }
}

export async function embeddingsErzeugen(texte: string[]): Promise<number[][]> {
  const cfg = einstellungen();
  let res: Response;
  try {
    res = await fetch(`${cfg.embeddingBaseUrl}/embeddings`, {
      method: "POST",
      headers: standardHeaders(cfg.embeddingApiKey),
      body: JSON.stringify({ model: cfg.embeddingModel, input: texte }),
    });
  } catch (err: any) {
    throw new LLMAufrufFehler(503, String(err?.message || err));
  }
  if (!res.ok) throw new LLMAufrufFehler(res.status, await res.text());
  const data = (await res.json()) as {
    model?: string;
    data: Array<{ embedding: number[] }>;
    usage?: { prompt_tokens?: number };
  };
  const pTok = data.usage?.prompt_tokens ?? texte.reduce((acc, t) => acc + Math.max(1, Math.floor(t.length / 4)), 0);
  kostenProtokollieren(String(data.model || cfg.embeddingModel), "embedding", pTok, 0);
  return data.data.map((d) => d.embedding);
}
