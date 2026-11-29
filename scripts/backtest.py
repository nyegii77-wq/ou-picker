#!/usr/bin/env python3
"""
최소율 기준 임계값 백테스트 (football-data.co.uk 과거 시즌, 유럽 22개 리그)

사이트 규칙을 과거 경기에 그대로 적용:
  - 기준점: 오버/언더 2.5 배당(마진 제거)으로 기대골 역산 → 0.5~4.5 중 50%에 가장 가까운 메인 라인
  - 홈팀은 그 시즌 그 리그 홈경기, 원정팀은 원정경기 평균 (경기 전까지의 기록만)
  - 득점 합 = 홈 득점 + 원정 득점, 실점 합 = 홈 실점 + 원정 실점 → 둘 다 같은 방향이어야 함
  - 리그 시즌 진행률 50% 이상, 홈/원정 각 3경기 이상
  - 정배만: 뽑힌 쪽 확률이 50%보다 높아야 함 (메인 라인 기준)
  - 최소율: min(|득점차|, |실점차|) >= 임계값, 그중 하루 합산 강도 TOP 2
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
SEASONS = os.environ.get("SEASONS", "1718,1819,1920,2021,2122,2223,2324,2425,2526").split(",")
MOCK_DIR = os.environ.get("MOCK_DIR")
OUT = os.path.join(os.path.dirname(__file__), "..", "backtest", "result.json")
THRESHOLDS = [round(x * 0.1, 1) for x in range(0, 26)]
MIN_PROGRESS, MIN_PLAYED, TOP_N = 0.5, 3, 2


def fetch(season, div):
    if MOCK_DIR:
        p = os.path.join(MOCK_DIR, f"{season}_{div}.csv")
        return open(p, encoding="utf-8").read() if os.path.exists(p) else None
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


def fnum(row, keys):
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
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def candidates():
    """사이트 규칙을 통과하는 (방향 일치·정배·진행률·경기수) 후보 경기 목록"""
    out = []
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
            total = len(rows)
            if total < 20:
                continue
            home = defaultdict(lambda: [0, 0, 0])   # 득점, 실점, 경기수 (홈경기)
            away = defaultdict(lambda: [0, 0, 0])
            for i, r in enumerate(rows):
                try:
                    hg, ag = int(r["FTHG"]), int(r["FTAG"])
                except ValueError:
                    continue
                h, a = home[r["HomeTeam"]], away[r["AwayTeam"]]
                o = fnum(r, ["Avg>2.5", "BbAv>2.5", "B365>2.5", "P>2.5", "Max>2.5"])
                u = fnum(r, ["Avg<2.5", "BbAv<2.5", "B365<2.5", "P<2.5", "Max<2.5"])
                if o and u and i / total >= MIN_PROGRESS and h[2] >= MIN_PLAYED and a[2] >= MIN_PLAYED:
                    line, po = main_line(o, u)
                    gsum = h[0] / h[2] + a[0] / a[2]
                    csum = h[1] / h[2] + a[1] / a[2]
                    gd, cd = gsum - line, csum - line
                    side = "OVER" if gd > 0 and cd > 0 else "UNDER" if gd < 0 and cd < 0 else None
                    fav = side and ((po > 0.5) if side == "OVER" else (po < 0.5))
                    if side and fav:
                        tg = hg + ag
                        hit = (tg > line) if side == "OVER" else (tg < line)
                        odds = (o if side == "OVER" else u) if line == 2.5 else None
                        out.append({"d": r["_d"].isoformat(), "div": div, "season": season,
                                    "score": (abs(gd) + abs(cd)) / 1.6, "min_gap": min(abs(gd), abs(cd)),
                                    "hit": hit, "odds": odds, "line": line, "side": side})
                # 경기 후 기록 갱신 (다음 경기부터 반영)
                h[0] += hg; h[1] += ag; h[2] += 1
                a[0] += ag; a[1] += hg; a[2] += 1
            print(f"{season} {div}: {total}경기, 누적 후보 {len(out)}", file=sys.stderr)
    return out


def evaluate(cands, thr):
    by_day = defaultdict(list)
    for c in cands:
        if c["min_gap"] >= thr:
            by_day[c["d"]].append(c)
    picks = []
    for d, lst in by_day.items():
        picks += sorted(lst, key=lambda c: -c["score"])[:TOP_N]
    n = len(picks)
    hits = sum(c["hit"] for c in picks)
    with_odds = [c for c in picks if c["odds"]]
    roi = (sum((c["odds"] - 1) if c["hit"] else -1 for c in with_odds) / len(with_odds)) if with_odds else None
    # 시즌별 적중률 (안정성 확인)
    per_season = defaultdict(lambda: [0, 0])
    for c in picks:
        per_season[c["season"]][0] += c["hit"]
        per_season[c["season"]][1] += 1
    se = math.sqrt((hits / n) * (1 - hits / n) / n) if n else None
    return {"threshold": thr, "picks": n, "hits": hits, "hit_rate": round(hits / n, 4) if n else None,
            "ci95": round(1.96 * se, 4) if se else None, "days": len(by_day),
            "roi_2_5_only": round(roi, 4) if roi is not None else None, "n_with_odds": len(with_odds),
            "per_season": {s: round(h / t, 3) for s, (h, t) in sorted(per_season.items())}}


def main():
    cands = candidates()
    res = [evaluate(cands, t) for t in THRESHOLDS]
    # 합산 기준(임계값 없음, 하루 TOP2)도 비교용으로
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump({"generated": datetime.utcnow().isoformat(), "seasons": SEASONS, "candidates": len(cands),
                   "results": res}, f, ensure_ascii=False, indent=1)
    print(f"후보 {len(cands)}경기")
    print("임계값 | 픽수 | 적중률 ±95% | 2.5라인 ROI(n)")
    for r in res:
        print(f"{r['threshold']:>4} | {r['picks']:>5} | {r['hit_rate']} ±{r['ci95']} | {r['roi_2_5_only']} ({r['n_with_odds']})")


if __name__ == "__main__":
    main()
