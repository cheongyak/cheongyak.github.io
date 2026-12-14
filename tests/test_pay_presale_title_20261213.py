"""사전청약 당첨자 분양대금 표를 새로 신청하는 사람의 표로 읽던 것 (2026-12-13 밤 자동 개선).

LH 신혼희망타운 본청약 공고문은 사전청약 당첨자 표와 그 밖의 당첨자(신규신청자) 표를 따로 싣는다.
사전청약 당첨자 표 제목이 '사전청약당첨자 대상 분양가격'(2026000409)이 아니라 '대상' 없이
'▪ 사전청약당첨자 분양가격 및 납부조건'(2026820015)·'■ 사전청약당첨자 주택가격 납부조건'(2026820013)이면 거르지 못했다.
- 2026820015 시흥 거모 아테라: 사전청약 당첨자 표 계약금 5%·중도금 20% 를 그대로 읽어 화면에 '계약금 5%'
  (원문 391줄 '사전청약당첨자 외 당첨자(신규신청자)' 표는 계약금 10%·중도금 1·2회차 10%씩, 1847줄 '계약금 10%(사전당첨자의 경우 5%)').
  이 표 머리 꼴(중도금 % 가 융자금 칸 뒤 회차 칸에만)도 함께 읽는다
- 2026820013 안산신길2 A-6: 두 표 비율이 달라 아무것도 못 읽음 → 이제 신규신청자 표 10%·20%·70%(정답 데이터)
"""
import re
from pathlib import Path

from app.notice_pdf import parse_notice, pay_terms

ROOT = Path(__file__).resolve().parents[1]


def _t(n):
    return (ROOT / f"evidence/notices/{n}.txt").read_text(encoding="utf-8")


def test_820015_does_not_use_presale_winner_table():
    t = _t("2026820015")
    assert "▪ 사전청약당첨자 분양가격 및 납부조건" in t and "계약금 10%(사전당첨자의 경우 5%)" in t   # 원문 문장 그대로
    pr = parse_notice(t).get("pay_ratio")
    # 신규신청자 표 머리 '계약금 (10%) 중도금 잔금 융자금 (주택도시기금)1회차(10%) 2회차(10%)' — 중도금 20%, 잔금(융자금 포함) 70%
    assert pr == {"contract": 0.1, "mid": 0.2, "balance": 0.7}, pr


def test_820013_reads_new_applicant_table():
    pr = parse_notice(_t("2026820013")).get("pay_ratio")
    assert pr == {"contract": 0.1, "mid": 0.2, "balance": 0.7}, pr


def test_presale_titled_table_alone_is_not_read():
    """사전청약 당첨자 표만 있으면 그 표를 읽지 않는다 — 신규신청자 표를 지운 원문"""
    t = _t("2026820013")
    a, b = t.index("■ 사전청약당첨자 외 당첨자 주택가격 납부조건"), t.index("[사전청약당첨자 대상 발코니 확장비용")
    assert pay_terms(t[:a] + t[b:]) == (None, None)


def test_other_winner_titled_table_still_read():
    """'사전청약당첨자 외 당첨자' 제목 표는 그대로 읽는다 — 사전청약 당첨자 표를 지운 원문"""
    t = _t("2026820013")
    a, b = t.index("■ 사전청약당첨자 주택가격 납부조건"), t.index("■ 사전청약당첨자 외 당첨자 주택가격 납부조건")
    r, _ = pay_terms(t[:a] + t[b:])
    assert r and (r["contract"], r["mid"], r["balance"]) == (0.1, 0.2, 0.7)


def test_plain_title_without_presale_word_unchanged():
    """제목에 사전청약 낱말이 없는 보통 표(2026820015 사전청약 표의 제목만 바꾸고 신규신청자 표는 지운 원문)는 그대로 읽는다"""
    t = re.sub(r"▪ 사전청약당첨자 분양가격 및 납부조건", "▪ 분양가격 및 납부조건", _t("2026820015"), count=1)
    a, b = t.index("▪ 사전청약당첨자 외 당첨자(신규신청자)"), t.index("▪ 사전청약당첨자 외(신규신청자) 발코니")
    t = t[:a] + t[b:]
    r, _ = pay_terms(t)
    assert r and r["contract"] == 0.05


def test_loan_rounds_head_needs_matching_rows():
    """회차 머리 꼴도 금액 줄이 계약금 % 와 맞아야 받는다 — 신규신청자 표 금액 줄의 계약금을 모두 바꾸면 읽지 않음"""
    t = _t("2026820015")
    a = t.index("▪ 사전청약당첨자 외 당첨자(신규신청자)")
    body = re.sub(r"(\d{3},\d{3},000) (\d{2},\d{3},\d{3}) ", lambda m: m.group(1) + " 1,000 ", t[a:a + 6000])
    r, _ = pay_terms(t[:a] + body + t[a + 6000:])
    assert not r or r["contract"] != 0.1
