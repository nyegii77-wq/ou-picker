#!/usr/bin/env python3
"""가치픽 = 전체픽(history_all)에서 적중확률(피나클 공정확률) 1위 1경기.

프론트 topPicks와 동일 기준으로 정렬: 공정확률(1/fair_odds) 내림차순,
동률이면 EV 내림차순, 그 다음 배당 오름차순 → 맨 위 1개.
history_top1/ 에 날짜별 파일(픽 1개 내장) + index.json 저장.
grade_only.py가 매 채점마다 최신화한다.
"""
import json
import os
import glob
import sys

sys.path.insert(0, os.path.dirname(__file__))
from value import HIST_ALL, DOCS  # noqa: E402

OUT = os.path.join(DOCS, "history_top1")


def top1(picks):
    ps = [p for p in (picks or []) if p.get("fair_odds")]
    if not ps:
        return []
    return sorted(ps, key=lambda p: (-1.0 / p["fair_odds"], -(p.get("ev") or 0), p["best_odds"]))[:1]


def main():
    os.makedirs(OUT, exist_ok=True)
    for p in glob.glob(os.path.join(OUT, "*.json")):
        os.remove(p)

    n = 0
    for p in sorted(glob.glob(os.path.join(HIST_ALL, "*.json"))):
        if p.endswith("index.json"):
            continue
        d = json.load(open(p, encoding="utf-8"))
        t = top1(d.get("picks"))
        if not t:
            continue
        rec = {"date_key": d["date_key"], "date": d.get("date", d["date_key"]), "backtest": bool(d.get("backtest")), "picks": t}
        json.dump(rec, open(os.path.join(OUT, f'{d["date_key"]}.json'), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        n += 1

    index = []
    for p in sorted(glob.glob(os.path.join(OUT, "*.json")), reverse=True):
        if p.endswith("index.json"):
            continue
        index.append(json.load(open(p, encoding="utf-8")))
    json.dump(index, open(os.path.join(OUT, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"가치픽(TOP1) 기록: {n}일")


if __name__ == "__main__":
    main()
