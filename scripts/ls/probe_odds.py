#!/usr/bin/env python3
"""라이브스코어 경기별 배당(process=odds) 응답 구조 확인"""
import json, os, urllib.request, urllib.parse
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"


def post(url):
    r = urllib.request.Request(url, data=b"", method="POST", headers={"User-Agent": UA, "Referer": "https://livescore.co.kr/mobile/", "X-Requested-With": "XMLHttpRequest"})
    with urllib.request.urlopen(r, timeout=30) as f:
        return f.read().decode("utf-8", "replace")


def board(sp, dt):
    q = urllib.parse.urlencode({"process": "score_board", "what_phone": "android", "sports": sp, "date": dt, "reg_id": "", "data": ""})
    return json.loads(post(f"https://livescore.co.kr/developer/?{q}"))


out = {}
for sp in ("soccer", "hockey", "basket", "volley", "tennis", "base", "baseball", "football", "amfootball", "esport", "esports", "handball", "ufc", "mma", "boxing", "golf", "rugby", "cricket", "pingpong", "badminton", "futsal", "lol"):
    try:
        g = board(sp, "2026-12-06")
    except json.JSONDecodeError:
        g = None
    except Exception as e:  # noqa: BLE001
        out[sp] = {"board_err": repr(e)[:120]}
        continue
    if not isinstance(g, list):
        out[sp] = {"board": str(g)[:100]}
        continue
    out[sp] = {"n": len(g), "games": []}
    for x in g[:3]:
        item = {"seq": x.get("seq"), "home": x.get("home_name"), "away": x.get("away_name"), "league": x.get("leagueName"), "time": x.get("time")}
        for kind in ("", "3", "4"):
            for url in (f"https://livescore.co.kr/developer/?new&&process=odds&seq={x['seq']}&kind={kind}",
                        f"https://livescore.co.kr/sports/ajax/odds.php?process=odds&seq={x['seq']}&kind={kind}"):
                try:
                    t = post(url)
                except Exception as e:  # noqa: BLE001
                    t = "ERR " + repr(e)[:100]
                item[f"k{kind}|{url.split('/')[3][:9]}"] = t[:1800]
        out[sp]["games"].append(item)
    print(sp, out[sp].get("n"), flush=True)
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/ls_odds.json", "w"), ensure_ascii=False, indent=1)
