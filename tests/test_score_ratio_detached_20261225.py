"""가점제·추첨제 비율 표 제목 뒤에 다음 항목 '③ 청약통장 가입기간 … ④ 추첨' 이 끼고, 표 머리에 단지명 칸,
줄마다 주택형을 '59㎡A, 59㎡B' 처럼 ㎡ 붙여 나열한 꼴 (2026000608 디에이치 반포124, 2026-12-25 아침 자동 고치기)"""
import json
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
P = notice_pdf.parse_score_ratio
HEAD = ("- 전용면적별 1순위 가점제/추첨제 적용비율 ③ 청약통장 가입기간 - 청약통장 가입기간은 순위기산일을 기준으로 합니다. "
        "※ 단, 청약저축에서 주택청약종합저축으로 전환한 경우 전환개설한 날을 기준으로 합니다. ④ 추첨 구분 디에이치 반포124 가점제 추첨제 ")
ROWS = ("전용면적 60㎡ 이하 59㎡A, 59㎡B 40% 60% 전용면적 60㎡ 초과 ~ 85㎡ 이하 80㎡A, 80㎡B, 84㎡A, 84㎡B, 84㎡C 70% 30% "
        "전용면적 85㎡ 초과 99㎡A, 114㎡A, 114㎡B, 114㎡C, 130㎡A, 130㎡C 80% 20% 가점항목 가점상한")
GOLD = [{"over": 0, "upto": 60, "score": 40, "lottery": 60}, {"over": 60, "upto": 85, "score": 70, "lottery": 30},
        {"over": 85, "upto": None, "score": 80, "lottery": 20}]


def test_golden_score_ratio_detached_2026000608():
    gold = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))["2026000608"]["fields"]["score_ratio"]
    text = (ROOT / "evidence/notices/2026000608.txt").read_text(encoding="utf-8")
    assert gold == {"rows": GOLD}
    assert P(text) == gold
    o = notice_pdf.parse_notice(text)
    assert o["score_ratio"] == gold
    q = o["quotes"]["score_ratio"]
    assert "디에이치 반포124 가점제 추첨제 전용면적 60㎡ 이하" in q and "80% 20%" in q


def test_detached_short():
    assert P(HEAD + ROWS) == {"rows": GOLD}


def test_detached_reject_bad_numbers():
    assert P(HEAD + ROWS.replace("80% 20%", "80% 30%")) == {"unknown": True}   # 합이 100 이 아님
    assert P(HEAD + ROWS.replace("전용면적 85㎡ 초과", "전용면적 100㎡ 초과")) == {"unknown": True}   # 면적이 안 이어짐
    # 끼어든 글이 '③ 청약통장 가입기간' 으로 시작하지 않으면 이 꼴로 보지 않음
    assert P(HEAD.replace("③ 청약통장 가입기간", "③ 기타") + ROWS) == {"unknown": True}


# 같은 공고 1쪽 거주 요건 표의 두 자리 연도 '(’24.12.24. 이전부터 계속 거주)' (2026000608) — 2026-12-25 '저장 원문 전수' 시험(test_residence)이 실패해 함께 고침
RES = ("주택유형 해당지역 기타지역 규제지역여부 민영주택 서울특별시 2년 이상 계속 거주자 (’24.12.24. 이전부터 계속 거주) "
       "서울특별시 2년 미만 거주자 경기도 및 인천광역시 거주자 투기과열지구 / 청약과열지역 재당첨제한")


def test_residence_short_year_short():
    assert notice_pdf.parse_residence(RES)["since"] == "2024-12-24"
    # 따옴표나 '이전부터'가 없으면 두 자리 연도로 읽지 않음
    assert notice_pdf.parse_residence(RES.replace("’24", "24"))["since"] is None
    assert notice_pdf.parse_residence(RES.replace("’24.12.24. 이전부터", "’24.12.24."))["since"] is None


def test_golden_residence_short_year_2026000608():
    gold = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))["2026000608"]["fields"]["residence"]
    o = notice_pdf.parse_notice((ROOT / "evidence/notices/2026000608.txt").read_text(encoding="utf-8"))
    assert gold["since"] == "2024-12-24" and gold["months"] == 24
    assert o["residence"] == gold
