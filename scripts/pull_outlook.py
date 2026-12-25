#!/usr/bin/env python3
"""아웃룩을 읽어 공개용 schedule.json을 만든다. 아웃룩은 읽기만 한다.

이 저장소와 실행 기록은 공개다. 일정 제목, 장소, 참석자, 오류 응답 본문을 출력하지 않는다.
- 제목이 [강의]로 시작하는 일정과 제작 일정만 목록에 나온다. 과정 이름은 아래 TOPICS의 문구로만,
  제작 일정은 "온라인 강의 제작"이나 "영상 콘텐츠 제작"으로만 쓴다.
  제목을 그대로 옮기지 않으므로 고객사 이름은 나가지 않는다.
- 장소는 온라인/오프라인과 REGIONS에 있는 지역명만 나간다.
- 나머지 일정은 그날의 문의 상태(closed, negotiable)에만 쓴다.
"""
import json
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone

OUT = "schedule.json"
START = date(2026, 12, 25)      # 이날부터 아웃룩이 원본. 그 전은 calendar.html에 남은 기록
DAYS_AHEAD = 365
WORK = (time(9), time(18))
CLOSE_HOURS = 4                 # 평일 낮에 이만큼 차 있으면 마감
MARK = re.compile(r"^\s*\[\s*강의\s*\]")
# "온라인 강의 제작", "온라인 영상 콘텐츠 제작", "영상 촬영"처럼 제작, 촬영, 편집으로 끝나는 제목
PRODUCTION = re.compile(r"(강의|영상|콘텐츠|컨텐츠)\s*(제작|촬영|편집)\s*$")

# 위에서부터 처음 맞는 것을 쓴다
TOPICS = [
    (r"사내\s*강사", "사내강사 양성 교육"),
    (r"github\s*copilot|깃허브\s*코파일럿", "GitHub Copilot 교육"),
    (r"github\s*actions|ci/?cd", "GitHub Actions 교육"),
    (r"copilot\s*studio|코파일럿\s*스튜디오", "Copilot Studio 교육"),
    (r"power\s*automate|파워\s*오토메이트", "Power Automate 교육"),
    (r"copilot|코파일럿|m365", "Microsoft Copilot 교육"),
    (r"(쿠버네티스|kubernetes|k8s).*aiops", "쿠버네티스 AIOps 교육"),
    (r"쿠버네티스|kubernetes|k8s|\bck[as]d?\b", "쿠버네티스 교육"),
    (r"도커|docker|컨테이너", "도커 교육"),
    (r"바이브\s*코딩", "바이브코딩 교육"),
    (r"클로드|claude|생성형|chatgpt|\bai-?90\d", "생성형 AI 교육"),
    (r"azure|애저|\baz-?\d{3}", "Azure 교육"),
    (r"\bgit\b|깃", "Git 교육"),
    (r"클라우드|cloud", "클라우드 교육"),
]


# 이 목록에 있는 지역명만 공개한다. 건물 이름과 주소는 나가지 않는다. 좁은 지역이 먼저다
REGIONS = """선릉 강남 역삼 사당 삼성동 잠실 서초 양재 판교 분당 가산 구로 마곡 여의도 을지로 광화문 종로 성수 홍대 마포 용산 상암
수원 성남 용인 화성 평택 이천 안산 안양 고양 일산 파주 김포 원주 춘천 강릉 청주 천안 아산 세종 전주 군산 익산 여수 순천 목포 나주
포항 구미 경주 창원 김해 거제 진주 서울 인천 부산 대구 광주 대전 울산 경기 강원 충북 충남 전북 전남 경북 경남 제주""".split()


def region_of(text):
    """따로 떨어진 지역명만 찾는다. '군산대학교', '부산은행' 같은 이름은 지역으로 보지 않는다."""
    return next((r for r in REGIONS if re.search(rf"(?<![가-힣]){r}(?:특별시|광역시|시|구|군|도|역|동)?(?![가-힣A-Za-z])", text)), "")


def public_label(subject):
    text = MARK.sub("", subject).lower()
    return next((label for pattern, label in TOPICS if re.search(pattern, text)), "기업 교육")


def parse(value):
    return datetime.fromisoformat(value["dateTime"][:19])


def usable(e):
    return not (e.get("isCancelled") or e.get("showAs") == "free"
                or (e.get("responseStatus") or {}).get("response") == "declined")


def place_of(e):
    """(online | offline | "", 지역명). 지역은 장소 칸이나 제목의 괄호에서 찾고, 오프라인일 때만 쓴다."""
    place = ((e.get("location") or {}).get("displayName") or "").strip()
    if e.get("isOnlineMeeting") or re.search(r"온라인|teams|zoom", place, re.I):
        return "online", ""
    region = region_of(place) or region_of(" ".join(re.findall(r"\(([^)]*)\)", e.get("subject") or "")))
    return ("offline" if place or region else ""), region


def hours(blocks):
    """겹친 시간은 한 번만 센다."""
    total, last = timedelta(), None
    for s, e in sorted(blocks):
        if last is None or s > last:
            total, last = total + (e - s), e
        elif e > last:
            total, last = total + (e - last), e
    return total.total_seconds() / 3600


def build(events, first, last):
    """events: Graph calendarView 항목(한국 시간). first 이상 last 미만의 날을 만든다."""
    raw = {}
    for e in events:
        if not usable(e):
            continue
        subject = e.get("subject") or ""
        start, end = parse(e["start"]), parse(e["end"])
        lecture = bool(MARK.match(subject))
        day = max(start.date(), first)
        while day < last and (datetime.combine(day, time()) < end or day == start.date()):
            slot = raw.setdefault(day, {"lectures": [], "closed": False, "soft": False, "blocks": []})
            s = max(start, datetime.combine(day, WORK[0]))
            t = min(end, datetime.combine(day, WORK[1]))
            daytime = s < t
            if lecture:
                item = {"label": public_label(subject),
                        "status": "tentative" if e.get("showAs") == "tentative" else "confirmed"}
                if not e.get("isAllDay") and start.date() == end.date():
                    item["start"], item["end"] = start.strftime("%H:%M"), end.strftime("%H:%M")
                mode, region = place_of(e)
                if mode:
                    item["mode"] = mode
                if region:
                    item["region"] = region
                if item not in slot["lectures"]:
                    slot["lectures"].append(item)
                slot["closed" if daytime else "soft"] = True
            else:
                made = PRODUCTION.search(subject)
                if made:
                    item = {"label": "온라인 강의 제작" if made[1] == "강의" else "영상 콘텐츠 제작", "status": "confirmed"}
                    if item not in slot["lectures"]:
                        slot["lectures"].append(item)
                if daytime:
                    slot["blocks"].append((s, t))
            day += timedelta(days=1)

    days = {}
    for day in sorted(raw):
        slot, out = raw[day], {}
        if slot["closed"] or hours(slot["blocks"]) >= CLOSE_HOURS:
            out["state"] = "closed"
        elif slot["soft"] or slot["blocks"]:
            out["state"] = "negotiable"
        if slot["lectures"]:
            out["lectures"] = sorted(slot["lectures"], key=lambda x: x.get("start", ""))
        if out:
            days[day.isoformat()] = out
    return {"from": first.isoformat(), "to": last.isoformat(), "days": days}


def fetch(first, last):
    import requests
    env = os.environ
    r = requests.post(f"https://login.microsoftonline.com/{env['AZURE_TENANT_ID']}/oauth2/v2.0/token", timeout=30, data={
        "client_id": env["AZURE_CLIENT_ID"], "client_secret": env["AZURE_CLIENT_SECRET"],
        "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials"})
    if not r.ok:
        sys.exit(f"오류: 로그인 실패({r.status_code})")
    headers = {"Authorization": f"Bearer {r.json()['access_token']}", "Prefer": 'outlook.timezone="Asia/Seoul"'}
    url = f"https://graph.microsoft.com/v1.0/users/{env['AZURE_USER_EMAIL']}/calendar/calendarView"
    params = {"startDateTime": f"{first}T00:00:00+09:00", "endDateTime": f"{last}T00:00:00+09:00", "$top": "200",
              "$select": "subject,start,end,isAllDay,showAs,isCancelled,responseStatus,location,isOnlineMeeting"}
    events = []
    while url:
        r = requests.get(url, headers=headers, params=params, timeout=30)
        if not r.ok:
            sys.exit(f"오류: 일정 조회 실패({r.status_code})")
        data = r.json()
        events += data["value"]
        url, params = data.get("@odata.nextLink"), None
    return events


def main():
    today = datetime.now(timezone(timedelta(hours=9))).date()
    last = today.replace(day=1) + timedelta(days=DAYS_AHEAD)
    events = fetch(START, last)
    if not events:
        sys.exit("오류: 일정이 하나도 없습니다. 기존 파일을 그대로 둡니다")
    data = build(events, START, last)
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    states = [d.get("state") for d in data["days"].values()]
    print(f"읽음 {len(events)}개 / 공개 {sum(len(d.get('lectures', [])) for d in data['days'].values())}개"
          f" / 마감 {states.count('closed')}일 / 협의 {states.count('negotiable')}일")
    if "--dry-run" in sys.argv:
        print(text)     # 공개될 내용과 똑같다
        return
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(text)


if __name__ == "__main__":
    main()
