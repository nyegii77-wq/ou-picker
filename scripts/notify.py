#!/usr/bin/env python3
"""picks.json 을 읽어 ntfy 로 휴대폰 상단 알림 전송 (하루 한 번만)"""
import json
import os
import urllib.request

TOPIC = os.environ.get("NTFY_TOPIC", "")
BASE = os.path.join(os.path.dirname(__file__), "..", "docs")
SITE = "https://nyegii77-wq.github.io/ou-picker/"
FORCE = os.environ.get("FORCE_NOTIFY") == "1"
SKIP = os.environ.get("SKIP_NOTIFY") == "1"


def line(i, p):
    side = "오버" if p["side"] == "OVER" else "언더"
    odds = f" @{p['pick_odds']:.2f}" if p.get("pick_odds") else ""
    t = p["kickoff"].split(" ")[-1]
    return f"{i}) {t} {p['home']} vs {p['away']} {p['line']:g} {side}{odds}"


def main():
    if not TOPIC or SKIP:
        return
    with open(os.path.join(BASE, "picks.json"), encoding="utf-8") as f:
        d = json.load(f)
    mark = os.path.join(BASE, "last_notified.txt")
    key = d.get("date_key", "")
    if not FORCE and os.path.exists(mark) and open(mark).read().strip() == key:
        print("이미 알림 보냄:", key)
        return
    parts = []
    # 추천픽(TOP 2)은 없앰 — 가치 픽만 알림
    try:
        v = json.load(open(os.path.join(BASE, "value.json"), encoding="utf-8"))
        if v.get("date_key") == key:
            parts.append("[가치 픽]")
            parts += [f"{i}) {p['kickoff'].split(' ')[-1]} {p['home']} vs {p['away']} {p['pick']} @{p['best_odds']:.2f}"
                      for i, p in enumerate(v.get("picks", []), 1)] or ["조건에 맞는 경기 없음"]
            if v.get("bets"):
                parts.append("[베팅]")
                parts += [f"{b['fold']} {'+'.join(str(x + 1) for x in b['legs'])} @{b['odds']:.2f} → {b['stake'] // 10000}만원" for b in v["bets"]]
    except (OSError, ValueError, KeyError):
        pass
    try:
        v = json.load(open(os.path.join(BASE, "proto.json"), encoding="utf-8"))
        if v.get("date_key") == key:
            parts.append("[프로토 픽]")
            parts += [f"{i}) {p['kickoff'].split(' ')[-1]} {p['home']} vs {p['away']} {p['pick']} @{p['best_odds']:.2f}"
                      for i, p in enumerate(v.get("picks", []), 1)] or ["조건에 맞는 경기 없음"]
            if v.get("bets"):
                parts += [f"{b['fold']} {'+'.join(str(x + 1) for x in b['legs'])} @{b['odds']:.2f} → {b['stake'] // 10000}만원" for b in v["bets"]]
    except (OSError, ValueError, KeyError):
        pass
    if not parts:
        parts = ["가치 픽 없음"]
    body = {
        "topic": TOPIC,
        "title": f"🎯 {d.get('date', '')} 가치 픽",
        "message": "\n".join(parts),
        "click": SITE,
        "tags": ["soccer"],
        "priority": 4,
    }
    req = urllib.request.Request("https://ntfy.sh/", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        print("알림 전송:", r.status)
    with open(mark, "w") as f:
        f.write(key)


if __name__ == "__main__":
    main()
