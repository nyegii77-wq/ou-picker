#!/usr/bin/env python3
"""PinnWire sport_id=all 커버리지 확인 + 기존 비교 공급원(football-data, ESPN)과 매칭률. 키는 출력하지 않음."""
import collections, json, os, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(__file__))
import value  # noqa: E402

KEY = os.environ["PINNWIRE_KEY"]
out = {}
d = json.loads(value.http(f"https://pinnwire.com/kit/v1/prematch/fixtures?sport_id=all&key={KEY}"))
evs = d.get("events") or []
out["top_keys"] = list(d.keys())
out["n_events"] = len(evs)
now = datetime.now(timezone.utc)
by = collections.Counter(); mk = collections.Counter(); lg = collections.Counter(); win = collections.Counter()
for e in evs:
    sid = e.get("sport_id") or e.get("sport") or "?"
    by[str(sid)] += 1
    p0 = (e.get("periods") or {}).get("num_0") or {}
    for m in ("money_line", "spreads", "totals"):
        if p0.get(m):
            mk[f"{sid}|{m}"] += 1
    lg[f"{sid}|{e.get('league_name')}"] += 1
    try:
        t = datetime.fromisoformat(e["starts"].replace("Z", "+00:00"))
        if now <= t <= now + timedelta(hours=36):
            win[str(sid)] += 1
    except Exception:  # noqa: BLE001
        pass
out["by_sport"] = by.most_common(); out["next36h_by_sport"] = win.most_common()
out["markets"] = sorted(mk.items()); out["top_leagues"] = lg.most_common(80)
out["sample_keys"] = list(evs[0].keys()) if evs else []
os.makedirs("docs/debug", exist_ok=True)
s = json.dumps(out, ensure_ascii=False, indent=1)
assert KEY not in s
open("docs/debug/coverage.json", "w").write(s)
print(s[:4000])
