/**
 * SSE-Parser für FlowDesk Kundenchat (Tag 11 – Standard & Fortgeschritten).
 */
export interface Quelle {
  nr: number;
  quelle: string;
  titel: string;
  score: number;
}

export interface StreamEvent {
  typ: "status" | "token" | "quellen" | "done" | "fehler";
  text?: string;
  quellen?: Quelle[];
}

export function parseSseChunk(rawLine: string): StreamEvent | null {
  const line = rawLine.trim();
  if (!line.startsWith("data:")) return null;
  const payload = line.slice(5).trim();
  if (payload === "[DONE]") return { typ: "done" };
  try {
    return JSON.parse(payload) as StreamEvent;
  } catch {
    return { typ: "fehler", text: "Ungültiges Stream-Paket empfangen." };
  }
}
