#!/usr/bin/env /usr/bin/python3
"""Leaderboard from results.json: per-variant score (MATCH +1 / MISS -1 / ERROR -2),
i.e. how well each rendering strategy preserves the recognizable subject."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    results = json.loads((HERE / "results.json").read_text())
    rows = []
    for v, items in results.items():
        n = len(items)
        m = sum(1 for r in items if r["verdict"] == "MATCH")
        miss = sum(1 for r in items if r["verdict"] == "MISS")
        err = sum(1 for r in items if r["verdict"] == "ERROR")
        total = sum(r["score"] for r in items)
        rows.append((total / n, total, m, miss, err, n, v))
    rows.sort(reverse=True)

    print(f"\n  RENDERING QUALITY  (MATCH +1 / MISS -1 / ERROR -2 vs the model's reading")
    print(f"  of the ORIGINAL; higher = better subject preservation)\n")
    print(f"  {'variant':<16} {'score/img':>9}  {'MATCH':>5} {'MISS':>5} {'ERR':>5}   bar")
    print(f"  {'-'*16} {'-'*9}  {'-'*5} {'-'*5} {'-'*5}   {'-'*22}")
    for avg, total, m, miss, err, n, v in rows:
        fill = round((avg + 2) / 3 * 22)            # map [-2,+1] -> [0,22]
        bar = "#" * fill
        print(f"  {v:<16} {avg:>+9.2f}  {m:>5} {miss:>5} {err:>5}   {bar:<22} ({total:+d}/{n})")
    print()
    (HERE / "leaderboard.json").write_text(json.dumps(
        {v: {"score_per_img": a, "total": t, "match": m, "miss": ms, "error": e, "n": n}
         for a, t, m, ms, e, n, v in rows}, indent=2))


if __name__ == "__main__":
    main()
