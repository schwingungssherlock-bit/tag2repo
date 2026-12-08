import { describe, expect, it } from "vitest";
import { parseSseChunk } from "../src/chatStream";

describe("tag11: FlowDesk Chat SSE-Parser", () => {
  it("erkennt Token-Chunks korrekt", () => {
    const ev = parseSseChunk('data: {"typ":"token","text":"Hallo "}');
    expect(ev?.typ).toBe("token");
    expect(ev?.text).toBe("Hallo ");
  });

  it("erkennt Quellen-Events und [DONE]", () => {
    const q = parseSseChunk('data: {"typ":"quellen","quellen":[{"nr":1,"quelle":"02.md","titel":"WP","score":0.9}]}');
    expect(q?.typ).toBe("quellen");
    expect(q?.quellen?.length).toBe(1);
    expect(parseSseChunk("data: [DONE]")?.typ).toBe("done");
  });

  it("liefert bei defektem JSON ein Fehler-Event statt abzustürzen", () => {
    const err = parseSseChunk("data: {kaputt");
    expect(err?.typ).toBe("fehler");
  });
});
