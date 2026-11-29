#!/usr/bin/env python3
"""
오버/언더 2.5 분석법 연구 백테스트 (football-data.co.uk, 유럽 22개 리그, 5시즌)

원칙
  - 매일 '전날까지' 기록만 사용 (미래 정보 없음)
  - 학습 시즌(2021-22~2023-24)에서 조건을 고르고, 검증 시즌(2024-25~2025-26)에서 확인
  - 1경기 1단위 베팅으로 적중률·수익률 계산

비교하는 분석법
  A. 기존 방식: 득점합/실점합 vs 라인 (최소율 X, 정배 여부)
  B. 포아송 득점 모델: 홈 공격력×원정 수비력 (홈/원정 분리, 리그 평균 대비, 표본 적을 때 리그 평균으로 보정)
  C. 유효슈팅 모델: 유효슈팅 기반 기대골 (운의 영향이 적음)
  D. B+C 혼합
  B~D 는 모델 확률과 배당을 비교해 '기대값이 +' 인 쪽만 베팅 (가치 베팅)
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
TRAIN = ["2122", "2223", "2324"]
TEST = ["2425", "2526"]
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "research.json")
K = 3  # 표본 보정: 리그 평균 3경기분을 섞음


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


def fnum(row, *keys):
    for k in keys:
        try:
            v = float(row.get(k) or "")
            if v > 1.0:
                return v
        except ValueError:
            pass
    return None


def inum(row, k):
    try:
        return int(float(row.get(k) or ""))
    except ValueError:
        return None


def p_over(lam, line=2.5):
    return 1 - sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(int(line) + 1))


def lam_from_p(target):
    lo, hi = 0.05, 8.0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if p_over(mid) < target else (lo, mid)
    return (lo + hi) / 2


def main_line(lam):
    return min((0.5, 1.5, 2.5, 3.5, 4.5), key=lambda L: abs(p_over(lam, L) - 0.5))


def parse_date(s):
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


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
            # 팀별 [득, 실, 유효슈팅, 유효슈팅 허용, 경기수]
            st = defaultdict(lambda: {"home": [0, 0, 0, 0, 0], "away": [0, 0, 0, 0, 0]})
            lg = [0, 0, 0, 0, 0]  # 리그: 홈골, 원정골, 홈유효, 원정유효, 경기수
            days = defaultdict(list)
            for idx, r in enumerate(rows):
                r["_idx"] = idx
                days[r["_d"]].append(r)
            for day in sorted(days):
                done = []
                for r in days[day]:
                    hg, ag = inum(r, "FTHG"), inum(r, "FTAG")
                    if hg is None or ag is None:
                        continue
                    hst, ast = inum(r, "HST"), inum(r, "AST")
                    done.append((r["HomeTeam"], r["AwayTeam"], hg, ag, hst, ast))
                    h, a = st[r["HomeTeam"]]["home"], st[r["AwayTeam"]]["away"]
                    if h[4] < 3 or a[4] < 3 or lg[4] < 20:
                        continue
                    oa, ua = fnum(r, "Avg>2.5", "BbAv>2.5", "B365>2.5"), fnum(r, "Avg<2.5", "BbAv<2.5", "B365<2.5")
                    om, um = fnum(r, "Max>2.5", "BbMx>2.5") or oa, fnum(r, "Max<2.5", "BbMx<2.5") or ua
                    op, up = fnum(r, "P>2.5"), fnum(r, "P<2.5")
                    if not oa or not ua:
                        continue
                    LH, LA = lg[0] / lg[4], lg[1] / lg[4]
                    LHS, LAS = (lg[2] / lg[4]) or 1, (lg[3] / lg[4]) or 1

                    def sh(v, nn, avg):     # 리그 평균으로 보정한 평균
                        return (v + K * avg) / (nn + K)
                    # B. 포아송 득점 모델
                    lh_g = sh(h[0], h[4], LH) * sh(a[1], a[4], LH) / LH
                    la_g = sh(a[0], a[4], LA) * sh(h[1], h[4], LA) / LA
                    # C. 유효슈팅 모델 (유효슈팅 → 골 전환율은 리그 평균)
                    if lg[2] and h[2] + h[3] + a[2] + a[3] > 0:
                        lh_s = sh(h[2], h[4], LHS) * sh(a[3], a[4], LHS) / LHS * (LH / LHS)
                        la_s = sh(a[2], a[4], LAS) * sh(h[3], h[4], LAS) / LAS * (LA / LAS)
                    else:
                        lh_s, la_s = lh_g, la_g
                    # 시장 확률(마진 제거)
                    pm = (1 / oa) / (1 / oa + 1 / ua)
                    # A. 기존 방식 지표
                    line = main_line(lam_from_p(pm))
                    gsum = h[0] / h[4] + a[0] / a[4]
                    csum = h[1] / h[4] + a[1] / a[4]
                    recs.append({
                        "season": season, "div": div, "date": day.strftime("%Y-%m-%d"),
                        "prog": r["_idx"] / n, "total": hg + ag,
                        "oa": oa, "ua": ua, "om": om, "um": um, "op": op, "up": up, "pm": pm,
                        "lam_g": lh_g + la_g, "lam_s": lh_s + la_s,
                        "line": line, "gd": gsum - line, "cd": csum - line,
                    })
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


def summarize(bets):
    n = len(bets)
    if not n:
        return {"n": 0, "rate": None, "roi": None}
    h = sum(1 for b in bets if b["hit"])
    pnl = sum((b["odds"] - 1) if b["hit"] else -1 for b in bets)
    return {"n": n, "rate": round(h / n * 100, 1), "roi": round(pnl / n * 100, 1)}


def bet(r, side, book):
    """2.5 라인 베팅 결과"""
    odds = (r["om"] if side == "OVER" else r["um"]) if book == "max" else (r["oa"] if side == "OVER" else r["ua"])
    hit = r["total"] > 2.5 if side == "OVER" else r["total"] < 2.5
    return {"hit": hit, "odds": odds, "date": r["date"]}


def top_per_day(cands, n):
    by = defaultdict(list)
    for c in cands:
        by[c["date"]].append(c)
    out = []
    for lst in by.values():
        out += sorted(lst, key=lambda c: -c["key"])[:n]
    return out


def strategies(recs):
    res = []
    for prog in (0.25, 0.5):
        pool = [r for r in recs if r["prog"] >= prog]
        for book in ("avg", "max"):
            # A. 기존 방식 (라인 2.5 경기만 — 배당이 있는 라인)
            for x in (0.0, 0.3, 0.5, 0.8):
                for fav in ("정배만", "전부"):
                    for limit in ("전부", "하루2"):
                        c = []
                        for r in pool:
                            if r["line"] != 2.5:
                                continue
                            gd, cd = r["gd"], r["cd"]
                            side = "OVER" if gd > 0 and cd > 0 else "UNDER" if gd < 0 and cd < 0 else None
                            if not side or min(abs(gd), abs(cd)) < x:
                                continue
                            if fav == "정배만" and not ((r["pm"] > 0.5) if side == "OVER" else (r["pm"] < 0.5)):
                                continue
                            b = bet(r, side, book)
                            b["key"] = abs(gd) + abs(cd)
                            b["season"] = r["season"]
                            c.append(b)
                        if limit == "하루2":
                            c = top_per_day(c, 2)
                        res.append({"method": "A 기존(득실합)", "params": f"최소율{x} {fav} 진행{int(prog*100)}% {book}배당 {limit}", "bets": c})
            # B~D. 모델 가치 베팅
            for name, w in (("B 포아송득점", 1.0), ("C 유효슈팅", 0.0), ("D 혼합", 0.5)):
                for edge in (0.0, 0.03, 0.06, 0.10, 0.15):
                    for limit in ("전부", "하루2"):
                        c = []
                        for r in pool:
                            lam = w * r["lam_g"] + (1 - w) * r["lam_s"]
                            p = p_over(lam)
                            for side, pp in (("OVER", p), ("UNDER", 1 - p)):
                                odds = (r["om"] if side == "OVER" else r["um"]) if book == "max" else (r["oa"] if side == "OVER" else r["ua"])
                                ev = pp * odds - 1
                                if ev >= edge:
                                    b = bet(r, side, book)
                                    b["key"] = ev
                                    b["season"] = r["season"]
                                    c.append(b)
                        if limit == "하루2":
                            c = top_per_day(c, 2)
                        res.append({"method": name, "params": f"기대값≥{int(edge*100)}% 진행{int(prog*100)}% {book}배당 {limit}", "bets": c})
    # 기준선: 아무 생각 없이 매 경기 정배에 베팅
    for book in ("avg", "max"):
        c = []
        for r in recs:
            side = "OVER" if r["pm"] > 0.5 else "UNDER"
            b = bet(r, side, book)
            b["season"] = r["season"]
            c.append(b)
        res.append({"method": "기준선", "params": f"모든 경기 정배 {book}배당", "bets": c})
    out = []
    for s in res:
        tr = [b for b in s["bets"] if b["season"] in TRAIN]
        te = [b for b in s["bets"] if b["season"] in TEST]
        out.append({"method": s["method"], "params": s["params"], "train": summarize(tr), "test": summarize(te),
                    "test_by_season": {ss: summarize([b for b in te if b["season"] == ss]) for ss in TEST}})
    return out


def main():
    recs = collect()
    out = strategies(recs)
    ok = [o for o in out if o["train"]["n"] >= 150]
    ok.sort(key=lambda o: -(o["train"]["roi"] or -999))
    res = {"generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "records": len(recs),
           "train": TRAIN, "test": TEST, "ranked_by_train": ok[:40],
           "baseline": [o for o in out if o["method"] == "기준선"],
           "best_test_any": sorted([o for o in out if o["test"]["n"] >= 100], key=lambda o: -(o["test"]["roi"] or -999))[:15]}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for o in ok[:20]:
        print(o["method"], o["params"], "학습", o["train"], "검증", o["test"])


if __name__ == "__main__":
    main()
