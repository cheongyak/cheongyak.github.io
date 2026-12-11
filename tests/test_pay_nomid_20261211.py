"""분양대금 표 머리 중도금 칸에 % 가 없고 아래 회차 칸에만 % 가 있는 꼴 (2026-12-11 밤 자동 개선).
'계약금 (5%) 중도금 잔금(35%) / 대지비 건축비 계 / 1회 2회 1차(10%) 2차(10%) … 6차(10%)' — 2026000495·2026910316 연산 센텀 월드메르디앙.
고치기 전에는 머리를 못 찾아 계약금이 '10% 추정'으로 보였다(원문은 5%). 정답: tests/golden/notices.json."""
import json
from pathlib import Path

import pytest

from app.notice_pdf import parse_notice, pay_terms

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))


def _t(n):
    return (ROOT / "evidence/notices" / f"{n}.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("nid", ["2026000495", "2026910316"])
def test_golden_pay_nomid(nid):
    g = GOLD[nid]["fields"]
    r = parse_notice(_t(nid))
    assert r.get("pay_ratio") == g["pay_ratio"]
    cs = r.get("contract_split") or {}
    assert {k: cs.get(k) for k in g["contract_split"]} == g["contract_split"]


ROWS = ("7층 1 76,234,193 308,398,466 384,632,659 10,000,000 9,231,633 38,463,266 38,463,266 38,463,266 "
        "38,463,266 38,463,266 38,463,266 134,621,430\n")
HEAD = "■ 공급금액 표\n분양가 계약금 (5%) 중도금 잔금(35%)\n대지비 건축비 계\n1회 2회 {rounds}\n계약 시 계약 후 1개월 이내\n59 10\n"


def _doc(rounds):
    return HEAD.format(rounds=rounds) + ROWS


def test_rounds_must_add_up():
    """회차 % 합이 100 − 계약금 − 잔금(60)과 같을 때만 읽는다"""
    ok = _doc(" ".join(f"{i}차(10%)" for i in range(1, 7)))
    assert pay_terms(ok)[0]["contract"] == 0.05
    short = _doc(" ".join(f"{i}차(10%)" for i in range(1, 6)))   # 50% — 맞지 않음
    assert pay_terms(short) == (None, None)


def test_no_rounds_no_read():
    """회차 % 가 없으면 중도금을 짐작하지 않는다"""
    assert pay_terms(_doc("1차 2차 3차 4차 5차 6차")) == (None, None)


def test_rounds_must_be_in_order():
    """1차부터 차례대로 이어지는 회차만 센다 — 다른 표의 '3차(10%)' 같은 것이 섞여도 합에 넣지 않음"""
    assert pay_terms(_doc("1차(10%) 2차(10%) 4차(10%) 5차(10%) 6차(10%) 7차(10%)")) == (None, None)


def test_rows_still_checked():
    """머리가 맞아도 금액 줄이 계약금 5% 를 뒷받침하지 않으면 읽지 않는다"""
    t = _doc(" ".join(f"{i}차(10%)" for i in range(1, 7))).replace("10,000,000 9,231,633", "10,000,000 29,231,633")
    assert pay_terms(t) == (None, None)
