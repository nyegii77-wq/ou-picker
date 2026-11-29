#!/usr/bin/env python3
"""
최소율 기준값 백테스트 (football-data.co.uk 과거 시즌, 유럽 22개 리그)

사이트와 같은 규칙으로 과거 경기를 하나씩 재현한다:
  - 경기 전날까지의 이번 시즌 기록만 사용 (홈팀=홈경기, 원정팀=원정경기)
  - 득점 합 = 홈팀 홈 평균득점 + 원정팀 원정 평균득점
    실점 합 = 홈팀 홈 평균실점 + 원정팀 원정 평균실점
  - 기준점 = 경기 전 오버/언더 2.5 배당으로 추정한 메인 라인
  - 득점 합·실점 합이 모두 기준점 위 → 오버, 모두 아래 → 언더
  - 시즌 50% 이상 진행, 정배 픽만, 홈/원정 각 3경기 이상
  - 최소율 기준값 X: |득점 합 차이| ≥ X 그리고 |실점 합 차이| ≥ X
결과: docs/backtest.json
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
SEASONS = os.environ.get("SEASONS", "2122,2223,2324,2425,2526").split(",")
OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "backtest.json")
THRESHOLDS = [round(x * 0.1, 1) for x in range(0, 21)]
MIN_VENUE = 3
MIN_PROGRESS = 0.5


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


def p_over(lam, line):
    return 1 - sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(int(line) + 1))


def main_line(o, u):
    target = (1 / o) / (1 / o + 1 / u)
    lo, hi = 0.05, 8.0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if p_over(mid, 2.5) < target else (lo, mid)
    lam = (lo + hi) / 2
    line = min((0.5, 1.5, 2.5, 3.5, 4.5), key=lambda L: abs(p_over(lam, L) - 0.5))
    return line, p_over(lam, line)


def parse_date(s):
    for fmt in ("%d/%m/%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            pass
    return None


def run():
    cands = []
    for season in SEASONS:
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
            st = defaultdict(lambda: {"home": [0, 0, 0], "away": [0, 0, 0]})
            # 날짜별로 묶어서: 그날 경기는 모두 '전날까지' 기록으로 계산한 뒤, 하루가 끝나면 결과 반영
            days = defaultdict(list)
            for idx, r in enumerate(rows):
                r["_idx"] = idx
                days[r["_d"]].append(r)
            for day in sorted(days):
                done = []
                for r in days[day]:
                    try:
                        hg, ag = int(r["FTHG"]), int(r["FTAG"])
                    except ValueError:
                        continue
                    done.append((r["HomeTeam"], r["AwayTeam"], hg, ag))
                    h, a = st[r["HomeTeam"]]["home"], st[r["AwayTeam"]]["away"]
                    progress = r["_idx"] / n if n else 0
                    o = fnum(r, "Avg>2.5", "B365>2.5", "P>2.5", "Max>2.5", "BbAv>2.5")
                    u = fnum(r, "Avg<2.5", "B365<2.5", "P<2.5", "Max<2.5", "BbAv<2.5")
                    if not (progress >= MIN_PROGRESS and h[2] >= MIN_VENUE and a[2] >= MIN_VENUE and o and u):
                        continue
                    line, po = main_line(o, u)
                    gsum = h[0] / h[2] + a[0] / a[2]
                    csum = h[1] / h[2] + a[1] / a[2]
                    gd, cd = gsum - line, csum - line
                    side = "OVER" if gd > 0 and cd > 0 else "UNDER" if gd < 0 and cd < 0 else None
                    if not side:
                        continue
                    fav = (po > 0.5) if side == "OVER" else (po < 0.5)
                    if not fav:
                        continue
                    total = hg + ag
                    hit = (total > line) if side == "OVER" else (total < line)
                    if line == 2.5:
                        odds = o if side == "OVER" else u
                    else:   # 2.5 외 라인은 공정 배당에 마진 5% 반영해 근사
                        p = po if side == "OVER" else 1 - po
                        odds = 0.95 / p
                    cands.append({
                        "date": day.strftime("%Y-%m-%d"), "season": season, "div": div,
                        "min_gap": min(abs(gd), abs(cd)), "score": (abs(gd) + abs(cd)) / 1.6,
                        "hit": hit, "odds": odds, "line": line, "side": side,
                    })
                # 하루가 끝난 뒤 그날 결과를 기록에 반영
                for ht, at, hg, ag in done:
                    h, a = st[ht]["home"], st[at]["away"]
                    h[0] += hg; h[1] += ag; h[2] += 1  # noqa: E702
                    a[0] += ag; a[1] += hg; a[2] += 1  # noqa: E702
            print(f"{season} {div}: {n}경기, 누적 후보 {len(cands)}")
    return cands


def stats(lst):
    n = len(lst)
    if not n:
        return {"n": 0, "hit": 0, "rate": None, "roi": None}
    h = sum(1 for c in lst if c["hit"])
    roi = sum((c["odds"] - 1) if c["hit"] else -1 for c in lst) / n
    return {"n": n, "hit": h, "rate": round(h / n * 100, 1), "roi": round(roi * 100, 1)}


def main():
    cands = run()
    by_date = defaultdict(list)
    for c in cands:
        by_date[c["date"]].append(c)
    res = {"generated_at": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"), "seasons": SEASONS,
           "leagues": DIVS, "candidates": len(cands), "all": [], "top2": [], "buckets": []}
    for x in THRESHOLDS:
        q = [c for c in cands if c["min_gap"] >= x]
        res["all"].append({"x": x, **stats(q)})
        picks = []
        for d, lst in by_date.items():
            ok = sorted([c for c in lst if c["min_gap"] >= x], key=lambda c: -c["score"])[:2]
            picks += ok
        days = sum(1 for d, lst in by_date.items() if any(c["min_gap"] >= x for c in lst))
        res["top2"].append({"x": x, "days": days, **stats(picks)})
        # 2폴더: 그날 픽이 2개인 날만, 둘 다 맞아야 적중. 배당은 두 배당의 곱
        pairs = []
        for d, lst in by_date.items():
            ok = sorted([c for c in lst if c["min_gap"] >= x], key=lambda c: -c["score"])[:2]
            if len(ok) == 2:
                pairs.append({"hit": ok[0]["hit"] and ok[1]["hit"], "odds": ok[0]["odds"] * ok[1]["odds"]})
        res.setdefault("pair", []).append({"x": x, **stats(pairs)})
    edges = [0, 0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 99]
    for lo, hi in zip(edges, edges[1:]):
        q = [c for c in cands if lo <= c["min_gap"] < hi]
        res["buckets"].append({"range": f"{lo}~{hi if hi < 99 else ''}", **stats(q)})
    seasons = {}
    for s in SEASONS:
        seasons[s] = [{"x": x, **stats([c for c in cands if c["season"] == s and c["min_gap"] >= x])}
                      for x in (0, 0.5, 1.0, 1.5)]
    res["by_season"] = seasons
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    for row in res["pair"]:
        print("PAIR", row)


if __name__ == "__main__":
    main()
