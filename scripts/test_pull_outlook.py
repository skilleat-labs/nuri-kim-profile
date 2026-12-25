import json
import unittest
from datetime import date

from pull_outlook import build, public_label


def ev(subject, start, end, **kw):
    return {"subject": subject, "start": {"dateTime": start + ":00.0000000"}, "end": {"dateTime": end + ":00.0000000"},
            "showAs": "busy", "isAllDay": False, **kw}


def one(*events, day="2027-03-10"):
    return build(events, date(2027, 3, 1), date(2027, 4, 1))["days"].get(day)


class Test(unittest.TestCase):
    def test_lecture_is_public_without_customer(self):
        d = one(ev("[강의] 가나다전자 · Copilot Studio Basic", "2027-03-10T09:30", "2027-03-10T16:30", location={"displayName": "가나다빌딩 6층"}))
        self.assertEqual(d, {"state": "closed", "lectures": [{"label": "Copilot Studio 교육", "status": "confirmed", "start": "09:30", "end": "16:30", "mode": "offline"}]})

    def test_unknown_topic_never_leaks(self):
        self.assertEqual(public_label("[강의] 가나다전자 신입 과정"), "기업 교육")

    def test_only_region_and_mode_are_public(self):
        def place(name, subject="[강의] 도커", **kw):
            item = one(ev(subject, "2027-03-10T09:00", "2027-03-10T17:00", location={"displayName": name}, **kw))["lectures"][0]
            return item.get("mode"), item.get("region")
        self.assertEqual(place("오프라인 / 강남"), ("offline", "강남"))
        self.assertEqual(place("서울특별시 강남구 가나다로 1 가나다전자 본사 6층"), ("offline", "강남"))
        self.assertEqual(place("경기도 성남시 분당구"), ("offline", "분당"))
        self.assertEqual(place("부산은행 군산대학교 강남빌딩"), ("offline", None))
        self.assertEqual(place("", "[강의] 도커 (원주)"), ("offline", "원주"))
        self.assertEqual(place("온라인", "[강의] 도커 (원주)"), ("online", None))
        self.assertEqual(place("강남", isOnlineMeeting=True), ("online", None))
        self.assertEqual(place(""), (None, None))

    def test_other_titles_never_appear(self):
        out = build([ev("비밀 미팅", "2027-03-10T10:00", "2027-03-10T11:00"), ev("가족 여행", "2027-03-11T00:00", "2027-03-12T00:00", isAllDay=True),
                     ev("회의 [강의] 아님", "2027-03-12T10:00", "2027-03-12T11:00")], date(2027, 3, 1), date(2027, 4, 1))
        self.assertEqual(out["days"], {"2027-03-10": {"state": "negotiable"}, "2027-03-11": {"state": "closed"}, "2027-03-12": {"state": "negotiable"}})
        self.assertNotRegex(json.dumps(out, ensure_ascii=False), "비밀|가족|회의")

    def test_four_hours_closes_and_overlap_counts_once(self):
        self.assertEqual(one(ev("a", "2027-03-10T10:00", "2027-03-10T14:00"))["state"], "closed")
        self.assertEqual(one(ev("a", "2027-03-10T10:00", "2027-03-10T12:30"), ev("b", "2027-03-10T10:00", "2027-03-10T12:30"))["state"], "negotiable")

    def test_ignored(self):
        self.assertIsNone(one(ev("a", "2027-03-10T10:00", "2027-03-10T17:00", showAs="free")))
        self.assertIsNone(one(ev("a", "2027-03-10T10:00", "2027-03-10T17:00", isCancelled=True)))
        self.assertIsNone(one(ev("a", "2027-03-10T10:00", "2027-03-10T17:00", responseStatus={"response": "declined"})))
        self.assertIsNone(one(ev("저녁 약속", "2027-03-10T19:00", "2027-03-10T21:00")))

    def test_production_is_shown_and_closed(self):
        for title, label in [("온라인 강의 제작", "온라인 강의 제작"), ("온라인 영상 콘텐츠 제작", "영상 콘텐츠 제작"), ("가나전자 영상 촬영", "영상 콘텐츠 제작")]:
            self.assertEqual(one(ev(title, "2027-03-10T00:00", "2027-03-11T00:00", isAllDay=True, showAs="oof")),
                             {"state": "closed", "lectures": [{"label": label, "status": "confirmed"}]})
        self.assertEqual(one(ev("가나전자 영상 제작 미팅", "2027-03-10T10:00", "2027-03-10T11:00")), {"state": "negotiable"})

    def test_evening_lecture_is_negotiable(self):
        self.assertEqual(one(ev("[강의] 쿠버네티스", "2027-03-10T19:00", "2027-03-10T22:00"))["state"], "negotiable")

    def test_multi_day_all_day(self):
        days = build([ev("[강의] 도커", "2027-03-10T00:00", "2027-03-12T00:00", isAllDay=True, showAs="tentative")], date(2027, 3, 1), date(2027, 4, 1))["days"]
        self.assertEqual(list(days), ["2027-03-10", "2027-03-11"])
        self.assertEqual(days["2027-03-10"]["lectures"], [{"label": "도커 교육", "status": "tentative"}])

    def test_add_edit_delete_follow_outlook(self):
        a = ev("[강의] 도커", "2027-03-10T09:00", "2027-03-10T17:00")
        self.assertIn("2027-03-10", build([a], date(2027, 3, 1), date(2027, 4, 1))["days"])
        moved = ev("[강의] 쿠버네티스", "2027-03-11T13:00", "2027-03-11T17:00")   # 날짜, 시간, 이름을 바꿈
        days = build([moved], date(2027, 3, 1), date(2027, 4, 1))["days"]
        self.assertEqual(list(days), ["2027-03-11"])
        self.assertEqual(days["2027-03-11"]["lectures"][0]["label"], "쿠버네티스 교육")
        self.assertEqual(build([], date(2027, 3, 1), date(2027, 4, 1))["days"], {})     # 지움
        untagged = {**a, "subject": "도커"}                                           # [강의]를 뗌
        self.assertEqual(build([untagged], date(2027, 3, 1), date(2027, 4, 1))["days"], {"2027-03-10": {"state": "closed"}})


if __name__ == "__main__":
    unittest.main()
