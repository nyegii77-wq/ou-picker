#!/usr/bin/env python3
"""
매일 유동적 베팅 조합(켈리 배분) 백테스트 — 하루 예산 30만원
- 후보: 피나클 공정 확률 × 업체 최고 배당 − 1 ≥ 2%, 배당 ≤ 2.5, 경기당 1개, 상위 N
- 배분: value.kelly_weights (단폴·2폴·3폴 전부 중 기대 로그잔고 최대)
  설정: base(잔고 = 예산 × base), shrink(기대값을 얼마나 믿을지), N(상위 몇 경기)
- 비교: 고정 구조(단폴3, 2폴x3, 3폴1)
- 학습 2021-23 으로 고르고 검증 2023-26 으로 확인
결과: docs/research5.json
"""
import itertools
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
import research2 as R2  # noqa: E402
from value import kelly_weights  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "research6.json")
TRAIN = {"2122", "2223"}
BUDGET = 300000
CAP, EDGE = 2.5, 0.02


def legs_ret(legs):
    r = 1.0
    for lg in legs:
        r *= (1 + lg["pnl"])
    return r - 1


def fixed(c, mode):
    if mode == "단폴3":
        return [(1 / len(c[:3]), [x]) for x in c[:3]]
    if mode == "3폴1":
        return [(1, c[:3])]
    if mode == "2폴x3":
        t = c[:3]
        if len(t) < 2:
            return [(1, t)]
        cb = list(itertools.combinations(t, 2))
        return [(1 / len(cb), list(x)) for x in cb]
    raise ValueError(mode)


def kelly(c, n, base, shrink, mf=3):
    t = c[:n]
    p = [min(0.97, (1 + x["ev"] * shrink) / x["odds"]) for x in t]
    o = [x["odds"] for x in t]
    return [(w, [t[i] for i in combo]) for combo, w in kelly_weights(p, o, base, iters=150, max_fold=mf) if w > 0.005]


def main():
    recs = R2.collect()
    base_days = defaultdict(list)
    for r in recs:
        best = None
        for b in r["bets"]:
            if not b.get("real") or b["max"] > CAP:
                continue
            ev = b["pin"] * b["max"] - 1
            if best is None or ev > best["ev"]:
                best = {"ev": ev, "pnl": b["pnl_max"], "odds": b["max"], "season": r["season"]}
        if best and best["ev"] >= EDGE:
            base_days[r["date"]].append(best)
    days = {d: sorted(v, key=lambda c: -c["ev"]) for d, v in base_days.items()}

    variants = [("고정", m, None, None, None, None) for m in ("2폴x3", "3폴1")]
    for n, mf, base in ((3, 3, 1000), (4, 3, 1000), (4, 4, 1000), (5, 3, 1000), (5, 4, 1000), (6, 3, 1000),
                        (5, 3, 100), (4, 4, 100)):
        variants.append(("켈리", f"최대{n}경기 {mf}폴까지 base{base}", n, base, 1.0, mf))

    res = []
    for kind, name, n, base, shrink, mf in variants:
        stat = {"train": defaultdict(float), "test": defaultdict(float)}
        curve, folds = [], defaultdict(float)
        for d in sorted(days):
            c = days[d]
            plan = fixed(c, name) if kind == "고정" else kelly(c, n, base, shrink, mf)
            if not plan:
                continue
            k = "train" if c[0]["season"] in TRAIN else "test"
            ws = sum(w for w, _ in plan)
            prof = 0.0
            for w, legs in plan:
                st = BUDGET * w / ws
                prof += st * legs_ret(legs)
                folds[len(legs)] += st
            stat[k]["days"] += 1
            stat[k]["staked"] += BUDGET
            stat[k]["profit"] += prof
            stat[k]["win"] += prof > 0
            if k == "test":
                curve.append(prof)
        peak = cum = mdd = 0.0
        for x in curve:
            cum += x
            peak = max(peak, cum)
            mdd = min(mdd, cum - peak)
        tot = sum(folds.values()) or 1
        row = {"kind": kind, "name": name, "test_mdd": round(mdd),
               "mix": {f"{k}폴": round(v / tot * 100) for k, v in sorted(folds.items())}}
        for k in ("train", "test"):
            s = stat[k]
            row[k] = {"days": int(s["days"]), "profit": round(s["profit"]),
                      "roi": round(s["profit"] / s["staked"] * 100, 2) if s["staked"] else None,
                      "win_days": round(s["win"] / s["days"] * 100, 1) if s["days"] else None}
        res.append(row)
        print(row, flush=True)
    res.sort(key=lambda r: -r["train"]["profit"])
    json.dump({"generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "budget": BUDGET, "cap": CAP, "edge": EDGE,
               "results": res}, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
