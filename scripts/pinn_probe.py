#!/usr/bin/env python3
"""PinnWire 응답 구조 확인용 (1회 호출). 키는 출력하지 않음."""
import json
import os
import urllib.request

key = os.environ.get("PINNWIRE_KEY", "")
if not key:
    print("PINNWIRE_KEY 없음")
    raise SystemExit(0)
url = f"https://pinnwire.com/kit/v1/prematch/fixtures?sport_id=1&key={key}"
req = urllib.request.Request(url, headers={"User-Agent": "ou-picker/1.0"})
with urllib.request.urlopen(req, timeout=40) as r:
    raw = r.read().decode("utf-8")
d = json.loads(raw)


def shape(x, depth=0):
    if depth > 6:
        return "…"
    if isinstance(x, dict):
        return {k: shape(v, depth + 1) for k, v in list(x.items())[:40]}
    if isinstance(x, list):
        return [shape(x[0], depth + 1), f"(총 {len(x)}개)"] if x else []
    return type(x).__name__ + (f": {str(x)[:40]}" if not isinstance(x, (dict, list)) else "")


out = {"bytes": len(raw), "shape": shape(d)}
# 예시 경기 2개 원문(앞부분만)
items = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), [])
out["sample"] = items[:2]
s = json.dumps(out, ensure_ascii=False, indent=1)
assert key not in s
os.makedirs("docs/debug", exist_ok=True)
open("docs/debug/pinn_sample.json", "w").write(s[:60000])
print(s[:4000])
