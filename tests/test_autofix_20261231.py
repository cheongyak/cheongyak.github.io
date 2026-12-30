"""2026-12-31 아침 자동 고치기: 고양창릉지구 S-2블록 지분적립형 분양주택 (2026000655).
① <표5> 일반공급 소득 — 순위 칸 '우선공급(1순위자) (30%)'·맞벌이 괄호 '140% (본인 및 배우자가 모두 소득이 있는 경우)' 가 제자리인 꼴,
   <표2> '차감한 금액이 362,000천원 이하 (청년 계층은 …', <표3> '397,000천원 이하 ※ 청년 특별공급의 경우' → pub_limits kind total.
② 공고문 대조: <표6> 출산가구 소득기준 완화 머리 '구 분 1인(청년) 3인 이하 4인 … 8인' 7칸 — 첫 칸(1인 청년)을 3인 이하로 읽어 거짓 불일치 8건.
정답 tests/golden/notices.json 2026000655."""
import json
import re
from pathlib import Path

from app import notice_pdf as N
from app import crosscheck

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))


def _t(no):
    return (ROOT / f"evidence/notices/{no}.txt").read_text(encoding="utf-8")


def test_golden_goyang_s2_equity_limits():
    assert N.parse_pub_limits(_t("2026000655")) == GOLD["2026000655"]["fields"]["pub_limits"]
    assert N.parse_notice(_t("2026000655"))["pub_limits"] == GOLD["2026000655"]["fields"]["pub_limits"]
    # 앞서 읽던 꼴(2026000527)은 그대로
    assert N.parse_pub_limits(_t("2026000527")) == GOLD["2026000527"]["fields"]["pub_limits"]


def test_equity_new_form_rejects_wrong_amounts():
    t = _t("2026000655")
    f = re.sub(r"\s+", "", t)
    i = f.find("추첨공급(20%)", f.find("일반공급신생아우선공급(50%)"))
    seg = f[i:i + 400]
    assert "20,971,082" in seg
    # 한 칸 금액이 % 계산과 다르면 읽지 않는다
    assert N._parse_equity_total_limits(f[:i] + seg.replace("20,971,082", "20,917,082", 1) + f[i + 400:]) is None
    # 칸이 하나 빠져도 읽지 않는다
    assert N._parse_equity_total_limits(f[:i] + seg.replace("20,971,082", "", 1) + f[i + 400:]) is None
    # 총자산 기준 문장이 없으면 읽지 않는다
    assert N._parse_equity_total_limits(t.replace("362,000천원", "362,000원")) is None


def test_crosscheck_seven_column_youth_table():
    facts = N.notice_facts(_t("2026000655"))
    C = crosscheck.app_constants()
    assert facts["income_rows"]["80"] == [6027010, 7041762, 7461588, 7925010, 8388433, 8851855]
    assert not [p for p in crosscheck.notice_problems(facts, C) if p.startswith("소득 기준")]
    # 머리글로 확인되지 않는 7칸 줄은 읽지 않는다(어느 칸이 빠졌는지 모름)
    s = ("도시근로자 가구당 월평균소득액의 80% 3,050,690 6,027,010 7,041,762 7,461,588 7,925,010 8,388,433 8,851,855\n")
    assert "80" not in N.notice_facts(s)["income_rows"]
    assert N.notice_facts("구 분 1인(청년) 3인 이하 4인 5인 6인 7인 8인\n" + s)["income_rows"]["80"][0] == 6027010
    # 6칸 표는 그대로
    six = "구 분 3인 이하 4인 5인 6인 7인 8인\n도시근로자 가구당 월평균소득액의 80% 6,027,010 7,041,762 7,461,588 7,925,010 8,388,433 8,851,855\n"
    assert N.notice_facts(six)["income_rows"]["80"] == [6027010, 7041762, 7461588, 7925010, 8388433, 8851855]
