#!/usr/bin/env python3
"""
전체픽 지난 기록 백테스트 (2021-22 시즌 ~ 실시간 운영 첫날 전날)
- 가정: D일 경기 픽은 D-1일 23:00(KST) 전에 나왔다고 봄 → football-data의 경기 전 배당(시가 수집분) 사용
- 실시간 build()과 동일하게 세 마켓 비교: 승무패(1X2) + 오버언더 2.5 + 아시안 핸디
  · 1X2   = 피나클 PSH/PSD/PSA(없으면 PPH/PPD/PPA) vs 최고배당 MaxH/MaxD/MaxA
  · 오버언더 = 피나클 P>2.5/P<2.5 vs 최고배당 Max>2.5/Max<2.5
  · 핸디   = 피나클 PAHH/PAHA(라인 AHh) vs 최고배당 MaxAHH/MaxAHA, 쿼터(±0.25/0.75) 제외
- 경기마다: 피나클 공정확률 × 업체 최고배당(Max) − 1 이 가장 큰 옵션 1개, 배당 1.70 이상 2.0 미만
- ESPN 미중계 하위 리그(EC/SC2/SC3)는 제외
- 결과도 같은 파일의 실제 스코어로 채점. 기록에 backtest 표시
"""
import csv
import io
import json
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from value import (HIST_ALL, KST, UK, CAP, MIN_ODDS, EXCLUDE_DIV, LEAGUE_KO,  # noqa: E402
                   fnum, novig, settle, quarter, fmt_line, http)
from update import FD_DIV  # noqa: E402

SEASONS = os.environ.get("BF_SEASONS", "2122,2223,2324,2425,2526,2627").split(",")
FIRST_LIVE = os.environ.get("BF_UNTIL", "2026-12-05")      # 이 날짜부터는 실제 운영 기록


def main():
    days = {}
    for season, div in [(se, dv) for se in SEASONS for dv in sorted(set(FD_DIV.values()))]:
        if div in EXCLUDE_DIV:        # ESPN 미중계 하위 리그 제외
            continue
        try:
            rows = list(csv.DictReader(io.StringIO(http(f"https://www.football-data.co.uk/mmz4281/{season}/{div}.csv"))))
        except Exception as e:  # noqa: BLE001
            print("건너뜀", season, div, repr(e)[:80])
            continue
        n = 0
        for r in rows:
            k = None
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M"):
                try:
                    k = datetime.strptime(f"{r['Date']} {r.get('Time') or '15:00'}", fmt).replace(tzinfo=UK).astimezone(KST)
                    hg, ag = int(float(r["FTHG"])), int(float(r["FTAG"]))
                    break
                except (KeyError, ValueError, TypeError):
                    k = None
            if not k:
                continue
            dk = k.strftime("%Y-%m-%d")
            if dk >= FIRST_LIVE:
                continue
            opts = []
            # 1X2 (승무패)
            ph = fnum(r, "PSH") or fnum(r, "PPH")
            pd = fnum(r, "PSD") or fnum(r, "PPD")
            pa = fnum(r, "PSA") or fnum(r, "PPA")
            if ph and pd and pa:
                f = novig(ph, pd, pa)
                for lab, key, pf, po, mx in (("홈승", "H", f[0], ph, "MaxH"), ("무승부", "D", f[1], pd, "MaxD"), ("원정승", "A", f[2], pa, "MaxA")):
                    opts.append({"mkt": "1X2", "pick": lab, "key": key, "line": None, "pf": pf, "po": po, "best": fnum(r, mx)})
            # 오버언더 2.5
            po_o, po_u = fnum(r, "P>2.5"), fnum(r, "P<2.5")
            if po_o and po_u:
                f = novig(po_o, po_u)
                opts.append({"mkt": "OU", "pick": "오버 2.5", "key": "O", "line": None, "pf": f[0], "po": po_o, "best": fnum(r, "Max>2.5")})
                opts.append({"mkt": "OU", "pick": "언더 2.5", "key": "U", "line": None, "pf": f[1], "po": po_u, "best": fnum(r, "Max<2.5")})
            # 아시안 핸디
            try:
                ahh = float(r.get("AHh") or "")
            except ValueError:
                ahh = None
            pah_h, pah_a = fnum(r, "PAHH"), fnum(r, "PAHA")
            if ahh is not None and pah_h and pah_a:
                f = novig(pah_h, pah_a)
                opts.append({"mkt": "AH", "pick": f"홈 {fmt_line(ahh)}", "key": "AHH", "line": ahh, "pf": f[0], "po": pah_h, "best": fnum(r, "MaxAHH")})
                opts.append({"mkt": "AH", "pick": f"원정 {fmt_line(-ahh)}", "key": "AHA", "line": -ahh, "pf": f[1], "po": pah_a, "best": fnum(r, "MaxAHA")})
            good = []
            for o in opts:
                b = o["best"]
                if not b or b < MIN_ODDS or b >= CAP or quarter(o["key"], o["line"]):
                    continue
                o["ev"] = o["pf"] * b - 1
                good.append(o)
            if not good:
                continue
            o = max(good, key=lambda x: x["ev"])
            p = {"div": div, "league": LEAGUE_KO.get(div, div), "kickoff": k.strftime("%m/%d %H:%M"), "kickoff_unix": int(k.timestamp()),
                 "date_uk": r["Date"], "home": r["HomeTeam"], "away": r["AwayTeam"], "mkt": o["mkt"], "pick": o["pick"], "key": o["key"], "line": o["line"],
                 "best_odds": round(o["best"], 2), "pin_odds": round(o["po"], 3), "fair_odds": round(1 / o["pf"], 2), "ev": round(o["ev"] * 100, 1),
                 "backtest": True, "_espn_tried": True}
            settle(p, hg, ag)
            days.setdefault(dk, []).append(p)
            n += 1
        print(season, div, n)
    os.makedirs(HIST_ALL, exist_ok=True)
    # 예전 백테스트 기록은 지우고 새로 (기준이 바뀌면 날짜 자체가 사라질 수 있어서)
    for fn in os.listdir(HIST_ALL):
        if fn.endswith(".json") and fn != "index.json":
            fp = os.path.join(HIST_ALL, fn)
            try:
                if json.load(open(fp, encoding="utf-8")).get("backtest"):
                    os.remove(fp)
            except (OSError, ValueError):
                pass
    for dk, ps in sorted(days.items()):
        path = os.path.join(HIST_ALL, f"{dk}.json")
        if os.path.exists(path) and not json.load(open(path, encoding="utf-8")).get("backtest"):
            continue          # 실제 운영 기록은 덮지 않음
        d = datetime.strptime(dk, "%Y-%m-%d")
        rec = {"date_key": dk, "date": f"{d:%m월 %d일} ({'월화수목금토일'[d.weekday()]}) 경기", "backtest": True,
               "picks": sorted(ps, key=lambda p: p["kickoff_unix"])}
        json.dump(rec, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("날짜", len(days), "경기", sum(len(v) for v in days.values()))


if __name__ == "__main__":
    main()
