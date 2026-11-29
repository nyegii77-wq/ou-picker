#!/usr/bin/env python3
"""
가치 픽 베팅 구조 최적화 (하루 예산 30만원 고정)
- 후보: 피나클(실제 배당) 공정 확률 × 업체 최고 배당 − 1 ≥ 기대값 기준, 배당 상한 이하, 경기당 1개
- 구조: 단폴(1·2·3·5·전부), 2폴 1개, 3폴 1개, 상위3 2폴 3개(라운드로빈), 단폴+2폴 혼합, 기대값 비례 단폴
- 학습 2021-23 / 검증 2023-26
결과: docs/research4.json
"""
import itertools
import json
import os
import sys
from collections import defaultdict
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
import research2 as R2  # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "research4.json")
TRAIN = {"2122", "2223"}
BUDGET = 300000


def legs_ret(legs):
    r = 1.0
    for lg in legs:
        r *= (1 + lg["pnl"])
    return r - 1


def day_plan(cands, mode):
    """cands: 기대값 내림차순. 반환: [(배당 비율 가중치, [다리...]), ...]"""
    if not cands:
        return []
    if mode in ("단폴1", "단폴2", "단폴3", "단폴5", "단폴전부"):
        n = {"단폴1": 1, "단폴2": 2, "단폴3": 3, "단폴5": 5, "단폴전부": 99}[mode]
        top = cands[:n]
        return [(1, [c]) for c in top]
    if mode == "기대값비례단폴3":
        top = cands[:3]
        return [(max(c["ev"], 0.001) / max(c["odds"] - 1, 0.05), [c]) for c in top]   # 켈리 비례
    if mode == "2폴1":
        return [(1, cands[:2])] if len(cands) >= 2 else [(1, cands[:1])]
    if mode == "3폴1":
        return [(1, cands[:3])] if len(cands) >= 3 else ([(1, cands[:2])] if len(cands) == 2 else [(1, cands[:1])])
    if mode == "2폴x3(상위3)":
        top = cands[:3]
        if len(top) < 2:
            return [(1, top)]
        return [(1, list(c)) for c in itertools.combinations(top, 2)]
    if mode == "단폴3+2폴1":
        top = cands[:3]
        plan = [(1, [c]) for c in top]
        if len(top) >= 2:
            plan.append((1, top[:2]))
        return plan
    if mode == "2폴x2(상위4)":
        top = cands[:4]
        if len(top) < 2:
            return [(1, top)]
        return [(1, top[i:i + 2]) for i in range(0, len(top) - len(top) % 2, 2)] or [(1, top)]
    raise ValueError(mode)


def main():
    recs = R2.collect()
    modes = ["단폴1", "단폴2", "단폴3", "단폴5", "단폴전부", "기대값비례단폴3", "2폴1", "3폴1", "2폴x3(상위3)", "단폴3+2폴1", "2폴x2(상위4)"]
    res = []
    for cap in (2.0, 2.5, 3.0):
        base = defaultdict(list)
        for r in recs:
            best = None
            for b in r["bets"]:
                if not b.get("real") or b["max"] > cap:
                    continue
                ev = b["pin"] * b["max"] - 1
                if best is None or ev > best["ev"]:
                    best = {"ev": ev, "pnl": b["pnl_max"], "odds": b["max"], "season": r["season"]}
            if best:
                base[r["date"]].append(best)
        for edge in (0.01, 0.02, 0.03, 0.04):
            days = {d: sorted([c for c in lst if c["ev"] >= edge], key=lambda c: -c["ev"]) for d, lst in base.items()}
            for mode in modes:
                stat = {"train": defaultdict(float), "test": defaultdict(float)}
                months = defaultdict(float)
                curve = []
                for d in sorted(days):
                    plan = day_plan(days[d], mode)
                    if not plan:
                        continue
                    se = days[d][0]["season"]
                    k = "train" if se in TRAIN else "test"
                    wsum = sum(w for w, _ in plan)
                    prof = 0.0
                    for w, legs in plan:
                        stake = BUDGET * w / wsum
                        prof += stake * legs_ret(legs)
                    stat[k]["days"] += 1
                    stat[k]["staked"] += BUDGET
                    stat[k]["profit"] += prof
                    stat[k]["win_days"] += prof > 0
                    if k == "test":
                        months[d[:7]] += prof
                        curve.append(prof)
                # 검증 구간 최대 낙폭
                peak = cum = mdd = 0.0
                for p in curve:
                    cum += p
                    peak = max(peak, cum)
                    mdd = min(mdd, cum - peak)
                row = {"cap": cap, "edge": edge, "mode": mode}
                for k in ("train", "test"):
                    s = stat[k]
                    row[k] = {"days": int(s["days"]), "profit": round(s["profit"]), "roi": round(s["profit"] / s["staked"] * 100, 2) if s["staked"] else None,
                              "win_days": round(s["win_days"] / s["days"] * 100, 1) if s["days"] else None}
                row["test_mdd"] = round(mdd)
                row["test_losing_months"] = round(sum(1 for v in months.values() if v < 0) / len(months) * 100) if months else None
                res.append(row)
    ok = [r for r in res if r["train"]["days"] >= 100 and r["test"]["days"] >= 100 and r["train"]["roi"] > 0 and r["test"]["roi"] > 0]
    ok.sort(key=lambda r: -min(r["train"]["profit"] / max(r["train"]["days"], 1), r["test"]["profit"] / max(r["test"]["days"], 1)))
    json.dump({"generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "budget": BUDGET, "ranked": ok[:40], "all": res},
              open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for r in ok[:20]:
        print(r)


if __name__ == "__main__":
    main()
