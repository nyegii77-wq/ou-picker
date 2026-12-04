#!/usr/bin/env python3
"""
지금 전체픽 방식 시즌별 백테스트 (2021-22 ~ 2026-27, 축구 승무패)
- 경기마다: 피나클 공정확률(PS* 또는 PP*) × 업체 최고배당(Max) − 1 이 가장 큰 옵션, 배당 1.25 이상 2.0 미만
- 하루 TOP1 단폴더 / TOP1+TOP2 2폴더 (30만원), 배당 그대로 / 0.1 낮게
결과: docs/research_seasons.json
"""
import csv, io, json, os, sys
from datetime import datetime
sys.path.insert(0, os.path.dirname(__file__))
from value import KST, UK, fnum, novig, http  # noqa: E402
from update import FD_DIV  # noqa: E402

LO, CAP, STAKE = 1.25, 2.0, 300000
out = []
for season in ("2122", "2223", "2324", "2425", "2526", "2627"):
    days = {}
    for div in sorted(set(FD_DIV.values())):
        try:
            rows = list(csv.DictReader(io.StringIO(http(f"https://www.football-data.co.uk/mmz4281/{season}/{div}.csv"))))
        except Exception:  # noqa: BLE001
            continue
        for r in rows:
            try:
                k = datetime.strptime(f"{r['Date']} {r.get('Time') or '15:00'}", "%d/%m/%Y %H:%M").replace(tzinfo=UK).astimezone(KST)
                hg, ag = int(float(r["FTHG"])), int(float(r["FTAG"]))
            except (KeyError, ValueError, TypeError):
                try:
                    k = datetime.strptime(f"{r['Date']} {r.get('Time') or '15:00'}", "%d/%m/%y %H:%M").replace(tzinfo=UK).astimezone(KST)
                    hg, ag = int(float(r["FTHG"])), int(float(r["FTAG"]))
                except (KeyError, ValueError, TypeError):
                    continue
            if k.strftime("%Y-%m-%d") >= "2026-12-05":
                continue
            ph = fnum(r, "PSH") or fnum(r, "PPH"); pd = fnum(r, "PSD") or fnum(r, "PPD"); pa = fnum(r, "PSA") or fnum(r, "PPA")
            if not (ph and pd and pa):
                continue
            f = novig(ph, pd, pa)
            res = "H" if hg > ag else "D" if hg == ag else "A"
            opts = []
            for i, (key, mx) in enumerate((("H", "MaxH"), ("D", "MaxD"), ("A", "MaxA"))):
                b = fnum(r, mx)
                if b and LO <= b < CAP:
                    opts.append((f[i] * b - 1, f[i], b, key == res))
            if opts:
                ev, pf, b, win = max(opts)
                days.setdefault(k.strftime("%Y-%m-%d"), []).append((pf, ev, b, win))
    row = {"season": season, "days": len(days)}
    for cut in (0.0, 0.1):
        s1 = n1 = h1 = 0; s2 = n2 = h2 = 0; cur = peak = mdd = 0
        for dk in sorted(days):
            t = sorted(days[dk], key=lambda x: (-x[0], -x[1], x[2]))
            a = t[0]
            n1 += 1; h1 += a[3]; s1 += STAKE * ((a[2] - cut) if a[3] else 0) - STAKE
            if len(t) >= 2:
                b = t[1]
                w = a[3] and b[3]
                p = STAKE * ((a[2] - cut) * (b[2] - cut) if w else 0) - STAKE
                n2 += 1; h2 += w; s2 += p
                cur += p; peak = max(peak, cur); mdd = min(mdd, cur - peak)
        tag = "" if cut == 0 else "_cut"
        row.update({f"top1_hit{tag}": round(h1 / n1 * 100, 1), f"top1_profit{tag}": round(s1), f"top1_roi{tag}": round(s1 / (n1 * STAKE) * 100, 1),
                    f"two_days{tag}": n2, f"two_hit{tag}": round(h2 / max(n2, 1) * 100, 1), f"two_profit{tag}": round(s2),
                    f"two_roi{tag}": round(s2 / max(n2 * STAKE, 1) * 100, 1), f"two_mdd{tag}": round(mdd)})
    out.append(row)
    print(row, flush=True)
json.dump(out, open(os.path.join(os.path.dirname(__file__), "..", "docs", "research_seasons.json"), "w"), ensure_ascii=False, indent=1)
