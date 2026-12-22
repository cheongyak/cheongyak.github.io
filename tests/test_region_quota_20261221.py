"""1쪽 요약 표를 읽은 공고에서 지역별 배정 비율·경기 몫을 놓치던 것 (2026-12-21 주간 원문 대조 P1 — 2026000640·645·646·628, 밤 자동 개선).
1쪽 표에는 비율이 없는데 표를 읽으면 거기서 끝났고, 기타경기 칸 '경기도 6개월 이상 계속 거주자'의 '계속'을 몰라
경기 6개월 이상 거주자가 화면에서 '기타지역 (해당지역 다음)'으로 보였다. 값은 원문을 직접 읽은 정답(tests/golden/notices.json)과 맞춘다."""
import json
from pathlib import Path

import pytest

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
NOS = ["2026000" + k for k in "437 438 457 496 515 525 530 532 570 571 572 573 575 628 640 645 646".split()]

T3 = ("주택유형 해당지역 기타경기 기타지역 규제지역여부 국민주택 (공공분양) 경기도 평택시 1년 이상 계속 거주자 (2025.12.17. 이전부터 계속 거주) "
      "경기도 6개월 이상 계속 거주자 (2026.06.17. 이전부터 계속 거주) 경기도 6개월 미만 거주자 및 전국 거주자 비규제지역 ")
L3 = "① 해당 주택건설지역(평택시) 30% ㆍ공고일 현재 평택시 1년 이상 계속 거주자 ② 경기도 20% ㆍ공고일 현재 ③ 기타지역(전국) 50% ㆍ공고일 현재 ※ "
T2 = "주택유형 해당지역 기타지역 규제지역여부 민영 인천광역시 거주자 서울특별시, 경기도 거주자 비규제지역 "
L2 = "■ ①지역 : 해당지역 거주자(인천광역시 거주자) 50% → 기타지역 거주자(서울특별시 및 경기도 거주자) 50% "


@pytest.mark.parametrize("no", NOS)
def test_golden_region_quota(no):
    t = (ROOT / f"evidence/notices/{no}.txt").read_text(encoding="utf-8")
    assert notice_pdf.parse_residence(t) == GOLD[no]["fields"]["residence"]


def test_reads_both_layouts():
    r = notice_pdf.parse_residence(T3 + L3)
    assert r["quota"] == {"해당": 30, "경기": 20, "기타": 50} and r["gyeonggi"] == {"months": 6, "since": "2026-06-17"}
    assert notice_pdf.parse_residence(T2 + L2)["quota"] == {"해당": 50, "기타": 50}


@pytest.mark.parametrize("text", [
    T3 + L3.replace("20%", "25%"),                       # 합이 100 이 아님
    T3 + L3.replace("평택시) 30%", "수원시) 30%"),        # 1쪽 표와 다른 지역
    T3 + L3.replace("② 경기도 20% ㆍ공고일 현재 ③", "②").replace("30%", "50%"),   # 1쪽 표엔 경기 칸이 있는데 두 단계뿐
    T2 + L2 + L2.replace("50%", "30%", 1).replace("50%", "70%", 1),   # 같은 공고문에서 두 값이 다름
    T2 + "■ ①지역 : 해당 시·도 거주자(인천광역시) 50% → 기타지역 거주자(서울특별시, 경기도) 50% ",   # 다자녀 배정 줄뿐
    T2 + "■ ①지역 : 해당지역 거주자(인천광역시 및 경기도 거주자) 50% → 기타지역 거주자(서울특별시) 50% ",   # 다자녀식 묶음
    T2 + L2.replace("인천광역시 거주자)", "인천광역시, 경기도 거주자)", 1),   # 쉼표로 묶은 다자녀식 괄호
    T2 + "다자녀가구 특별공급 " + L2 + "■ ②배점 : 배점표 ",   # 다자녀 선정방법 줄뿐 (비율 있음)
    T2 + L2 + "■ ②배점 : 배점표 일반공급 ■ ①지역 : 해당지역 거주자(인천광역시 거주자) → 기타지역 거주자(서울특별시 및 경기도 거주자) ■ ②가점 ",   # 일반공급은 비율 없이 순서만
    T2 + "<표2> 다자녀 특별공급 지역우선 공급기준 ① 해당 주택건설지역(인천광역시) 50% ② 기타지역(수도권) 50% ※ ",   # 다자녀 표뿐
    T2 + L2 + "※ 해당 시·도 거주자가 50% 우선공급에서 낙첨될 경우 나머지 50% 물량에서 다시 경쟁하며 이 경우 해당지역 거주자 우선공급 요건은 적용되지 않음 ■ ②배점 : 배점표 ",
    T2 + "일반공급 안내는 뒤에 <표2> 다자녀 특별공급 지역우선 공급기준 ① 해당 주택건설지역(인천광역시) 50% ② 기타지역(수도권) 50% ※ ",
    T2 + "① 해당 주택건설지역(인천광역시) 100% ② 기타지역(수도권) 0% ※ ",   # 기타 0% — 화면이 0세대로 보이지 않게 싣지 않음
    T2,                                                  # 비율이 어디에도 없음
])
def test_does_not_guess(text):
    r = notice_pdf.parse_residence(text)
    assert r and "quota" not in r


def test_no_quota_when_gyeonggi_date_missing():
    """경기 몫 비율만 읽고 경기 거주기간 기준일을 못 읽으면 비율도 싣지 않는다 (경기 거주자가 '기타지역 50%만'으로 안내되지 않게)."""
    r = notice_pdf.parse_residence(T3.replace("(2026.06.17. 이전부터 계속 거주) ", "") + L3)
    assert "quota" not in r and "gyeonggi" not in r
