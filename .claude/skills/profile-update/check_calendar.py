#!/usr/bin/env python3
"""calendar.html의 BUSY_DATES 형식을 검사하고, 마지막 커밋과 달라진 일정을 보여 준다."""
import re
import subprocess
import sys
from collections import Counter
from datetime import date, time

STATUS = {"confirmed", "tentative", "blocked", "휴무"}
MODE = {"online", "offline"}


def entries(html):
    block = re.search(r"const BUSY_DATES\s*=\s*\[(.*?)\n\s*\];", html, re.S)
    if not block:
        sys.exit("오류: BUSY_DATES 배열을 찾지 못했습니다")
    good, bad = [], []
    for line in block[1].splitlines():
        line = line.strip()
        if not line or line.startswith("//"):
            continue
        m = re.fullmatch(r"'([^']+)',?(\s*//.*)?", line)
        if m:
            good.append(m[1])
        else:
            bad.append(f"줄 형식이 틀림: {line}")
        if m and "," not in line.split("'")[2].split("//")[0]:
            bad.append(f"줄 끝에 쉼표가 없음: {line}")
    return good, bad


def problem(entry):
    p = entry.split(":")
    try:
        date.fromisoformat(p[0])
    except ValueError:
        return "없는 날짜"
    if len(p) > 2 and p[2] not in STATUS:
        return f"상태 값이 틀림({p[2]})"
    rest = p[3:]
    if rest and rest[-1] in MODE:
        rest = rest[:-1]
    if len(rest) not in (0, 2, 4):
        return "시간은 HH:MM:HH:MM 형식이어야 함"
    try:
        times = [time(int(rest[i]), int(rest[i + 1])) for i in range(0, len(rest), 2)]
    except ValueError:
        return "없는 시간"
    if len(times) == 2 and times[0] >= times[1]:
        return "끝 시간이 시작보다 빠름"
    return None


def check(html):
    good, errors = entries(html)
    errors += [f"{why}: {e}" for e in good if (why := problem(e))]
    # 날짜와 이름이 같으면 Outlook에는 하나만 들어간다
    keys = Counter(":".join(e.split(":")[:2]) for e in good)
    errors += [f"같은 날 같은 이름이 {n}번: {k}" for k, n in keys.items() if n > 1]
    return good, errors


now, errors = check(open("calendar.html", encoding="utf-8").read())
old = subprocess.run(["git", "show", "HEAD:calendar.html"], capture_output=True, text=True, encoding="utf-8")
if old.returncode == 0:
    before, known = check(old.stdout)
    errors = [e for e in errors if e not in known]  # 전부터 있던 것은 막지 않는다
    for sign, items in (("-", Counter(before) - Counter(now)), ("+", Counter(now) - Counter(before))):
        for e in sorted(items.elements()):
            try:
                day = "월화수목금토일"[date.fromisoformat(e.split(":")[0]).weekday()]
            except ValueError:
                day = "?"
            print(f"{sign} ({day}) {e}")

for e in errors:
    print("오류:", e)
print(f"일정 {len(now)}개, 새 오류 {len(errors)}개")
sys.exit(1 if errors else 0)
