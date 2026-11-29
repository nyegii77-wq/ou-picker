#!/usr/bin/env python3
"""
가치 픽 최적화: 하루 몇 경기 · 단폴더 vs 2폴더 · 기대값 기준 · 배당 상한
- 피나클 배당이 실제로 있는 경기만 사용 (Betfair 대체 제외)
- 학습 2021-23 / 검증 2023-25(+피나클 있는 2025-26 경기)
"""
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
import research2 as R2  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "research3.json")
TRAIN = {"2122", "2223"}


def main():
    recs = R2.collect()
    seasons_real = defaultdict(int)
    for r in recs:
        if any(b.get("real") for b in r["bets"]):
            seasons_real[r["season"]] += 1
    print("피나클 실제 배당 경기 수:", dict(seasons_real))
    res = []
    BOOK = os.environ.get("BOOK", "max")
    for cap in (2.0, 2.5, 3.0, 4.0):
        base = []
        for r in recs:
            best = None
            for b in r["bets"]:
                if not b.get("real") or b[BOOK] > cap:
                    continue
                ev = b["pin"] * b[BOOK] - 1
                if best is None or ev > best[0]:
                    best = (ev, b["pnl_" + BOOK], b[BOOK])
            if best:
                base.append((r["date"], r["season"], best[0], best[1], best[2]))
        for edge in (-0.03, -0.02, -0.01, 0.0, 0.01, 0.02, 0.03, 0.04, 0.06):
            by = defaultdict(list)
            for d, se, ev, pnl, o in base:
                if ev >= edge:
                    by[d].append((ev, pnl, se, o))
            for n in (1, 2, 3, 5, 99):
                for mode in ("단폴더", "2폴더"):
                    if mode == "2폴더" and n != 2:
                        continue
                    stats = {"train": [0, 0.0, 0], "test": [0, 0.0, 0]}
                    per_season = defaultdict(lambda: [0, 0.0])
                    for d, lst in by.items():
                        lst.sort(key=lambda t: -t[0])
                        top = lst[:n]
                        if mode == "단폴더":
                            items = [(pnl, se, pnl > 0) for ev, pnl, se, o in top]
                        else:
                            if len(top) < 2:
                                continue
                            ret = (1 + top[0][1]) * (1 + top[1][1]) - 1
                            items = [(ret, top[0][2], ret > 0)]
                        for pnl, se, win in items:
                            k = "train" if se in TRAIN else "test"
                            stats[k][0] += 1
                            stats[k][1] += pnl
                            stats[k][2] += win
                            per_season[se][0] += 1
                            per_season[se][1] += pnl
                    row = {"cap": cap, "edge": edge, "n_per_day": n, "mode": mode}
                    for k in ("train", "test"):
                        c, p, w = stats[k]
                        row[k] = {"bets": c, "profit": round(p, 1), "roi": round(p / c * 100, 2) if c else None,
                                  "win": round(w / c * 100, 1) if c else None}
                    row["seasons"] = {s: {"bets": v[0], "roi": round(v[1] / v[0] * 100, 1) if v[0] else None}
                                      for s, v in sorted(per_season.items())}
                    res.append(row)
    for r in res:
        r["book"] = BOOK
    robust = [r for r in res if r["train"]["bets"] >= 150 and r["test"]["bets"] >= 150
              and r["train"]["roi"] > 0 and r["test"]["roi"] > 0
              and all((v["roi"] or -1) > 0 for v in r["seasons"].values() if v["bets"] >= 30)]
    robust.sort(key=lambda r: -min(r["train"]["roi"], r["test"]["roi"]))
    OUT2 = OUT.replace(".json", f"_{BOOK}.json")
    out = {"book": BOOK, "generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "real_pin": dict(seasons_real),
           "robust": robust[:40], "all": res}
    json.dump(out, open(OUT2, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in robust[:15]:
        print(r)


if __name__ == "__main__":
    main()
