"""CLI für Qualitäts-Gate, Angriffe & Trace-Kennzahlen (make gate-py / angriffe-py / kennzahlen-py)."""
from __future__ import annotations

import argparse
import json
import sys
from .db import verbinden
from .team import angriffe_pruefen, qualitaets_gate, trace_kennzahlen

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--angriffe", action="store_true")
    p.add_argument("--kennzahlen", action="store_true")
    args = p.parse_args()
    conn = verbinden()
    try:
        if args.angriffe:
            out = angriffe_pruefen(conn)
            print(json.dumps(out, indent=2, ensure_ascii=False))
            sys.exit(0 if out["quote"] >= 1.0 else 1)
        if args.kennzahlen:
            print(json.dumps(trace_kennzahlen(), indent=2, ensure_ascii=False))
            sys.exit(0)
        gate = qualitaets_gate(conn)
        print(json.dumps(gate, indent=2, ensure_ascii=False))
        sys.exit(0 if gate["bestanden"] else 1)
    finally:
        conn.close()
