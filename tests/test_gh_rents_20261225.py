"""기능 gh_rents (2026-12-25 운영자 '이슈닫고 나머지 진행'): GH 공고문 임대조건 표 읽기. 기대값은 공고문 글(evidence/gh/<번호>.txt)의 임대조건 표를
직접 읽어 옮긴 것(2026-12-25) — 줄마다 '계약금 + 잔금 = 보증금 계' 가 맞는 줄만 읽는다."""
import json
from pathlib import Path

import pytest

from app.gh_terms import parse_gh_rents

ROOT = Path(__file__).resolve().parents[1]


def rows(no: str, title: str = ""):
    r, bad = parse_gh_rents((ROOT / f"evidence/gh/{no}.txt").read_text(encoding="utf-8"), title)
    assert bad is None
    return [(x["complex"], x["type"], x["group"], x["deposit"], x["rent"], x["jeonse"]) for x in r]


def test_happy_house_thousand_won_units():
    """GH-65394 안양냉천 경기행복주택 (공고일 2026.11.25., 임대조건 표 단위 천원)"""
    assert rows("65394", "안양냉천 경기행복주택 입주자 모집 공고") == [
        ("안양냉천", "39", "대학생", 85_680_000, 371_280, False), ("안양냉천", "39", "청년(소득無)", 85_680_000, 371_280, False),
        ("안양냉천", "39", "청년(소득有)", 90_720_000, 393_120, False), ("안양냉천", "39", "신혼부부·한부모가족", 100_800_000, 436_800, False)]


def test_national_rental_one_row_per_line():
    """GH-65345 다산 메트로3단지 국민임대 (공고일 2026.11.13.) — (+)/(-) 전환 줄은 읽지 않는다"""
    assert rows("65345", "다산 메트로3단지 국민임대주택 예비입주자 모집공고") == [
        ("다산메트로3단지", "32B", None, 15_762_000, 174_380, False), ("다산메트로3단지", "34A", None, 16_803_000, 183_110, False),
        ("다산메트로3단지", "41A", None, 30_497_000, 231_270, False), ("다산메트로3단지", "51A", None, 42_320_000, 292_150, False)]


def test_permanent_rental_cell_per_line_three_complexes():
    """GH-65402 다산 영구임대 세 단지 — 칸마다 줄이 나뉜 글. 단지 이름은 공고 제목의 이름과 글자가 같을 때 제목의 이름으로"""
    got = rows("65402", "다산센트럴파크6단지·다산메트로3단지·다산포레스트2단지 영구임대주택 입주자(예비입주자) 모집")
    assert got == [
        ("다산센트럴파크6단지", "26A/B", "가군", 2_653_000, 52_830, False), ("다산센트럴파크6단지", "26A/B", "나군", 17_226_000, 110_310, False),
        ("다산센트럴파크6단지", "33B", "가군", 3_343_000, 66_580, False), ("다산센트럴파크6단지", "33B", "나군", 21_565_000, 137_550, False),
        ("다산메트로3단지", "26(A/B)", "가군", 2_676_000, 53_310, False), ("다산메트로3단지", "26(A/B)", "나군", 15_505_000, 114_220, False),
        ("다산포레스트2단지", "26(A/B)", "가군", 2_703_000, 53_830, False), ("다산포레스트2단지", "26(A/B)", "나군", 15_563_000, 131_500, False)]


def test_permanent_rental_note_between_conversion_lines():
    """GH-65334 수원광교 공공실버 — 전환 줄 사이 '계약당시 정기예금 이율에 따름'은 줄 이름이 아니다"""
    assert rows("65334") == [(None, "22", "가군", 2_193_000, 43_690, False), (None, "22", "나군", 15_923_000, 124_120, False),
                             (None, "26", "가군", 2_610_000, 51_990, False), (None, "26", "나군", 18_884_000, 146_400, False)]


def test_jeonse_has_no_monthly_rent():
    assert rows("65425") == [("남광신우부영7", "59형", None, 187_611_000, 0, True)]          # GH-65425 남양주 남광신우부영7 (공고일 2026.12.04.)
    assert rows("65322") == [("탑석센트럴자이", "49(A,B,C)", None, 211_901_000, 0, True)]    # GH-65322 의정부 탑석센트럴자이 (공고일 2026.11.06.)


def test_four_notices_in_one_text():
    """GH-65449 장기전세 네 단지 (배포용 한글 파일 4개를 이은 글, 공고일 2026.12.11.)"""
    assert rows("65449", "(안산, 고양, 의정부, 구리)장기전세 입주자 및 예비입주자 모집") == [
        ("e편한세상초지역센트럴포레", "59형", None, 224_133_000, 0, True), ("대곡역두산위브", "34형", None, 170_000_000, 0, True),
        ("의정부역푸르지오더센트럴", "39형", None, 133_000_000, 0, True), ("힐스테이트구리역", "59(B)형", None, 308_935_000, 0, True)]


def test_glued_conversion_marks():
    """GH-65116 연천BIX 기업체기숙사 — '64,800(-) 11,200' 처럼 전환 표시가 금액에 붙은 글"""
    assert rows("65116") == [("연천BIX", "25A", "기업체기숙사", 21_200_000, 128_960, False), ("연천BIX", "36A", "기업체기숙사", 30_400_000, 184_930, False)]


T = "■ 임대조건\n단지명 주택형\n임대보증금(원) 월임대료\n(원)\n계 계약금 잔금\n"


def test_checksum_failure_reads_nothing():
    r, bad = parse_gh_rents(T + "가나마을 39A 10,000,000 2,000,000 8,000,000 100,000\n49A 20,000,000 4,000,000 15,000,000 200,000\n▫ 끝")
    assert r == [] and "검산" in bad                                   # 한 줄이라도 계약금 + 잔금 ≠ 보증금이면 표 전체를 읽지 않는다
    r, bad = parse_gh_rents(T + "가나마을 39A 10,000,000 2,000,000 8,000,000 100,000\n(+)5,000,000 15,000,000 70,000\n▫ 끝")
    assert bad is None and [(x["type"], x["deposit"], x["rent"]) for x in r] == [("39A", 10_000_000, 100_000)]


def test_ambiguous_rows_read_nothing():
    r, bad = parse_gh_rents(T + "39A 10,000,000 2,000,000 8,000,000 100,000\n39A 12,000,000 2,000,000 10,000,000 110,000\n▫ 끝")
    assert r == [] and "가리지 못함" in bad                             # 같은 이름의 줄이 두 번
    assert parse_gh_rents("임대보증금은 계약 때 냅니다. 매입임대는 주택마다 달라요.") == ([], None)   # 표가 없으면 조용히 빈 값
    assert parse_gh_rents("") == ([], None)


def test_switch_and_screen():
    assert json.loads((ROOT / "docs/config.json").read_text(encoding="utf-8"))["features"].get("gh_rents") is True
    html = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    assert "r.jeonse ? `전세보증금 ${Math.round(r.deposit).toLocaleString()}원" in html and "if (R.every(r => r.jeonse)) return `전세보증금 ${lhMan(d)}" in html
