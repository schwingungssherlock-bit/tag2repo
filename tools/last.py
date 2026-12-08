"""Einfacher Lasttest für FlowDesk Staging / Dev-Server (Tag 13)."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import statistics
import time
import urllib.error
import urllib.request


def send_one(url: str, idx: int) -> tuple[int, float]:
    t0 = time.perf_counter()
    req = urllib.request.Request(
        f"{url.rstrip('/')}/api/chat",
        data=json.dumps({"nachrichten": [{"rolle": "kunde", "text": f"Was bedeutet WP-E04? (#{idx})"}]}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
            return resp.status, (time.perf_counter() - t0) * 1000
    except urllib.error.HTTPError as e:
        return e.code, (time.perf_counter() - t0) * 1000
    except Exception:
        return 0, (time.perf_counter() - t0) * 1000


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:8088")
    p.add_argument("--anfragen", type=int, default=40)
    p.add_argument("--gleichzeitig", type=int, default=6)
    args = p.parse_args()

    codes: dict[int, int] = {}
    zeiten: list[float] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.gleichzeitig) as ex:
        for status, ms in ex.map(lambda i: send_one(args.url, i), range(1, args.anfragen + 1)):
            codes[status] = codes.get(status, 0) + 1
            zeiten.append(ms)

    print(f"Lasttest gegen {args.url}: {args.anfragen} Anfragen (gleichzeitig={args.gleichzeitig})")
    print("Statuscodes:", json.dumps(codes, sort_keys=True))
    print(f"Median: {statistics.median(zeiten):.1f} ms · Max: {max(zeiten):.1f} ms")


if __name__ == "__main__":
    main()
