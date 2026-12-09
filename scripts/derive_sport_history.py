#!/usr/bin/env python3
"""종목별 과거기록을 전체픽(history_all)에서 뽑아낸다 (기본: 하키).

전체픽 날짜 파일에서 sport_code가 해당 종목인 픽만 골라
history_<종목>/ 날짜 파일 + index.json(픽 내장)로 저장한다.
가치픽(history_value)과 같은 구조라 프론트에서 그대로 재사용 가능.

사용: python scripts/derive_sport_history.py [sport_code]   (기본 hockey)
grade_only.py가 매 채점 후 호출해서 항상 최신으로 유지한다.
"""
import json
import os
import glob
import sys

sys.path.insert(0, os.path.dirname(__file__))
from value import HIST_ALL, DOCS  # noqa: E402

SPORT = (sys.argv[1] if len(sys.argv) > 1 else "hockey")
OUT = os.path.join(DOCS, f"history_{SPORT}")


def main():
    os.makedirs(OUT, exist_ok=True)
    # 이전 생성분 정리
    for p in glob.glob(os.path.join(OUT, "*.json")):
        os.remove(p)

    n_days = n_picks = 0
    for p in sorted(glob.glob(os.path.join(HIST_ALL, "*.json"))):
        if p.endswith("index.json"):
            continue
        d = json.load(open(p, encoding="utf-8"))
        sp = [x for x in (d.get("picks") or []) if x.get("sport_code") == SPORT]
        if not sp:
            continue
        rec = {"date_key": d["date_key"], "date": d.get("date", d["date_key"]), "backtest": bool(d.get("backtest")), "picks": sp}
        json.dump(rec, open(os.path.join(OUT, f'{d["date_key"]}.json'), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        n_days += 1
        n_picks += len(sp)

    index = []
    for p in sorted(glob.glob(os.path.join(OUT, "*.json")), reverse=True):
        if p.endswith("index.json"):
            continue
        index.append(json.load(open(p, encoding="utf-8")))
    json.dump(index, open(os.path.join(OUT, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{SPORT} 기록: {n_days}일 / {n_picks}픽")


if __name__ == "__main__":
    main()
