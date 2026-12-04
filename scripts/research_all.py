#!/usr/bin/env python3
"""
2021-22 ~ 이번 시즌 전체로 최소 배당 × 베팅 방식 비교 (하루 30만원, 축구 승무패, 경기 전 배당)
방식: TOP1 단폴 / TOP1+2 2폴 / TOP1·2·3 단폴 3개(10만씩) / TOP1+2+3 3폴
배당 그대로 / 0.1 낮게. 결과: docs/research_all.json
"""
import csv, io, json, os, sys
from datetime import datetime
sys.path.insert(0, os.path.dirname(__file__))
from value import KST, UK, fnum, novig, http  # noqa: E402
from update import FD_DIV  # noqa: E402

CAP, STAKE = 2.0, 300000
games = []   # (date, [(pf, b, win) for H,D,A])
for season in ("2122", "2223", "2324", "2425", "2526", "2627"):
    for div in sorted(set(FD_DIV.values())):
        try:
            rows = list(csv.DictReader(io.StringIO(http(f"https://www.football-data.co.uk/mmz4281/{season}/{div}.csv"))))
        except Exception:  # noqa: BLE001
            continue
        for r in rows:
            k = None
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%y %H:%M"):
                try:
                    k = datetime.strptime(f"{r['Date']} {r.get('Time') or '15:00'}", fmt).replace(tzinfo=UK).astimezone(KST)
                    hg, ag = int(float(r["FTHG"])), int(float(r["FTAG"]))
                    break
                except (KeyError, ValueError, TypeError):
                    k = None
            if not k or k.strftime("%Y-%m-%d") >= "2026-12-05":
                continue
            ph = fnum(r, "PSH") or fnum(r, "PPH"); pd = fnum(r, "PSD") or fnum(r, "PPD"); pa = fnum(r, "PSA") or fnum(r, "PPA")
            mh, md, ma = fnum(r, "MaxH"), fnum(r, "MaxD"), fnum(r, "MaxA")
            if not (ph and pd and pa and mh and md and ma):
                continue
            f = novig(ph, pd, pa)
            res = "H" if hg > ag else "D" if hg == ag else "A"
            games.append((k.strftime("%Y-%m-%d"), [(f[0], mh, res == "H"), (f[1], md, res == "D"), (f[2], ma, res == "A")]))
print("games", len(games), flush=True)

out = []
for lo in (1.01, 1.10, 1.15, 1.20, 1.25, 1.30, 1.35, 1.40, 1.50, 1.60, 1.70):
    days = {}
    for dk, opts in games:
        o = [(pf * b - 1, pf, b, w) for pf, b, w in opts if lo <= b < CAP]
        if o:
            ev, pf, b, w = max(o)
            days.setdefault(dk, []).append((pf, ev, b, w))
    for cut in (0.0, 0.1):
        res = {}
        for name in ("TOP1 단폴", "TOP1+2 2폴", "TOP3 단폴×3", "TOP1+2+3 3폴"):
            n = h = 0; prof = 0.0; cur = peak = mdd = 0.0
            for dk in sorted(days):
                t = sorted(days[dk], key=lambda x: (-x[0], -x[1], x[2]))
                need = {"TOP1 단폴": 1, "TOP1+2 2폴": 2, "TOP3 단폴×3": 3, "TOP1+2+3 3폴": 3}[name]
                if len(t) < need:
                    continue
                t = t[:need]
                if name == "TOP3 단폴×3":
                    p = sum(STAKE / 3 * ((x[2] - cut) if x[3] else 0) for x in t) - STAKE
                    win = p > 0
                else:
                    win = all(x[3] for x in t)
                    odd = 1.0
                    for x in t:
                        odd *= (x[2] - cut)
                    p = STAKE * (odd if win else 0) - STAKE
                n += 1; h += win; prof += p
                cur += p; peak = max(peak, cur); mdd = min(mdd, cur - peak)
            res[name] = {"days": n, "hit": round(h / max(n, 1) * 100, 1), "profit": round(prof), "roi": round(prof / max(n * STAKE, 1) * 100, 2), "mdd": round(mdd)}
        out.append({"min": lo, "cut": cut, **res})
        print(lo, cut, {k: (v["roi"], v["profit"]) for k, v in res.items()}, flush=True)
json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "docs", "research_all.json"), "w"), ensure_ascii=False, indent=1)
