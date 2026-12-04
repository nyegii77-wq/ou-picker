#!/usr/bin/env python3
"""최소 배당 기준별 백테스트 (이번 시즌, 축구 승무패, 경기 전 배당). 결과: docs/research_min.json"""
import csv, io, json, os, sys
from datetime import datetime
sys.path.insert(0, os.path.dirname(__file__))
from value import KST, UK, CAP, fnum, novig, settle, http  # noqa: E402
from update import FD_DIV  # noqa: E402

rows = []
for div in sorted(set(FD_DIV.values())):
    try:
        rows += list(csv.DictReader(io.StringIO(http(f"https://www.football-data.co.uk/mmz4281/2627/{div}.csv"))))
    except Exception:  # noqa: BLE001
        pass
out = []
for lo in (1.01, 1.10, 1.20, 1.25, 1.30, 1.35, 1.40, 1.45, 1.50, 1.60, 1.70, 1.80):
    n = h = m = 0
    pnl = 0.0
    days = {}
    for r in rows:
        try:
            k = datetime.strptime(f"{r['Date']} {r.get('Time') or '15:00'}", "%d/%m/%Y %H:%M").replace(tzinfo=UK).astimezone(KST)
            hg, ag = int(float(r["FTHG"])), int(float(r["FTAG"]))
        except (KeyError, ValueError, TypeError):
            continue
        if k.strftime("%Y-%m-%d") >= "2026-12-05":
            continue
        ph, pd, pa = fnum(r, "PPH"), fnum(r, "PPD"), fnum(r, "PPA")
        if not (ph and pd and pa):
            continue
        f = novig(ph, pd, pa)
        opts = [(f[i] * b - 1, key, b) for i, (key, mx) in enumerate((("H", "MaxH"), ("D", "MaxD"), ("A", "MaxA")))
                for b in [fnum(r, mx)] if b and lo <= b < CAP]
        if not opts:
            continue
        ev, key, b = max(opts)
        p = {"key": key, "best_odds": b}
        settle(p, hg, ag)
        pf = dict(zip("HDA", f))[key]
        days.setdefault(k.strftime("%Y-%m-%d"), []).append((pf, ev, b, p["pnl"]))
        n += 1
        pnl += p["pnl"]
        h += p["result"].startswith("적중")
        m += p["result"].startswith("미적중")
    # TOP1+TOP2 2폴더 (예상 적중률 높은 순, 동률이면 기대값↑ → 배당↓)
    pn = ph_ = 0
    pp = 0.0
    for dk, lst in days.items():
        if len(lst) < 2:
            continue
        t = sorted(lst, key=lambda x: (-x[0], -x[1], x[2]))[:2]
        r2 = (1 + t[0][3]) * (1 + t[1][3]) - 1
        pn += 1
        pp += r2
        ph_ += r2 > 0
    # TOP1 단폴더
    t1 = [sorted(lst, key=lambda x: (-x[0], -x[1], x[2]))[0] for lst in days.values() if lst]
    t1n, t1h, t1p = len(t1), sum(1 for x in t1 if x[3] > 0), sum(x[3] for x in t1)
    t1m = sum(1 for x in t1 if x[3] < 0)
    t1c = sum((x[2] - 0.1 if x[3] > 0 else 0) - 1 for x in t1)      # 배당 0.1 낮게 가정
    row = {"top1_days": t1n, "top1_hit": round(t1h / max(t1h + t1m, 1) * 100, 1), "top1_roi": round(t1p / max(t1n, 1) * 100, 2), "top1_roi_cut": round(t1c / max(t1n, 1) * 100, 2), "min": lo, "n": n, "hit": round(h / (h + m) * 100, 1), "roi": round(pnl / n * 100, 2),
           "parlay_days": pn, "parlay_hit": round(ph_ / pn * 100, 1) if pn else None, "parlay_roi": round(pp / pn * 100, 2) if pn else None}
    out.append(row)
    print(row)
json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "docs", "research_min.json"), "w"), indent=1)
