"""다자녀 특별공급 지역별 배정(기능 mc_quota)을 못 읽던 꼴 (2026-12-21 주간 원문 대조 P1·P2, 2026-12-22 밤 자동 개선).
- 2026000616: 공급세대수 표에 괄호가 빠짐 '다자녀가구 특별공급 인천광역시 거주자 50% … 서울특별시 경기도 거주자 , 50%' → '따로 없어요'로 단정하던 것
- 2026000642·628: 비율이 다자녀 '당첨자 선정방법' 칸에만 있음 '①지역 : 양주시 거주자 및 경기도 거주자 50% → 서울특별시 및 인천광역시 거주자 50%'
- 2026000648·531·644: LH '해당주택건설지역(수원시)' 붙여 써서 경기도 몫 안의 해당지역 1년 이상 우선을 놓치던 것
값은 원문을 직접 읽은 정답(tests/golden/notices.json)과 맞춘다."""
import json
from pathlib import Path

import pytest

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
NOS = ["2026000616", "2026000642", "2026000628", "2026000648", "2026000531", "2026000644"]

SEC = ("4-2 다자녀가구 특별공급 (「주택공급에 관한 규칙」 제40조) 공급 세대수의 10% 범위 : 24세대 구분 내용 당첨자 선정방법 "
       "■ 당첨자 선정 순서 : ①지역 → ②배점 → ③미성년 자녀수 "
       "■ ①지역 : 양주시 거주자 및 경기도 거주자 50% → 서울특별시 및 인천광역시 거주자 50% "
       "※ 단, 우선공급 물량에서 경쟁 발생 시 양주시 거주자를 우선하여 선정하며, 우선공급 낙첨자가 잔여물량에서 재경쟁 시 지역우선공급은 적용하지 않습니다. "
       "■ ②배점 4-3 신혼부부 특별공급 ")
TAB = "다자녀가구 특별공급 인천광역시 거주자 50% 11 11 8 30 서울특별시 경기도 거주자 , 50% 11 11 8 30 "


def text(no):
    return (ROOT / f"evidence/notices/{no}.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("no", NOS)
def test_golden_mc_quota_forms(no):
    assert notice_pdf.parse_mc_quota(text(no)) == GOLD[no]["fields"]["mc_quota"]
    out = notice_pdf.parse_notice(text(no))
    assert out.get("mc_quota") == GOLD[no]["fields"]["mc_quota"]
    assert "%" in out.get("quotes", {}).get("mc_quota", "")   # 근거 문장도 붙는다


def test_reads_both_new_forms():
    t = notice_pdf.parse_mc_quota(TAB)
    assert [(b["pct"], b["regions"]) for b in t["buckets"]] == [(50, ["인천"]), (50, ["서울", "경기"])]
    s = notice_pdf.parse_mc_quota(SEC)
    assert s["buckets"][0]["first"] == {"area": {"name": "양주시", "sigungu": "양주시"}, "months": 0, "since": None}
    assert "first" not in notice_pdf.parse_mc_quota(SEC.replace("양주시 거주자를 우선하여", "동두천시 거주자를 우선하여"))["buckets"][0]


@pytest.mark.parametrize("t", [
    TAB.replace(", 50%", ", 40%"),                                   # 합이 100 이 아님
    TAB.replace("서울특별시 경기도", "인천광역시"),                    # 두 몫이 같은 시·도
    SEC.replace("50% →", "60% →"),
    SEC.replace("서울특별시 및 인천광역시 거주자", "해당지역 외 거주자"),   # 지역 이름이 아님
])
def test_does_not_guess(t):
    assert notice_pdf.parse_mc_quota(t) == {"unknown": True} or "buckets" not in (notice_pdf.parse_mc_quota(t) or {})


def test_general_supply_line_not_read_as_multichild():
    """일반공급 칸의 '①지역 : … 50% → …' 는 다자녀 절 밖이라 다자녀 배정으로 읽지 않는다."""
    g = "5. 일반공급 ■ ①지역 : 인천광역시 거주자 50% → 서울특별시 및 경기도 거주자 50% ■ ②가점 "
    assert notice_pdf.parse_mc_quota(g) is None
    assert notice_pdf.parse_mc_quota("4-2 다자녀가구 특별공급 대상자 ■ 4-3 신혼부부 특별공급 " + g) is None
    # 다자녀 절이 마지막 특별공급이고 다음 제목이 '5. 일반공급'·'Ⅴ 일반공급' 꼴일 때 (다른 눈 검토)
    d = "4-2 다자녀가구 특별공급 대상자 ■ ①지역 : 해당지역 거주자 우선 ■ ②배점 계 100 "
    for head in ("5. 일반공급 ", "Ⅴ 일반공급 1순위 ", "■ 일반공급 "):
        assert notice_pdf.parse_mc_quota(d + head + g.replace("5. 일반공급 ", "")) is None, head
