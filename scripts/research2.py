#!/usr/bin/env python3
"""
마켓 확장 연구 백테스트: 승무패(1X2) · 오버/언더 2.5 · 아시안 핸디캡
데이터: football-data.co.uk 유럽 22개 리그, 학습 2021-24 / 검증 2024-26
매일 '전날까지' 기록만 사용.

확률 추정 방식
  PIN : 피나클(샤프 업체) 배당에서 마진을 뺀 확률
  MOD : 자체 모델 — 득점·유효슈팅 기반 홈/원정 분리 포아송 → 스코어 확률표
  MIX : 0.8×PIN + 0.2×MOD
베팅: 기대값(EV) = 확률 × 배당 − 1 이 기준 이상인 쪽만, 업체 중 최고 배당(Max) 또는 평균 배당(Avg)
"""
import csv
import io
import json
import math
import os
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime

DIVS = ["E0", "E1", "E2", "E3", "EC", "SC0", "SC1", "SC2", "SC3", "D1", "D2", "I1", "I2",
        "SP1", "SP2", "F1", "F2", "N1", "B1", "P1", "T1", "G1"]
TRAIN = ["2122", "2223", "2324"]  # pin: 피나클(없으면 Betfair 거래소로 대체), bfe: Betfair 거래소만
TEST = ["2425", "2526"]
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "research2.json")
K = 3
MAXG = 10


def fetch(season, div):
    url = f"https://www.football-data.co.uk/mmz4281/{season}/{div}.csv"
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8-sig", errors="replace")
        except Exception as e:  # noqa: BLE001
            print(f"[warn] {url}: {e}", file=sys.stderr)
            time.sleep(2 * (i + 1))
    return None


def f(row, *keys):
    for k in keys:
        try:
            v = float(row.get(k) or "")
            if v > 1.0:
                return v
        except ValueError:
            pass
    return None


def fl(row, k):
    try:
        return float(row.get(k) or "")
    except ValueError:
        return None


def i_(row, k):
    try:
        return int(float(row.get(k) or ""))
    except ValueError:
        return None


def parse_date(s):
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def pois(lam):
    return [math.exp(-lam) * lam ** k / math.factorial(k) for k in range(MAXG + 1)]


def ah_pnl(margin, line, odds):
    """아시안 핸디캡 손익 (margin = 내 팀 득실차, line = 내 팀 핸디캡). 쿼터 라인은 반반 분할"""
    parts = [line] if abs(line * 4) % 2 == 0 else [line - 0.25, line + 0.25]
    tot = 0
    for L in parts:
        m = margin + L
        tot += (odds - 1) if m > 0 else 0 if m == 0 else -1
    return tot / len(parts)


def novig(*odds):
    inv = [1 / o for o in odds]
    s = sum(inv)
    return [x / s for x in inv]


def collect():
    recs = []
    for season in TRAIN + TEST:
        for div in DIVS:
            text = fetch(season, div)
            if not text:
                continue
            rows = [r for r in csv.DictReader(io.StringIO(text)) if r.get("HomeTeam") and r.get("FTHG")]
            for r in rows:
                r["_d"] = parse_date(r.get("Date", ""))
            rows = [r for r in rows if r["_d"]]
            rows.sort(key=lambda r: (r["_d"], r.get("Time", "")))
            n = len(rows)
            st = defaultdict(lambda: {"home": [0, 0, 0, 0, 0], "away": [0, 0, 0, 0, 0]})
            lg = [0, 0, 0, 0, 0]
            days = defaultdict(list)
            for idx, r in enumerate(rows):
                r["_idx"] = idx
                days[r["_d"]].append(r)
            for day in sorted(days):
                done = []
                for r in days[day]:
                    hg, ag = i_(r, "FTHG"), i_(r, "FTAG")
                    if hg is None or ag is None:
                        continue
                    hst, ast = i_(r, "HST"), i_(r, "AST")
                    done.append((r["HomeTeam"], r["AwayTeam"], hg, ag, hst, ast))
                    h, a = st[r["HomeTeam"]]["home"], st[r["AwayTeam"]]["away"]
                    if h[4] < 3 or a[4] < 3 or lg[4] < 20:
                        continue
                    LH, LA = lg[0] / lg[4], lg[1] / lg[4]
                    LHS, LAS = (lg[2] / lg[4]) or 1, (lg[3] / lg[4]) or 1

                    def sh(v, nn, avg):
                        return (v + K * avg) / (nn + K)
                    lh_g = sh(h[0], h[4], LH) * sh(a[1], a[4], LH) / LH
                    la_g = sh(a[0], a[4], LA) * sh(h[1], h[4], LA) / LA
                    if lg[2]:
                        lh_s = sh(h[2], h[4], LHS) * sh(a[3], a[4], LHS) / LHS * (LH / LHS)
                        la_s = sh(a[2], a[4], LAS) * sh(h[3], h[4], LAS) / LAS * (LA / LAS)
                    else:
                        lh_s, la_s = lh_g, la_g
                    lh, la = (lh_g + lh_s) / 2, (la_g + la_s) / 2
                    ph, pa = pois(lh), pois(la)
                    # 모델 확률
                    pH = sum(ph[x] * pa[y] for x in range(MAXG + 1) for y in range(MAXG + 1) if x > y)
                    pA = sum(ph[x] * pa[y] for x in range(MAXG + 1) for y in range(MAXG + 1) if x < y)
                    pD = 1 - pH - pA
                    pO = sum(ph[x] * pa[y] for x in range(MAXG + 1) for y in range(MAXG + 1) if x + y > 2)
                    margins = defaultdict(float)
                    for x in range(MAXG + 1):
                        for y in range(MAXG + 1):
                            margins[x - y] += ph[x] * pa[y]
                    rec = {"season": season, "div": div, "date": day.strftime("%Y-%m-%d"),
                           "prog": r["_idx"] / n, "hg": hg, "ag": ag, "bets": []}
                    # --- 1X2
                    P = [f(r, "PSH", "PH"), f(r, "PSD", "PD"), f(r, "PSA", "PA")]
                    M = [f(r, "MaxH", "BbMxH"), f(r, "MaxD", "BbMxD"), f(r, "MaxA", "BbMxA")]
                    A = [f(r, "AvgH", "BbAvH"), f(r, "AvgD", "BbAvD"), f(r, "AvgA", "BbAvA")]
                    Bx = [f(r, "BFEH"), f(r, "BFED"), f(r, "BFEA")]
                    real1 = all(P)
                    if not all(P) and all(Bx):
                        P = Bx
                    if all(P) and all(M) and all(A):
                        pin = novig(*P)
                        bfe = novig(*Bx) if all(Bx) else None
                        res = 0 if hg > ag else 1 if hg == ag else 2
                        for k, (lab, pm) in enumerate((("홈승", pH), ("무", pD), ("원정승", pA))):
                            rec["bets"].append({"mkt": "1X2", "lab": lab, "real": real1, "pin": pin[k], "mod": pm, "bfe": bfe[k] if bfe else None,
                                                "max": M[k], "avg": A[k], "pnl_max": (M[k] - 1) if res == k else -1,
                                                "pnl_avg": (A[k] - 1) if res == k else -1})
                    # --- O/U 2.5
                    Po, Pu = f(r, "P>2.5"), f(r, "P<2.5")
                    Mo, Mu = f(r, "Max>2.5", "BbMx>2.5"), f(r, "Max<2.5", "BbMx<2.5")
                    Ao, Au = f(r, "Avg>2.5", "BbAv>2.5"), f(r, "Avg<2.5", "BbAv<2.5")
                    Bo, Bu = f(r, "BFE>2.5"), f(r, "BFE<2.5")
                    real2 = bool(Po and Pu)
                    if not (Po and Pu) and Bo and Bu:
                        Po, Pu = Bo, Bu
                    if Po and Pu and Mo and Mu and Ao and Au:
                        pin = novig(Po, Pu)
                        bfe = novig(Bo, Bu) if Bo and Bu else None
                        over = hg + ag > 2.5
                        for k, (lab, pm, mo, ao, win) in enumerate((("오버2.5", pO, Mo, Ao, over), ("언더2.5", 1 - pO, Mu, Au, not over))):
                            rec["bets"].append({"mkt": "OU", "lab": lab, "real": real2, "pin": pin[k], "mod": pm, "bfe": bfe[k] if bfe else None, "max": mo, "avg": ao,
                                                "pnl_max": (mo - 1) if win else -1, "pnl_avg": (ao - 1) if win else -1})
                    # --- 아시안 핸디캡
                    line = fl(r, "AHh") if r.get("AHh") not in (None, "") else fl(r, "BbAHh")
                    Ph, Pa_ = f(r, "PAHH"), f(r, "PAHA")
                    Mh, Ma = f(r, "MaxAHH", "BbMxAHH"), f(r, "MaxAHA", "BbMxAHA")
                    Ah, Aa = f(r, "AvgAHH", "BbAvAHH"), f(r, "AvgAHA", "BbAvAHA")
                    Bh, Ba = f(r, "BFEAHH"), f(r, "BFEAHA")
                    real3 = bool(Ph and Pa_)
                    if not (Ph and Pa_) and Bh and Ba:
                        Ph, Pa_ = Bh, Ba
                    if line is not None and Ph and Pa_ and Mh and Ma and Ah and Aa:
                        pin = novig(Ph, Pa_)
                        bfe = novig(Bh, Ba) if Bh and Ba else None
                        for k, (lab, mo, ao, sign) in enumerate((("홈핸디", Mh, Ah, 1), ("원정핸디", Ma, Aa, -1))):
                            L = line if sign == 1 else -line
                            # 모델 기대값을 '실질 확률'로 환산: EV(배당 2.0 기준)
                            ev2 = sum(p * ah_pnl(sign * m, L, 2.0) for m, p in margins.items())
                            pm = (ev2 + 1) / 2
                            mg = sign * (hg - ag)
                            rec["bets"].append({"mkt": "AH", "lab": lab, "real": real3, "pin": pin[k], "mod": pm, "bfe": bfe[k] if bfe else None, "max": mo, "avg": ao,
                                                "pnl_max": ah_pnl(mg, L, mo), "pnl_avg": ah_pnl(mg, L, ao)})
                    if rec["bets"]:
                        recs.append(rec)
                for ht, at, hg, ag, hst, ast in done:
                    h, a = st[ht]["home"], st[at]["away"]
                    h[0] += hg; h[1] += ag; h[4] += 1  # noqa: E702
                    a[0] += ag; a[1] += hg; a[4] += 1  # noqa: E702
                    if hst is not None and ast is not None:
                        h[2] += hst; h[3] += ast; a[2] += ast; a[3] += hst  # noqa: E702
                        lg[2] += hst; lg[3] += ast  # noqa: E702
                    lg[0] += hg; lg[1] += ag; lg[4] += 1  # noqa: E702
            print(f"{season} {div}: {n}경기, 누적 {len(recs)}")
    return recs


def summ(bets, key):
    n = len(bets)
    if not n:
        return {"n": 0, "roi": None, "win": None}
    pnl = sum(b[key] for b in bets)
    w = sum(1 for b in bets if b[key] > 0)
    return {"n": n, "roi": round(pnl / n * 100, 2), "win": round(w / n * 100, 1)}


def main():
    recs = collect()
    out = []
    for mkts in (("1X2",), ("OU",), ("AH",), ("1X2", "OU", "AH")):
        for src in ("pin", "bfe", "mod", "mix"):
            for book in ("max", "avg"):
                for cap in (2.5, 4.0, 99):
                    # 경기마다 기대값 최고 1개 미리 계산
                    base = []
                    for rec in recs:
                        best = None
                        for b in rec["bets"]:
                            if b["mkt"] not in mkts or b[book] > cap:
                                continue
                            if src == "bfe" and b.get("bfe") is None:
                                continue
                            p = b["pin"] if src == "pin" else b["bfe"] if src == "bfe" else b["mod"] if src == "mod" else 0.8 * b["pin"] + 0.2 * b["mod"]
                            ev = p * b[book] - 1
                            if best is None or ev > best[0]:
                                best = (ev, b["pnl_" + book])
                        if best:
                            base.append((rec["date"], rec["season"], rec["prog"], best[0], best[1]))
                    for edge in (0.0, 0.02, 0.04, 0.06, 0.10):
                        for prog in (0.0, 0.25, 0.5):
                            cand = [{"date": d, "season": se, "ev": ev, "pnl": pnl}
                                    for d, se, pg, ev, pnl in base if pg >= prog and ev >= edge]
                            for limit in (99, 2):
                                cc = cand
                                if limit < 99:
                                    by = defaultdict(list)
                                    for c in cand:
                                        by[c["date"]].append(c)
                                    cc = [c for lst in by.values() for c in sorted(lst, key=lambda c: -c["ev"])[:limit]]
                                tr = [c for c in cc if c["season"] in TRAIN]
                                te = [c for c in cc if c["season"] in TEST]
                                out.append({"mkts": "+".join(mkts), "src": src, "book": book, "edge": edge, "cap": cap,
                                            "prog": prog, "limit": "하루2" if limit == 2 else "전부",
                                            "train": summ(tr, "pnl"), "test": summ(te, "pnl"),
                                            "test_s": {s_: summ([c for c in te if c["season"] == s_], "pnl") for s_ in TEST}})
    ok = [o for o in out if o["train"]["n"] >= 300]
    ok.sort(key=lambda o: -(o["train"]["roi"] if o["train"]["roi"] is not None else -999))
    robust = [o for o in out if o["train"]["n"] >= 300 and o["test"]["n"] >= 200
              and o["train"]["roi"] > 0 and o["test"]["roi"] > 0
              and all((v["roi"] or -1) > 0 for v in o["test_s"].values())]
    robust.sort(key=lambda o: -min(o["train"]["roi"], o["test"]["roi"]))
    res = {"generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "matches": len(recs),
           "top_train": ok[:40], "robust": robust[:40], "configs": len(out)}
    with open(OUT, "w", encoding="utf-8") as fp:
        json.dump(res, fp, ensure_ascii=False, indent=1)
    print("robust", len(robust))
    for o in robust[:15]:
        print(o)


if __name__ == "__main__":
    main()
