#!/usr/bin/env python3
"""라이브스코어 JS에서 데이터 요청 경로(process=, odds 등) 찾기"""
import json, os, re, urllib.request
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
FILES = ["https://livescore.co.kr/mobile/js/sports/new_score_board_.js", "https://livescore.co.kr/mobile/js/jquery.livescore.mobile.js",
         "https://livescore.co.kr/sports/score_board/new_game/js/game.js", "https://livescore.co.kr/sports/score_board/new_game/js/game_mobile.js",
         "https://livescore.co.kr/sports/score_board/new_game/js/html_game_mobile_new.js", "https://livescore.co.kr/sports/_scripts/js/socket.2023.js",
         "https://livescore.co.kr/jscss/default.js"]
out = {}
for u in FILES:
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30) as f:
            t = f.read().decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        out[u] = {"err": repr(e)[:150]}
        continue
    procs = sorted(set(re.findall(r"process=([a-zA-Z0-9_]+)", t)))
    urls = sorted(set(re.findall(r"""['"](/[a-zA-Z0-9_/\.\-]+\.php[^'"]*)['"]""", t)))[:80]
    odds_ctx = [t[max(0, m.start() - 160): m.end() + 160].replace("\n", " ") for m in re.finditer(r"odds|배당|bookmaker|해외", t)][:25]
    sports = sorted(set(re.findall(r"sports\s*[=:]\s*['\"]([a-z]+)['\"]", t)))
    out[u] = {"len": len(t), "process": procs, "php": urls, "sports": sports, "odds_ctx": odds_ctx}
    print(u, len(t), procs[:30], sports)
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/ls_js.json", "w"), ensure_ascii=False, indent=1)
