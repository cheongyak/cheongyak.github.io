"""분양대금 표 머리에 % 가 없고 금액만 있는 꼴 (2026-12-15 밤 자동 개선).
'분양가격 계약금 중도금 잔금 / 대지비 건축비 부가세 총분양가 / 계약금 1차 계약금 2차 1차 2차 3차 4차 / 입주지정일' — 2026910320·2026000515 평택 고덕 우미 린 더 프리미어.
고치기 전에는 비율을 못 읽어 계약금이 '10% 추정'으로 보였다(원문 금액 줄은 5%). 정답: tests/golden/notices.json."""
import json
from pathlib import Path

import pytest

from app.notice_pdf import parse_notice, pay_terms

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))


def _t(n):
    return (ROOT / "evidence/notices" / f"{n}.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("nid", ["2026910320", "2026000515"])
def test_golden_pay_amount_only(nid):
    g = GOLD[nid]["fields"]
    r = parse_notice(_t(nid))
    assert r.get("pay_ratio") == g["pay_ratio"]
    cs = r.get("contract_split") or {}
    assert {k: cs.get(k) for k in g["contract_split"]} == g["contract_split"]


HEAD = ("■ 공급금액 및 납부일정 (단위 : 세대, 원)\n"
        "동(라인) 층구 분 해당 세대 수 분양가격 계약금 중도금 잔금 대지비 건축비 부가세 총분양가 계약금 1차 계약금 2차 1차 2차 3차 4차 입주지정일\n"
        "계약 시 2027.02.11. 2027.06.10. 2027.10.12. 2028.03.10. 2028.09.11.\n")
R3 = "3층 2 265,805,000 365,268,182 36,526,818 667,600,000 10,000,000 23,400,000 100,100,000 100,100,000 100,100,000 100,100,000 233,800,000\n"
R2 = "2층 1 265,805,000 352,450,000 35,245,000 653,500,000 10,000,000 22,700,000 98,000,000 98,000,000 98,000,000 98,000,000 228,800,000\n"


def test_reads_when_rows_agree():
    r, s = pay_terms(HEAD + R3 + R2)
    assert (r["contract"], r["mid"], r["balance"]) == (0.05, 0.6, 0.35)
    assert s["first_won"] == 10_000_000 and s["rest_within"] is None


def test_one_row_not_enough():
    """금액 줄 하나로는 읽지 않는다"""
    assert pay_terms(HEAD + R3) == (None, None)


def test_rows_must_add_up():
    """1차 + 2차 + 중도금 + 잔금 ≠ 총분양가 인 줄은 세지 않는다"""
    bad = R2.replace("228,800,000", "238,800,000")
    assert pay_terms(HEAD + R3 + bad) == (None, None)


def test_rows_must_share_ratio():
    """줄마다 비율이 다르면(10% 줄이 섞임) 읽지 않는다"""
    r10 = "1층 2 265,805,000 339,722,727 33,972,273 639,500,000 10,000,000 53,950,000 95,925,000 95,925,000 95,925,000 95,925,000 191,850,000\n"
    assert pay_terms(HEAD + R3 + R2 + r10) == (None, None)


def test_not_whole_percent():
    """정수 % 로 떨어지지 않는 줄(계약금 6.5%)은 읽지 않는다"""
    a = "3층 2 1 1 1 600,000,000 10,000,000 29,000,000 90,000,000 90,000,000 90,000,000 90,000,000 201,000,000\n"
    b = "2층 1 1 1 1 500,000,000 10,000,000 22,500,000 75,000,000 75,000,000 75,000,000 75,000,000 167,500,000\n"
    assert pay_terms(HEAD + a + b) == (None, None)


def test_percent_head_wins():
    """% 머리가 있는 표를 읽은 공고에는 끼어들지 않는다 (2026910316 계약금 5%·1개월 나눔 그대로)"""
    r, s = pay_terms(_t("2026910316"))
    assert r["contract"] == 0.05 and s["rest_within"] == "1개월"
