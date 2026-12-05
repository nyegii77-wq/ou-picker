#!/usr/bin/env python3
"""
프로토 지난 기록 백테스트 (베트맨 지난 회차 데이터)
- 가정: D일 경기 픽은 전날 22:30(구매 마감 30분 전)에 나왔다고 봄 → 베트맨에 남은 회차 배당 사용
- 지난 피나클 배당은 구할 수 없어서, 적중 확률은 프로토 오버/언더 배당에서 마진을 뺀 값으로 계산
- 프로토 기준점 오버/언더만, 배당 1.70 이상 2.0 미만, 경기당 확률 높은 쪽 1개 → 날짜별 전 경기 저장, 확률 높은 순 앞 3개가 TOP1~3
- 채점은 베트맨 공식 결과
"""
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from proto import HIST, KST, SPORT, RES_SLOT, proto_rows  # noqa: E402

YEARS = [int(y) for y in os.environ.get("BP_YEARS", "24,25,26").split(",")]
UNTIL = os.environ.get("BP_UNTIL", "2026-12-06")     # 이 날짜부터는 실제 운영
LO, CAP = 1.70, 2.0


def main():
    days, n_rounds = {}, 0
    for yy in YEARS:
        miss = 0
        for rn in range(1, 400):
            gmts = yy * 10000 + rn
            try:
                rows = proto_rows(gmts)
            except Exception as e:  # noqa: BLE001
                print("실패", gmts, repr(e)[:60], flush=True)
                rows = []
            if not rows:
                miss += 1
                if miss >= 6:
                    break
                continue
            miss = 0
            n_rounds += 1
            base = {}
            for r in rows:
                if r.get("betTypNm") in ("승무패", "일반 승무패", "일반 승패") and r.get("mchScore"):
                    base[(r["homeName"], r["awayName"], r["gameDate"])] = r["mchScore"].replace(":", "-")
            for r in rows:
                if r.get("betTypNm") != "일반 언더오버" or str(r.get("gameResult")) not in ("0", "2"):
                    continue
                u, o = r.get("winAllot") or 0, r.get("loseAllot") or 0
                if u <= 1 or o <= 1:
                    continue
                pu = (1 / u) / (1 / u + 1 / o)
                opts = [(pu, "win", u), (1 - pu, "lose", o)]
                opts = [x for x in opts if LO <= x[2] < CAP]
                if not opts:
                    continue
                pf, slot, odd = max(opts, key=lambda x: (x[0], -x[2]))
                k = datetime.fromtimestamp(r["gameDate"] / 1000, KST)
                dk = k.strftime("%Y-%m-%d")
                if dk >= UNTIL:
                    continue
                dl = datetime.fromtimestamp((r.get("endDate") or r["gameDate"]) / 1000, KST)
                L = r.get("winHandi") or 0
                win = RES_SLOT[str(r["gameResult"])] == slot
                days.setdefault(dk, []).append({
                    "sport": SPORT.get(r["itemCode"], (0, r["itemCode"]))[1], "league": r.get("leagueName") or "",
                    "kickoff": k.strftime("%m/%d %H:%M"), "kickoff_unix": int(k.timestamp()), "deadline": dl.strftime("%m/%d %H:%M"),
                    "deadline_unix": int(dl.timestamp()), "home": r["homeName"], "away": r["awayName"], "mkt": "언더오버",
                    "pick": f"언더 {L:g}" if slot == "win" else f"오버 {L:g}", "slot": slot, "best_odds": round(odd, 2),
                    "fair_odds": round(1 / pf, 2), "ev": round((pf * odd - 1) * 100, 1), "gmTs": gmts, "matchSeq": r["matchSeq"],
                    "score": base.get((r["homeName"], r["awayName"], r["gameDate"])),
                    "result": "적중" if win else "미적중", "pnl": round(odd - 1, 4) if win else -1.0, "backtest": True})
            time.sleep(0.3)
        print("year", yy, "rounds so far", n_rounds, flush=True)
    os.makedirs(HIST, exist_ok=True)
    for fn in os.listdir(HIST):          # 예전 백테스트는 지우고 새로
        fp = os.path.join(HIST, fn)
        if fn.endswith(".json") and fn != "index.json":
            try:
                if json.load(open(fp, encoding="utf-8")).get("backtest"):
                    os.remove(fp)
            except (OSError, ValueError):
                pass
    for dk, ps in sorted(days.items()):
        path = os.path.join(HIST, f"{dk}.json")
        if os.path.exists(path):
            continue                     # 실제 운영 기록은 그대로
        top = sorted(ps, key=lambda p: (-1 / p["fair_odds"], -p["ev"], p["best_odds"]))     # 전 경기 (앞 3개 = TOP1~3)
        d = datetime.strptime(dk, "%Y-%m-%d")
        json.dump({"date_key": dk, "date": f"{d:%m월 %d일} ({'월화수목금토일'[d.weekday()]}) 경기", "backtest": True, "picks": top},
                  open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("회차", n_rounds, "날짜", len(days))


if __name__ == "__main__":
    main()
