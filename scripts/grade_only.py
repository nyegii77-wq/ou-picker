#!/usr/bin/env python3
"""매시간: 끝난 경기만 채점 (픽은 새로 뽑지 않음)"""
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
os.environ["GRADE_ONLY"] = "1"
import update  # noqa: E402
import value  # noqa: E402

now = datetime.now(update.KST)
update.grade_history(now)
update.grade_daily(now)
value.grade(now)
print("채점 완료", now)
