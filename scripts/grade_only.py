#!/usr/bin/env python3
"""매시간: 끝난 경기만 채점 (픽은 새로 뽑지 않음)"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
os.environ["GRADE_ONLY"] = "1"
import update  # noqa: E402
import value  # noqa: E402
import proto  # noqa: E402

now = datetime.now(update.KST)
update.grade_history(now)
update.grade_daily(now)
value.grade(now)
try:
    proto.grade(now)
except Exception as e:  # noqa: BLE001
    print('프로토 채점 실패', repr(e)[:100])
# 파생 기록을 전체픽에서 다시 뽑아 최신화: 하키 + 가치픽(TOP1)
try:
    import derive_sport_history  # noqa: E402
    derive_sport_history.main()
except Exception as e:  # noqa: BLE001
    print('하키 기록 갱신 실패', repr(e)[:100])
try:
    import derive_top1_history  # noqa: E402
    derive_top1_history.main()
except Exception as e:  # noqa: BLE001
    print('가치픽(TOP1) 기록 갱신 실패', repr(e)[:100])
print("채점 완료", now)
