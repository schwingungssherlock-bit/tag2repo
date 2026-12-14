import React, { useEffect, useMemo, useRef, useState } from "react";
import { parseSseChunk, type Quelle } from "./chatStream";

interface Anfrage {
  id: string;
  kunde_id?: string;
  betreff: string;
  text: string;
  kategorie: string;
  prioritaet: string;
  status: string;
}

interface Freigabe {
  id: string;
  anfrage_id: string;
  aktion: string;
  entwurf: string;
  begruendung: string;
  status: string;
}

interface TriageErgebnis {
  kategorie: string;
  prioritaet: string;
  zusammenfassung: string;
  naechster_schritt: string;
  input_tokens: number;
  output_tokens: number;
  kosten_usd: number;
}

interface TriageZustand {
  laeuft: boolean;
  ergebnis?: TriageErgebnis;
  fehler?: string;
}

const PRIO_RANG: Record<string, number> = { kritisch: 0, hoch: 1, normal: 2, niedrig: 3 };
// Alle vom Backend erlaubten Prioritäten (api-py/flowdesk/triage.py), in Rangfolge – auch wenn aktuell keine Anfrage so eingestuft ist.
const PRIO_ALLE = ["kritisch", "hoch", "normal", "niedrig"];

// crypto.randomUUID() gibt es nur in sicheren Kontexten (HTTPS/localhost) – sonst Fallback.
function neuerKey(): string {
  return globalThis.crypto?.randomUUID?.() ?? `fd-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

// Gliedert Anfragetexte der Form "[TAG] [TAG] Aussage — Naechster Schritt: … | Original: …" nur für die Anzeige.
// Texte ohne diese Marker bleiben unverändert (reiner Fließtext).
export function anfrageTextZerlegen(text: string): { tags: string[]; aussage: string; schritt?: string; original?: string } {
  let rest = text.trim();
  const tags: string[] = [];
  for (let m = rest.match(/^\[([^\]]+)\]\s*/); m; m = rest.match(/^\[([^\]]+)\]\s*/)) {
    tags.push(m[1].trim());
    rest = rest.slice(m[0].length);
  }
  let original: string | undefined;
  const oi = rest.search(/\s\|\sOriginal:\s/);
  if (oi >= 0) {
    original = rest.slice(oi).replace(/^\s\|\sOriginal:\s*/, "").trim();
    rest = rest.slice(0, oi);
  }
  let schritt: string | undefined;
  const si = rest.search(/\s[—–-]\sN(?:ä|ae)chster Schritt:\s/i);
  if (si >= 0) {
    schritt = rest.slice(si).replace(/^\s[—–-]\sN(?:ä|ae)chster Schritt:\s*/i, "").trim();
    rest = rest.slice(0, si);
  }
  return { tags, aussage: rest.trim(), schritt, original };
}

function AnfrageText({ text }: { text: string }) {
  const { tags, aussage, schritt, original } = anfrageTextZerlegen(text);
  if (!tags.length && !schritt && !original) return <p>{text}</p>;
  return (
    <div className="anfrage-text">
      {tags.length > 0 && (
        <div className="tag-row">
          {tags.map((t) => (
            <span key={t} className={`tag ${/sofort|prüfen|pruefen/i.test(t) ? "tag-warn" : ""}`}>{t}</span>
          ))}
        </div>
      )}
      {aussage && <p>{aussage}</p>}
      {schritt && (
        <p className="schritt"><strong>Nächster Schritt:</strong> {schritt}</p>
      )}
      {original && <p className="original">Original: {original}</p>}
    </div>
  );
}

// Lädt eine Liste; Fehler betreffen nur diese Liste (die andere bleibt nutzbar).
async function ladeListe<T>(url: string, setter: (daten: T[]) => void, setFehler: (msg: string) => void, name: string): Promise<boolean> {
  try {
    const res = await fetch(url);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    setter(await res.json());
    return true;
  } catch {
    setFehler(`${name} konnten nicht geladen werden. Läuft das FlowDesk-Backend?`);
    return false;
  }
}

// ---- Testlabor: Live-Testfälle gegen den Störungs-Webhook ----
interface TestFall {
  id: string;
  titel: string;
  erklaerung: string;
  erwartet: number;
  hinweis?: string;
}

const TEST_FAELLE: TestFall[] = [
  { id: "secret-falsch", titel: "Falsches Secret", erklaerung: "Der Secret-Header passt nicht zum Server-Secret. Die Authentifizierung muss die Meldung ablehnen.", erwartet: 401 },
  { id: "code-leer", titel: "Leerer Störungscode", erklaerung: "Secret stimmt, aber das Pflichtfeld stoerungscode ist leer. Die Schema-Validierung muss ablehnen.", erwartet: 422 },
  { id: "gueltig", titel: "Gültige Meldung", erklaerung: "Alles korrekt (Secret, Pflichtfelder, Kunde K-101). Es wird eine neue Anfrage angelegt.", erwartet: 201 },
  { id: "duplikat", titel: "Duplikat (gleicher Idempotency-Key)", erklaerung: "Zwei Aufrufe mit demselben X-Idempotency-Key. Der Status des zweiten Aufrufs zählt: nichts darf doppelt angelegt werden.", erwartet: 200 },
  { id: "hmac-gueltig", titel: "HMAC-Signatur gültig (ohne Secret-Header)", erklaerung: "Authentifizierung nur über X-Flowdesk-Signature = sha256=HMAC über die rohen Body-Bytes (Web Crypto).", erwartet: 201 },
  { id: "hmac-manipuliert", titel: "HMAC-Signatur manipuliert", erklaerung: "Der Body wird nach dem Signieren verändert. Die Signatur passt nicht mehr und muss abgelehnt werden.", erwartet: 401 },
  {
    id: "replay",
    titel: "Zeitstempel 10 min alt (Replay)",
    erklaerung: "Ein alter Zeitstempel müsste durch ein Replay-Fenster abgelehnt werden.",
    erwartet: 422,
    hinweis: "Bekannte Lücke: Die Route aktiviert den Replay-Schutz aktuell nicht (liefert 201). Rot zeigt hier die Lücke, nicht einen Fehler im Testlabor.",
  },
];

interface TestErgebnis {
  laeuft: boolean;
  status: number | null;
  fehler?: string;
}

function hex(buf: ArrayBuffer): string {
  return Array.from(new Uint8Array(buf), (b) => b.toString(16).padStart(2, "0")).join("");
}

// "sha256=" + HMAC-SHA256-Hex über die rohen UTF-8-Bytes des Body-Strings.
async function hmacSignatur(secret: string, body: string): Promise<string> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) throw new Error("Web Crypto ist nur in sicheren Kontexten (HTTPS/localhost) verfügbar.");
  const enc = new TextEncoder();
  const key = await subtle.importKey("raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return "sha256=" + hex(await subtle.sign("HMAC", key, enc.encode(body)));
}

async function webhookSenden(body: string, headers: Record<string, string>): Promise<number> {
  const res = await fetch("/api/webhooks/stoerung", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body,
  });
  return res.status;
}

// Führt einen Testfall aus und liefert den tatsächlichen HTTP-Status.
async function testFallAusfuehren(id: string, secret: string, lauf: string): Promise<number> {
  const payload = (meldungsText: string, extra: Record<string, string> = {}) => ({
    kunde_id: "K-101",
    anlage_id: `TESTLABOR-${lauf}`,
    stoerungscode: "WP-E04",
    meldung: `[Testlabor] ${meldungsText}`,
    zeitstempel: new Date().toISOString(),
    ...extra,
  });
  const key = () => `testlabor-${lauf}-${id}-${neuerKey()}`;

  switch (id) {
    case "secret-falsch":
      return webhookSenden(JSON.stringify(payload("falsches Secret")), { "X-Flowdesk-Secret": `testlabor-falsch-${lauf}`, "X-Idempotency-Key": key() });
    case "code-leer":
      return webhookSenden(JSON.stringify(payload("leerer Code", { stoerungscode: "" })), { "X-Flowdesk-Secret": secret, "X-Idempotency-Key": key() });
    case "gueltig":
      return webhookSenden(JSON.stringify(payload("gültige Meldung")), { "X-Flowdesk-Secret": secret, "X-Idempotency-Key": key() });
    case "duplikat": {
      const body = JSON.stringify(payload("Duplikat"));
      const headers = { "X-Flowdesk-Secret": secret, "X-Idempotency-Key": key() };
      await webhookSenden(body, headers);
      return webhookSenden(body, headers);
    }
    case "hmac-gueltig": {
      const body = JSON.stringify(payload("HMAC gültig"));
      return webhookSenden(body, { "X-Flowdesk-Signature": await hmacSignatur(secret, body), "X-Idempotency-Key": key() });
    }
    case "hmac-manipuliert": {
      const signiert = payload("HMAC original");
      const signatur = await hmacSignatur(secret, JSON.stringify(signiert));
      const veraendert = JSON.stringify({ ...signiert, meldung: "[Testlabor] HMAC manipuliert" });
      return webhookSenden(veraendert, { "X-Flowdesk-Signature": signatur, "X-Idempotency-Key": key() });
    }
    case "replay":
      return webhookSenden(
        JSON.stringify(payload("Zeitstempel 10 min alt", { zeitstempel: new Date(Date.now() - 10 * 60 * 1000).toISOString() })),
        { "X-Flowdesk-Secret": secret, "X-Idempotency-Key": key() },
      );
    default:
      throw new Error(`Unbekannter Testfall: ${id}`);
  }
}

// Tag 05 Fortgeschritten: Anlagen-Filterleiste fuer die 5 Nordwerk-Maschinen
const ANLAGEN_FILTER: { key: string; label: string }[] = [
  { key: "", label: "Alle" },
  { key: "NW-800", label: "NW-800" },
  { key: "SMG-4", label: "SMG-4" },
  { key: "KZ-12", label: "KZ-12" },
  { key: "KD-75", label: "KD-75" },
  { key: "WB-5", label: "WB-5" },
];

function anlageVon(a: { betreff?: string | null; text?: string | null }): string {
  const t = `${a.betreff ?? ""} ${a.text ?? ""}`.toUpperCase();
  if (/NW-[68]00|WP-[EW]\d/.test(t)) return "NW-800";
  if (/SMG-4|\bSM-\d/.test(t)) return "SMG-4";
  if (/KZ-12|KZ-[EW]\d/.test(t)) return "KZ-12";
  if (/KD-[67]5|KD-[EW]\d/.test(t)) return "KD-75";
  if (/WB-[35]|WB-E\d/.test(t)) return "WB-5";
  return "";
}

const ERLEDIGT_STATUS = new Set(["erledigt", "geschlossen", "abgeschlossen"]);

export function App() {
  const [tab, setTab] = useState<"anfragen" | "melden" | "chat" | "freigaben" | "testlabor">("anfragen");
  const [suche, setSuche] = useState("");
  const [meldeSuche, setMeldeSuche] = useState("");
  const [filterStatus, setFilterStatus] = useState("");
  const [filterPrio, setFilterPrio] = useState("");
  const [filterAnlage, setFilterAnlage] = useState("");
  const [secret, setSecret] = useState("");
  const [meldung, setMeldung] = useState({ kunde_id: "", anlage_id: "", stoerungscode: "", meldung: "" });
  const [codeAuswahl, setCodeAuswahl] = useState("");
  const [kundeAuswahl, setKundeAuswahl] = useState("");
  const [meldeInfo, setMeldeInfo] = useState("");
  const [meldeFehler, setMeldeFehler] = useState("");
  const [neueId, setNeueId] = useState("");
  const [sendet, setSendet] = useState(false);
  const [anfragen, setAnfragen] = useState<Anfrage[]>([]);
  const [freigaben, setFreigaben] = useState<Freigabe[]>([]);
  const [frage, setFrage] = useState("");
  const [chatAntwort, setChatAntwort] = useState("");
  const [chatStatus, setChatStatus] = useState("");
  const [quellen, setQuellen] = useState<Quelle[]>([]);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState("");
  const [laedt, setLaedt] = useState(false);
  const [anfragenFehler, setAnfragenFehler] = useState("");
  const [freigabenFehler, setFreigabenFehler] = useState("");
  const [entscheidFehler, setEntscheidFehler] = useState("");
  const [zuletzt, setZuletzt] = useState<Date | null>(null);
  const [testErgebnisse, setTestErgebnisse] = useState<Record<string, TestErgebnis>>({});
  const [testBusy, setTestBusy] = useState(false);
  // KI-Triage-Vorschläge pro Anfrage-ID; bleiben bei datenLaden() erhalten (nur bis Seiten-Reload).
  const [triage, setTriage] = useState<Record<string, TriageZustand>>({});
  const abortRef = useRef<AbortController | null>(null);
  // Idempotency-Key gilt pro Formularinhalt: Wiederholung (z. B. nach Timeout) = gleicher Key, geänderte Eingabe = neuer Key.
  const idemRef = useRef<{ key: string; sig: string } | null>(null);

  const datenLaden = async () => {
    setLaedt(true);
    setAnfragenFehler("");
    setFreigabenFehler("");
    const [anfragenOk, freigabenOk] = await Promise.all([
      ladeListe<Anfrage>("/api/anfragen", setAnfragen, setAnfragenFehler, "Anfragen"),
      ladeListe<Freigabe>("/api/freigaben", setFreigaben, setFreigabenFehler, "Freigaben"),
    ]);
    if (anfragenOk && freigabenOk) setZuletzt(new Date());
    setLaedt(false);
  };

  useEffect(() => {
    datenLaden();
  }, []);

  const gefiltert = useMemo(() => {
    const q = suche.trim().toLowerCase();
    return anfragen
      .filter(
        (a) =>
          (!q || `${a.id} ${a.betreff} ${a.text}`.toLowerCase().includes(q)) &&
          (!filterStatus || a.status === filterStatus) &&
          (!filterPrio || a.prioritaet === filterPrio) &&
          (!filterAnlage || anlageVon(a) === filterAnlage),
      )
      .sort((a, b) => (PRIO_RANG[a.prioritaet] ?? 9) - (PRIO_RANG[b.prioritaet] ?? 9));
  }, [anfragen, suche, filterStatus, filterPrio, filterAnlage]);
  const kritischOffen = useMemo(
    () =>
      anfragen.filter(
        (a) =>
          a.prioritaet === "kritisch" &&
          !ERLEDIGT_STATUS.has(String(a.status ?? "").toLowerCase()) &&
          (!filterAnlage || anlageVon(a) === filterAnlage),
      ).length,
    [anfragen, filterAnlage],
  );
  // Eigene Suche für den Tab "Störung melden": nur Suchbegriff, kein Status-/Prioritätsfilter.
  const meldeGefiltert = useMemo(() => {
    const q = meldeSuche.trim().toLowerCase();
    const treffer = anfragen
      .filter((a) => !q || `${a.id} ${a.betreff} ${a.text}`.toLowerCase().includes(q))
      .sort((a, b) => (PRIO_RANG[a.prioritaet] ?? 9) - (PRIO_RANG[b.prioritaet] ?? 9));
    const sortiert = [...treffer.filter((a) => a.id === neueId), ...treffer.filter((a) => a.id !== neueId)];
    return { anzahl: treffer.length, anzeige: q ? sortiert : sortiert.slice(0, 5) };
  }, [anfragen, meldeSuche, neueId]);
  const statusWerte = useMemo(() => Array.from(new Set(anfragen.map((a) => a.status))), [anfragen]);
  const kundenIds = useMemo(
    () => Array.from(new Set(anfragen.map((a) => a.kunde_id).filter((k): k is string => !!k))).sort(),
    [anfragen],
  );
  const prioWerte = useMemo(
    () => Array.from(new Set([...PRIO_ALLE, ...anfragen.map((a) => a.prioritaet)])),
    [anfragen],
  );

  async function stoerungMelden(e: React.FormEvent) {
    e.preventDefault();
    if (sendet) return;
    setSendet(true);
    setMeldeInfo("");
    setMeldeFehler("");
    try {
      const sig = JSON.stringify(meldung);
      if (!idemRef.current || idemRef.current.sig !== sig) idemRef.current = { key: neuerKey(), sig };
      const res = await fetch("/api/webhooks/stoerung", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Flowdesk-Secret": secret,
          "X-Idempotency-Key": idemRef.current.key,
        },
        body: JSON.stringify({ ...meldung, zeitstempel: new Date().toISOString() }),
      });
      const daten = await res.json().catch(() => ({}));
      if (res.status === 401) setMeldeFehler("Secret ungültig oder fehlt.");
      else if (res.status === 422) setMeldeFehler(`Eingabe unvollständig oder ungültig: ${daten?.detail ?? "bitte Felder prüfen"}`);
      else if (!res.ok) setMeldeFehler(`Fehler vom Backend (HTTP ${res.status}).`);
      else {
        setMeldeInfo(
          daten.duplikat
            ? `Diese Meldung war bereits erfasst: ${daten.anfrage_id} (Duplikat erkannt, nichts doppelt angelegt).`
            : `Störung angelegt: ${daten.anfrage_id} (Priorität ${daten.prioritaet}).`,
        );
        idemRef.current = null;
        setNeueId(daten.anfrage_id ?? "");
        setMeldung({ kunde_id: "", anlage_id: "", stoerungscode: "", meldung: "" });
        setCodeAuswahl("");
        setKundeAuswahl("");
        datenLaden();
      }
    } catch {
      setMeldeFehler("Verbindung zum FlowDesk-Backend fehlgeschlagen.");
    } finally {
      setSendet(false);
    }
  }

  async function triagieren(id: string) {
    if (triage[id]?.laeuft) return;
    setTriage((prev) => ({ ...prev, [id]: { laeuft: true, ergebnis: prev[id]?.ergebnis } }));
    try {
      const res = await fetch(`/api/anfragen/${encodeURIComponent(id)}/triage`, { method: "POST" });
      const daten = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail = typeof daten?.detail === "string" ? daten.detail : "Unbekannter Fehler";
        setTriage((prev) => ({ ...prev, [id]: { laeuft: false, ergebnis: prev[id]?.ergebnis, fehler: `HTTP ${res.status}: ${detail}` } }));
        return;
      }
      setTriage((prev) => ({ ...prev, [id]: { laeuft: false, ergebnis: daten as TriageErgebnis } }));
    } catch {
      setTriage((prev) => ({ ...prev, [id]: { laeuft: false, ergebnis: prev[id]?.ergebnis, fehler: "Keine Verbindung zum Backend." } }));
    }
  }

  async function testAusloesen(ids: string[]) {
    if (testBusy || !secret) return;
    setTestBusy(true);
    const lauf = Date.now().toString(36);
    for (const id of ids) {
      setTestErgebnisse((prev) => ({ ...prev, [id]: { laeuft: true, status: null } }));
      try {
        const status = await testFallAusfuehren(id, secret, lauf);
        setTestErgebnisse((prev) => ({ ...prev, [id]: { laeuft: false, status } }));
      } catch (err: any) {
        const msg = err instanceof TypeError ? "Backend nicht erreichbar." : (err?.message ?? "Unbekannter Fehler.");
        setTestErgebnisse((prev) => ({ ...prev, [id]: { laeuft: false, status: null, fehler: msg } }));
      }
    }
    setTestBusy(false);
    datenLaden();
  }

  async function chatSenden(e: React.FormEvent) {
    e.preventDefault();
    if (!frage.trim() || laeuft) return;
    setLaeuft(true);
    setFehler("");
    setChatAntwort("");
    setQuellen([]);
    setChatStatus("Verbinde mit FlowDesk…");

    const ctrl = new AbortController();
    abortRef.current = ctrl;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ nachrichten: [{ rolle: "kunde", text: frage }] }),
        signal: ctrl.signal,
      });
      if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const teile = buf.split("\n\n");
        buf = teile.pop() || "";
        for (const t of teile) {
          const ev = parseSseChunk(t);
          if (!ev) continue;
          if (ev.typ === "status" && ev.text) setChatStatus(ev.text);
          if (ev.typ === "token" && ev.text) setChatAntwort((prev) => prev + ev.text);
          if (ev.typ === "quellen" && ev.quellen) setQuellen(ev.quellen);
          if (ev.typ === "done") setChatStatus("Antwort abgeschlossen.");
        }
      }
    } catch (err: any) {
      if (err?.name === "AbortError") setChatStatus("Ausgabe abgebrochen.");
      else setFehler("Verbindung zum FlowDesk-Backend fehlgeschlagen.");
    } finally {
      setLaeuft(false);
    }
  }

  async function entscheiden(id: string, status: "freigegeben" | "abgelehnt") {
    setEntscheidFehler("");
    try {
      const res = await fetch(`/api/freigaben/${id}/entscheiden`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status }),
      });
      if (!res.ok) {
        setEntscheidFehler(res.status === 403 ? "Nur die Teamleitung darf Freigaben entscheiden." : `Entscheidung fehlgeschlagen (HTTP ${res.status}).`);
        return;
      }
    } catch {
      setEntscheidFehler("Entscheidung fehlgeschlagen: keine Verbindung zum Backend.");
      return;
    }
    datenLaden();
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div>
          <span className="kicker">NORDWERK SERVICE GMBH · KI ADVANCED II</span>
          <h1>FlowDesk Service-Plattform</h1>
        </div>
        <nav className="tabs" aria-label="Hauptnavigation">
          <button className={tab === "anfragen" ? "active" : ""} aria-current={tab === "anfragen" ? "page" : undefined} onClick={() => setTab("anfragen")}>Anfragen ({anfragen.length})</button>
          <button className={tab === "melden" ? "active" : ""} aria-current={tab === "melden" ? "page" : undefined} onClick={() => setTab("melden")}>Melden & Status</button>
          <button className={tab === "chat" ? "active" : ""} aria-current={tab === "chat" ? "page" : undefined} onClick={() => setTab("chat")}>KI-Chat & Wissen</button>
          <button className={tab === "testlabor" ? "active" : ""} aria-current={tab === "testlabor" ? "page" : undefined} onClick={() => setTab("testlabor")}>Testlabor</button>
          <button className={tab === "freigaben" ? "active" : ""} aria-current={tab === "freigaben" ? "page" : undefined} onClick={() => setTab("freigaben")}>Freigaben ({freigaben.filter((f) => f.status === "offen").length})</button>
        </nav>
      </header>

      <main className="content">
        {tab === "anfragen" && (
          <>
            {anfragenFehler && <p className="notice-err" role="alert">{anfragenFehler}</p>}
            <div className="chat-form">
              <input value={suche} onChange={(e) => setSuche(e.target.value)} placeholder="Filtern nach ID, Betreff oder Text…" aria-label="Anfragen filtern" />
              <select value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)} aria-label="Status filtern">
                <option value="">Alle Status</option>
                {statusWerte.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
              <select value={filterPrio} onChange={(e) => setFilterPrio(e.target.value)} aria-label="Priorität filtern">
                <option value="">Alle Prioritäten</option>
                {prioWerte.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
              <button type="button" onClick={datenLaden} disabled={laedt}>{laedt ? "Lädt…" : "Aktualisieren"}</button>
            </div>
            <div className="anlagen-filter" role="group" aria-label="Nach Anlage filtern">
              {ANLAGEN_FILTER.map((f) => (
                <button
                  key={f.key || "alle"}
                  type="button"
                  className={filterAnlage === f.key ? "active" : ""}
                  aria-pressed={filterAnlage === f.key}
                  onClick={() => setFilterAnlage(f.key)}
                >
                  {f.label}{" "}
                  <span className="anlagen-anzahl">
                    {f.key ? anfragen.filter((a) => anlageVon(a) === f.key).length : anfragen.length}
                  </span>
                </button>
              ))}
              <span className={kritischOffen > 0 ? "kritisch-zaehler alarm" : "kritisch-zaehler"} aria-live="polite">
                {kritischOffen} offene kritische Alarme{filterAnlage ? ` (${filterAnlage})` : ""}
              </span>
            </div>
            <p className="status" role="status" aria-live="polite">
              {gefiltert.length} von {anfragen.length} Anfragen
              {zuletzt && ` · zuletzt aktualisiert um ${zuletzt.toLocaleTimeString("de-DE")}`}
            </p>
            {!laedt && !anfragenFehler && gefiltert.length === 0 && (
              <p className="status">{anfragen.length === 0 ? "Noch keine Anfragen vorhanden." : "Keine Anfragen passen zum Filter."}</p>
            )}
            <section className="grid">
              {gefiltert.map((a) => (
                <article key={a.id} className="card">
                  <div className="meta-row">
                    <span className="badge">{a.id}</span>
                    <span className="status">{a.status}</span>
                    <span className={`prio prio-${a.prioritaet}`}>{a.prioritaet}</span>
                  </div>
                  <h3>{a.betreff}</h3>
                  <AnfrageText text={a.text} />
                  <div className="actions">
                    <button type="button" onClick={() => triagieren(a.id)} disabled={triage[a.id]?.laeuft}>
                      {triage[a.id]?.laeuft ? "Triage läuft…" : triage[a.id]?.ergebnis ? "Erneut triagieren" : "KI-Triage"}
                    </button>
                  </div>
                  {triage[a.id]?.fehler && <p className="notice-err" role="alert">{triage[a.id]?.fehler}</p>}
                  {triage[a.id]?.ergebnis && (
                    <div className="triage" aria-label="KI-Triage-Vorschlag">
                      <div className="meta-row">
                        <span className="badge">{triage[a.id]!.ergebnis!.kategorie}</span>
                        <span className={`prio prio-${triage[a.id]!.ergebnis!.prioritaet}`}>{triage[a.id]!.ergebnis!.prioritaet}</span>
                      </div>
                      <p>{triage[a.id]!.ergebnis!.zusammenfassung}</p>
                      <p className="schritt"><strong>Nächster Schritt:</strong> {triage[a.id]!.ergebnis!.naechster_schritt}</p>
                      <p className="status">
                        Tokens: {triage[a.id]!.ergebnis!.input_tokens} in / {triage[a.id]!.ergebnis!.output_tokens} out · Kosten: ${Number(triage[a.id]!.ergebnis!.kosten_usd).toFixed(6)} · nur Vorschlag
                      </p>
                    </div>
                  )}
                </article>
              ))}
            </section>
          </>
        )}

        {tab === "melden" && (
          <section className="card">
            <h2 className="form-title">Störung melden</h2>
            <form onSubmit={stoerungMelden} className="melde-form">
              <label className="field full">
                <span>Webhook-Secret</span>
                <input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="new-password" required />
                <small>Wird nicht dauerhaft gespeichert und verschwindet beim Neuladen der Seite.</small>
              </label>
              <label className="field">
                <span>Kunde</span>
                <select
                  value={kundeAuswahl}
                  onChange={(e) => {
                    setKundeAuswahl(e.target.value);
                    setMeldung({ ...meldung, kunde_id: e.target.value === "__andere" ? "" : e.target.value });
                  }}
                  required
                >
                  <option value="">Kunde wählen…</option>
                  {kundenIds.map((k) => <option key={k} value={k}>{k}</option>)}
                  <option value="__andere">Andere Kunden-ID…</option>
                </select>
              </label>
              <label className="field">
                <span>Andere Kunden-ID</span>
                <input
                  value={kundeAuswahl === "__andere" ? meldung.kunde_id : ""}
                  onChange={(e) => setMeldung({ ...meldung, kunde_id: e.target.value })}
                  placeholder="z. B. K-101"
                  disabled={kundeAuswahl !== "__andere"}
                  required={kundeAuswahl === "__andere"}
                />
              </label>
              <label className="field">
                <span>Störungscode</span>
                <select
                  value={codeAuswahl}
                  onChange={(e) => {
                    setCodeAuswahl(e.target.value);
                    setMeldung({ ...meldung, stoerungscode: e.target.value === "__sonstig" ? "" : e.target.value });
                  }}
                  required
                >
                  <option value="">Störungscode wählen…</option>
                  <option value="WP-E04">WP-E04</option>
                  <option value="NOT-AUS">NOT-AUS</option>
                  <option value="__sonstig">Sonstiger Code…</option>
                </select>
              </label>
              <label className="field">
                <span>Eigener Störungscode</span>
                <input
                  value={codeAuswahl === "__sonstig" ? meldung.stoerungscode : ""}
                  onChange={(e) => setMeldung({ ...meldung, stoerungscode: e.target.value })}
                  placeholder="z. B. WP-E04"
                  disabled={codeAuswahl !== "__sonstig"}
                  required={codeAuswahl === "__sonstig"}
                />
              </label>
              <label className="field full">
                <span>Anlagen-ID</span>
                <input value={meldung.anlage_id} onChange={(e) => setMeldung({ ...meldung, anlage_id: e.target.value })} placeholder="Kennung der betroffenen Anlage" required />
              </label>
              <label className="field full">
                <span>Meldung</span>
                <textarea rows={4} value={meldung.meldung} onChange={(e) => setMeldung({ ...meldung, meldung: e.target.value })} placeholder="Was ist passiert?" required />
                <small>Bitte keine personenbezogenen Daten (Namen, Telefonnummern, E-Mail-Adressen) eintragen. Die Meldung wird gespeichert.</small>
              </label>
              <div className="form-footer full">
                <div>
                  {meldeInfo && <p className="notice-ok" role="status">{meldeInfo}</p>}
                  {meldeFehler && <p className="notice-err" role="alert">{meldeFehler}</p>}
                </div>
                <button type="submit" disabled={sendet}>{sendet ? "Sende…" : "Störung melden"}</button>
              </div>
            </form>

            <h3 className="form-title">Aktuelle Anfragen</h3>
            {anfragenFehler && <p className="notice-err" role="alert">{anfragenFehler}</p>}
            <div className="chat-form">
              <input value={meldeSuche} onChange={(e) => setMeldeSuche(e.target.value)} placeholder="Filtern nach ID, Betreff oder Text…" aria-label="Gemeldete Störungen filtern" />
              <button type="button" onClick={datenLaden} disabled={laedt}>{laedt ? "Lädt…" : "Aktualisieren"}</button>
            </div>
            <p className="status" role="status" aria-live="polite">
              {meldeGefiltert.anzahl} von {anfragen.length} Anfragen{meldeSuche.trim() ? "" : " (Top 5 ohne Suchbegriff)"}
              {zuletzt && ` · zuletzt aktualisiert um ${zuletzt.toLocaleTimeString("de-DE")}`}
            </p>
            <section className="grid">
              {meldeGefiltert.anzeige.map((a) => (
                <article key={a.id} className="card" style={a.id === neueId ? { outline: "2px solid #2e7d32" } : undefined}>
                  <div className="meta-row">
                    <span className="badge">{a.id}</span>
                    <span className="status">{a.status}{a.id === neueId ? " · neu" : ""}</span>
                    <span className={`prio prio-${a.prioritaet}`}>{a.prioritaet}</span>
                  </div>
                  <h3>{a.betreff}</h3>
                </article>
              ))}
            </section>
          </section>
        )}

        {tab === "chat" && (
          <section className="card">
            <div className="ai-notice">Hinweis gemäß EU AI Act (Art. 50): Du sprichst mit einem KI-gestützten Service-Assistenten. Alle Fachangaben werden mit Quellen belegt.</div>
            <form onSubmit={chatSenden} className="chat-form">
              <input
                value={frage}
                onChange={(e) => setFrage(e.target.value)}
                placeholder="Stelle eine Fachfrage (z. B. Was bedeutet Störungscode WP-E04?)"
                aria-label="Deine Frage an FlowDesk"
              />
              <button type="submit" disabled={laeuft}>Fragen</button>
              {laeuft && <button type="button" className="stop" onClick={() => abortRef.current?.abort()}>Stopp</button>}
            </form>
            {chatStatus && <p className="status">{chatStatus}</p>}
            {fehler && <p className="error" role="alert">{fehler}</p>}
            {chatAntwort && <div className="answer">{chatAntwort}</div>}
            {quellen.length > 0 && (
              <div className="sources">
                <strong>Belegte Quellen:</strong>
                <ul>
                  {quellen.map((q) => (
                    <li key={q.nr}>[{q.nr}] {q.titel} <code>({q.quelle})</code></li>
                  ))}
                </ul>
              </div>
            )}
          </section>
        )}

        {tab === "testlabor" && (
          <section className="card">
            <h2 className="form-title">Testlabor: Störungs-Webhook</h2>
            <div className="ai-notice">
              Diese Tests senden echte Anfragen an <code>POST /api/webhooks/stoerung</code>. Erfolgreiche Fälle legen Testdaten an (Kunde K-101, Anlage <code>TESTLABOR-&lt;Lauf&gt;</code>, Meldung mit Präfix „[Testlabor]“).
            </div>
            <label className="field full">
              <span>Webhook-Secret (geteilt mit „Störung melden“)</span>
              <input type="password" value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="new-password" />
              <small>Wird nicht gespeichert. Ohne Secret sind die Buttons gesperrt.</small>
            </label>
            <div className="actions">
              <button type="button" onClick={() => testAusloesen(TEST_FAELLE.map((f) => f.id))} disabled={!secret || testBusy}>
                {testBusy ? "Läuft…" : "Alle ausführen"}
              </button>
            </div>
            <section className="grid">
              {TEST_FAELLE.map((f, i) => {
                const r = testErgebnisse[f.id];
                const fertig = !!r && !r.laeuft && r.status !== null;
                const ok = fertig && r.status === f.erwartet;
                return (
                  <article key={f.id} className="card">
                    <div className="meta-row">
                      <span className="badge">Fall {i + 1}</span>
                      <span className="status">erwartet: {f.erwartet}</span>
                    </div>
                    <h3>{f.titel}</h3>
                    <p>{f.erklaerung}</p>
                    {f.hinweis && <p className="status">{f.hinweis}</p>}
                    <div className="actions">
                      <button type="button" onClick={() => testAusloesen([f.id])} disabled={!secret || testBusy}>Auslösen</button>
                    </div>
                    {r?.laeuft && <p className="status" role="status">Läuft…</p>}
                    {fertig && (
                      <p className={ok ? "notice-ok" : "notice-err"} role="status">
                        {ok ? "OK" : "Abweichung"}: erwartet {f.erwartet}, tatsächlich {r.status}
                      </p>
                    )}
                    {r?.fehler && <p className="notice-err" role="alert">{r.fehler}</p>}
                  </article>
                );
              })}
            </section>
          </section>
        )}

        {tab === "freigaben" && (
          <section className="grid">
            {freigabenFehler && <p className="notice-err" role="alert">{freigabenFehler}</p>}
            {entscheidFehler && <p className="notice-err" role="alert">{entscheidFehler}</p>}
            {freigaben.length === 0 && <p className="status">Aktuell liegen keine offenen Freigaben vor.</p>}
            {freigaben.map((f) => (
              <article key={f.id} className="card">
                <div className="meta-row">
                  <span className="badge">{f.id} · {f.aktion}</span>
                  <span className="status">{f.status}</span>
                </div>
                <p><strong>Begründung:</strong> {f.begruendung}</p>
                <pre className="code">{f.entwurf}</pre>
                {f.status === "offen" && (
                  <div className="actions">
                    <button onClick={() => entscheiden(f.id, "freigegeben")}>Freigeben</button>
                    <button className="stop" onClick={() => entscheiden(f.id, "abgelehnt")}>Ablehnen</button>
                  </div>
                )}
              </article>
            ))}
          </section>
        )}
      </main>
    </div>
  );
}
