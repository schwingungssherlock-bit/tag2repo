/**
 * Tag 07: FlowDesk MCP-Server (TypeScript · Model Context Protocol über stdio / JSON-RPC 2.0).
 */
import path from "node:path";
import readline from "node:readline";
import { fileURLToPath } from "node:url";
import type { DatabaseSync } from "node:sqlite";
import { verbinden } from "./db.js";
import { ersatzgeraeteSuchen, vertragAbfragen, wissenSuchen, wissenSuchenSchluesselwort } from "./core.js";

export const PROTOCOL_VERSION = "2025-03-26";

export const MCP_TOOLS = [
  {
    name: "vertrag_abfragen",
    description: "Liest SLA-Klasse, Status, Anlagentyp und Ablaufdatum eines Nordwerk-Vertrags (nur Lesen).",
    inputSchema: {
      type: "object",
      properties: { nummer: { type: "string", description: "Vertragsnummer, z. B. VTR-2026-041" } },
      required: ["nummer"],
    },
  },
  {
    name: "wissen_suchen",
    description: "Durchsucht die interne Nordwerk-Wissensbasis nach Störungscodes, SLAs, Wartung und Sicherheitsregeln.",
    inputSchema: {
      type: "object",
      properties: { frage: { type: "string", description: "Suchfrage oder Fehlercode (z. B. WP-E04)" } },
      required: ["frage"],
    },
  },
  {
    name: "ersatzgeraete_suchen",
    description: "Sucht Ersatzteile nach Bezeichnung, Kategorie oder Artikelnummer inkl. Preis und Bestand.",
    inputSchema: {
      type: "object",
      properties: { suchbegriff: { type: "string", description: "z. B. Sensor, RFID, Waermepumpe" } },
      required: ["suchbegriff"],
    },
  },
];

export async function anfrageVerarbeiten(db: DatabaseSync, req: Record<string, any>): Promise<Record<string, any>> {
  const reqId = req.id;
  const method = String(req.method || "");
  const params = req.params || {};

  if (method === "initialize") {
    return {
      jsonrpc: "2.0",
      id: reqId,
      result: {
        protocolVersion: PROTOCOL_VERSION,
        capabilities: { tools: {} },
        serverInfo: { name: "flowdesk-mcp-ts", version: "1.0.0" },
      },
    };
  }

  if (method === "tools/list") {
    return { jsonrpc: "2.0", id: reqId, result: { tools: MCP_TOOLS } };
  }

  if (method === "tools/call") {
    const name = String(params.name || "");
    const args = params.arguments || {};
    let data: unknown;

    if (name === "vertrag_abfragen") {
      data = vertragAbfragen(db, String(args.nummer || ""));
    } else if (name === "wissen_suchen") {
      const frage = String(args.frage || "");
      try {
        data = { treffer: await wissenSuchen(db, frage, 3) };
      } catch {
        data = {
          treffer: wissenSuchenSchluesselwort(frage, 3),
          modus: "schluesselwort_fallback",
          hinweis: "Embedding-Dienst nicht erreichbar – Schlüsselwort-Suche über data/wissen/*.md genutzt.",
        };
      }
    } else if (name === "ersatzgeraete_suchen") {
      data = ersatzgeraeteSuchen(db, String(args.suchbegriff || ""));
    } else {
      return {
        jsonrpc: "2.0",
        id: reqId,
        error: { code: -32602, message: `Unbekanntes MCP-Werkzeug: ${name}` },
      };
    }

    return {
      jsonrpc: "2.0",
      id: reqId,
      result: {
        content: [{ type: "text", text: JSON.stringify(data) }],
        isError: false,
      },
    };
  }

  return {
    jsonrpc: "2.0",
    id: reqId,
    error: { code: -32601, message: `Unbekannte Methode: ${method}` },
  };
}

const entryPfad = process.argv[1] ? path.resolve(process.argv[1]) : "";
if (entryPfad === fileURLToPath(import.meta.url)) {
  if (process.argv.includes("--liste")) {
    console.log(JSON.stringify({ server: "flowdesk-mcp-ts", tools: MCP_TOOLS }, null, 2));
    process.exit(0);
  }

  const db = verbinden();
  const rl = readline.createInterface({ input: process.stdin });
  rl.on("line", async (line) => {
    const raw = line.trim();
    if (!raw) return;
    let req: any;
    try {
      req = JSON.parse(raw);
    } catch {
      return;
    }
    if (req.id === undefined) return;
    const resp = await anfrageVerarbeiten(db, req);
    process.stdout.write(JSON.stringify(resp) + "\n");
  });
}
