#!/usr/bin/env python3
"""라이브스코어 score_board 응답 구조/범위 확인 (종목·날짜 파라미터)"""
import collections, json, os, urllib.request, urllib.parse
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36"
BASE = "https://livescore.co.kr/developer/"


def call(sports, date=""):
    q = urllib.parse.urlencode({"process": "score_board", "what_phone": "android", "sports": sports, "date": date, "reg_id": "", "data": ""})
    r = urllib.request.Request(f"{BASE}?{q}", data=b"", method="POST",
                               headers={"User-Agent": UA, "Referer": "https://livescore.co.kr/mobile/", "X-Requested-With": "XMLHttpRequest"})
    with urllib.request.urlopen(r, timeout=30) as f:
        t = f.read().decode("utf-8", "replace")
    try:
        return json.loads(t), None
    except Exception:  # noqa: BLE001
        return None, t[:300]


out = {}
for sp in ("mainScore", "soccer", "baseball", "basketball", "volleyball", "hockey", "football", "tennis", "esports", "handball", "ufc", "all"):
    for dt in ("", "2026-12-06", "20261206", "12.06"):
        key = f"{sp}|{dt}"
        try:
            d, err = call(sp, dt)
        except Exception as e:  # noqa: BLE001
            out[key] = {"exc": repr(e)[:150]}
            continue
        if d is None:
            out[key] = {"raw": err}
            continue
        if isinstance(d, dict):
            out[key] = {"dict_keys": list(d.keys())[:30], "raw": json.dumps(d, ensure_ascii=False)[:400]}
            continue
        c = collections.Counter(x.get("sports") for x in d)
        dates = collections.Counter(x.get("date") for x in d)
        withodds = sum(1 for x in d if x.get("odds_v"))
        out[key] = {"n": len(d), "sports": c.most_common(), "dates": dates.most_common(6), "with_odds": withodds,
                    "leagues": len({x.get("leagueName") for x in d}), "keys": list(d[0].keys()) if d else [],
                    "sample_odds": [x.get("odds_v") for x in d if x.get("odds_v")][:3], "odds_a": [x.get("odds_a") for x in d if x.get("odds_a")][:3]}
    print(sp, {k: v.get("n", v) for k, v in out.items() if k.startswith(sp + "|")}, flush=True)
os.makedirs("docs/debug", exist_ok=True)
json.dump(out, open("docs/debug/ls_api.json", "w"), ensure_ascii=False, indent=1)
