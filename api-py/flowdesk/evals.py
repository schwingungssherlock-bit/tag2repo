"""CLI für Triage-Eval (make eval-py)."""
from __future__ import annotations

import json
import sys
from .triage import triage_eval_ausfuehren

if __name__ == "__main__":
    res = triage_eval_ausfuehren()
    print(json.dumps(res, indent=2, ensure_ascii=False))
    sys.exit(0 if res["genauigkeit_gesamt"] >= 0.85 else 1)
