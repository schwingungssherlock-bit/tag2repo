/**
 * FlowDesk Datenbankmodul (TypeScript · nutzt eingebautes node:sqlite ab Node 22.13+).
 */
import crypto from "node:crypto";
import fs from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import type { DatabaseSync as DatabaseSyncType } from "node:sqlite";

const require = createRequire(import.meta.url);
const { DatabaseSync } = require("node:sqlite") as { DatabaseSync: typeof DatabaseSyncType };
export type DatabaseSync = DatabaseSyncType;

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const REPO_ROOT = path.resolve(__dirname, "..", "..");
export const DATA_DIR = path.join(REPO_ROOT, "data");

export function dotenvLaden(pfad?: string, override = false): void {
  const target = pfad ?? path.join(REPO_ROOT, ".env");
  if (!fs.existsSync(target)) return;
  for (const rawLine of fs.readFileSync(target, "utf-8").split(/\r?\n/)) {
    let line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    if (line.startsWith("export ")) line = line.slice(7).trim();
    const eq = line.indexOf("=");
    if (eq < 1) continue;
    const key = line.slice(0, eq).trim();
    let val = line.slice(eq + 1).trim();
    if (val.length >= 2 && (val[0] === '"' || val[0] === "'") && val[0] === val[val.length - 1]) {
      val = val.slice(1, -1);
    } else if (val.includes(" #")) {
      val = val.split(" #", 1)[0].trim();
    }
    if (override || process.env[key] === undefined) {
      process.env[key] = val;
    }
  }
}

dotenvLaden(undefined, false);

export function dbPfad(): string {
  dotenvLaden(undefined, false);
  const raw = process.env.FLOWDESK_DB_PFAD || "data/flowdesk.db";
  return path.isAbsolute(raw) ? raw : path.join(REPO_ROOT, raw);
}

export function passwortHashen(passwort: string, salt?: string): string {
  const s = salt ?? crypto.randomBytes(16).toString("hex");
  const dk = crypto.pbkdf2Sync(passwort, s, 60_000, 32, "sha256").toString("hex");
  return `pbkdf2_sha256$${s}$${dk}`;
}

export function passwortPruefen(passwort: string, gespeichert: string): boolean {
  const teile = gespeichert.split("$");
  if (teile.length !== 3) return false;
  const erwartet = teile[2];
  const aktuell = passwortHashen(passwort, teile[1]).split("$")[2];
  return crypto.timingSafeEqual(Buffer.from(aktuell), Buffer.from(erwartet));
}

export function verbinden(pfad?: string): DatabaseSync {
  const target = pfad ?? dbPfad();
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const db = new DatabaseSync(target);
  db.exec("PRAGMA foreign_keys = ON;");
  return db;
}

export function auditSchreiben(
  db: DatabaseSync,
  akteur: string,
  aktion: string,
  ressource: string,
  ergebnis: string,
  details: Record<string, unknown> = {}
): void {
  db.prepare(
    "INSERT INTO audit_log (zeitpunkt, akteur, aktion, ressource, ergebnis, details_json) VALUES (?, ?, ?, ?, ?, ?)"
  ).run(new Date().toISOString(), akteur, aktion, ressource, ergebnis, JSON.stringify(details));
}

export function migrationenAnwenden(db: DatabaseSync): string[] {
  const migDir = path.join(DATA_DIR, "migrationen");
  if (!fs.existsSync(migDir)) return [];
  const vorhanden = new Set(
    (db.prepare("SELECT version FROM schema_version").all() as Array<{ version: string }>).map((r) => r.version)
  );
  const neu: string[] = [];
  for (const name of fs.readdirSync(migDir).filter((f) => f.endsWith(".sql")).sort()) {
    const ver = name.replace(/\.sql$/, "");
    if (vorhanden.has(ver)) continue;
    db.exec(fs.readFileSync(path.join(migDir, name), "utf-8"));
    db.prepare("INSERT INTO schema_version (version, angewendet_am) VALUES (?, ?)").run(ver, new Date().toISOString());
    neu.push(ver);
  }
  return neu;
}

export function resetDatenbank(pfad?: string): DatabaseSync {
  const target = pfad ?? dbPfad();
  if (fs.existsSync(target)) {
    try {
      fs.unlinkSync(target);
    } catch {
      const tmpDb = new DatabaseSync(target);
      tmpDb.exec("PRAGMA foreign_keys = OFF;");
      const tables = tmpDb
        .prepare("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        .all() as Array<{ name: string }>;
      for (const t of tables) tmpDb.exec(`DROP TABLE IF EXISTS "${t.name}";`);
      tmpDb.close();
    }
  }
  const db = verbinden(target);
  db.exec(fs.readFileSync(path.join(DATA_DIR, "schema.sql"), "utf-8"));
  const seed = JSON.parse(fs.readFileSync(path.join(DATA_DIR, "seed", "seed_data.json"), "utf-8"));

  const insK = db.prepare("INSERT INTO kunden (id, firma, ansprechperson, email, standort) VALUES (?, ?, ?, ?, ?)");
  for (const k of seed.kunden) insK.run(k.id, k.firma, k.ansprechperson, k.email, k.standort);

  const insV = db.prepare("INSERT INTO vertraege (id, kunde_id, nummer, sla_klasse, anlage_typ, gueltig_bis, status) VALUES (?, ?, ?, ?, ?, ?, ?)");
  for (const v of seed.vertraege) insV.run(v.id, v.kunde_id, v.nummer, v.sla_klasse, v.anlage_typ, v.gueltig_bis, v.status);

  const insA = db.prepare("INSERT INTO anfragen (id, kunde_id, vertrag_id, quelle, betreff, text, kategorie, prioritaet, status, erstellt_am) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)");
  for (const a of seed.anfragen) insA.run(a.id, a.kunde_id, a.vertrag_id, a.quelle, a.betreff, a.text, a.kategorie, a.prioritaet, a.status, a.erstellt_am);

  const insE = db.prepare("INSERT INTO ersatzgeraete (id, artikel_nr, bezeichnung, kategorie, preis_eur, bestand, kompatibel_mit) VALUES (?, ?, ?, ?, ?, ?, ?)");
  for (const e of seed.ersatzgeraete) insE.run(e.id, e.artikel_nr, e.bezeichnung, e.kategorie, e.preis_eur, e.bestand, e.kompatibel_mit);

  migrationenAnwenden(db);

  const now = new Date().toISOString();
  const pw = passwortHashen("flowdesk-demo");
  const insU = db.prepare("INSERT OR IGNORE INTO benutzer (id, email, name, rolle, kunde_id, passwort_hash, erstellt_am) VALUES (?, ?, ?, ?, ?, ?, ?)");
  insU.run("U-1", "clara.wendt@beispielkunde.example", "Clara Wendt", "kunde", "K-101", pw, now);
  insU.run("U-2", "markus.krause@beispielkunde.example", "Markus Krause", "kunde", "K-102", pw, now);
  insU.run("U-3", "jana.richter@nordwerk-service.example", "Jana Richter", "service", null, pw, now);
  insU.run("U-4", "tobias.brandt@nordwerk-service.example", "Tobias Brandt", "teamleitung", null, pw, now);
  return db;
}

const entryPfad = process.argv[1] ? path.resolve(process.argv[1]) : "";
if (entryPfad === fileURLToPath(import.meta.url) && process.argv.includes("--reset")) {
  const db = resetDatenbank();
  db.close();
  console.log(`FlowDesk TS-Datenbank neu initialisiert: ${dbPfad()}`);
}
