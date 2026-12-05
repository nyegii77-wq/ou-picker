#!/usr/bin/env python3
"""가치픽(EV>=+2%) 과거기록을 전체픽(history_all)에서 파생.

전체픽은 '경기마다 EV 최고 옵션 1개'라, 그 옵션의 EV가 +2% 이상이면
그게 곧 그 경기의 가치픽이다(값이 동일). 그래서 history_all의 각 날짜에서
ev>=2.0인 픽만 추려 history_value 날짜 파일로 쓴다.

- 실제 운영 기록(backtest=false)은 value.py가 만든 것이므로 덮지 않는다.
- grade()가 history_value/index.json을 날짜 파일에서 재생성하므로,
  index뿐 아니라 '날짜 파일'을 반드시 써야 과거가 유지된다.
"""
import json
import os
import glob
import sys

sys.path.insert(0, os.path.dirname(__file__))
from value import HIST, HIST_ALL  # noqa: E402  (history_value, history_all)

EDGE = float(os.environ.get("VALUE_EDGE", "2.0"))   # %


def main():
    os.makedirs(HIST, exist_ok=True)
    # 이미 있는 실제(비백테스트) 가치픽 날짜는 보존
    real = set()
    for p in glob.glob(os.path.join(HIST, "*.json")):
        if p.endswith("index.json"):
            continue
        try:
            if not json.load(open(p, encoding="utf-8")).get("backtest"):
                real.add(os.path.basename(p)[:-5])
        except (OSError, ValueError):
            pass
    # 예전에 파생해둔 백테스트 날짜 파일은 지우고 새로
    for p in glob.glob(os.path.join(HIST, "*.json")):
        if p.endswith("index.json"):
            continue
        try:
            if json.load(open(p, encoding="utf-8")).get("backtest"):
                os.remove(p)
        except (OSError, ValueError):
            pass

    n_days = n_picks = 0
    for p in sorted(glob.glob(os.path.join(HIST_ALL, "*.json"))):
        if p.endswith("index.json"):
            continue
        d = json.load(open(p, encoding="utf-8"))
        dk = d["date_key"]
        if dk in real:
            continue
        vp = [x for x in (d.get("picks") or []) if (x.get("ev") or 0) >= EDGE]
        if not vp:
            continue
        rec = {"date_key": dk, "date": d.get("date", dk), "backtest": bool(d.get("backtest")), "picks": vp}
        json.dump(rec, open(os.path.join(HIST, f"{dk}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        n_days += 1
        n_picks += len(vp)

    # index.json 즉시 재생성 (grade()도 이후 같은 내용으로 다시 씀)
    index = []
    for p in sorted(glob.glob(os.path.join(HIST, "*.json")), reverse=True):
        if p.endswith("index.json"):
            continue
        index.append(json.load(open(p, encoding="utf-8")))
    json.dump(index, open(os.path.join(HIST, "index.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"가치픽 파생: 백테스트 {n_days}일 / 실제 {len(real)}일 / 가치픽 {n_picks}개")


if __name__ == "__main__":
    main()
