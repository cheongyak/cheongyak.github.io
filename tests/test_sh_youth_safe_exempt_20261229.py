"""SH 청년안심주택 신혼부부Ⅱ 기타사항 '수급자(…), 지원대상 한부모가족, 차상위계층은 소득·자산검증 불필요' 꼴 (2026-12-29 아침 자동 고치기).
SH-315688 2026년 3차 청년안심주택 — 이전 공고(309925)의 '보호대상 한부모가족'이 '지원대상 한부모가족'으로 바뀌어
한부모가족을 소득 심사 대상으로 읽고 '이 가구원 수의 소득 기준을 공고문에서 읽지 못함'을 띄우던 것."""
from pathlib import Path

from app.sh_terms import parse_youth_safe

ROOT = Path(__file__).resolve().parents[1]
SENT = "지원대상 한부모가족, 차상위계층은 소득·자산검증 불필요"


def _text(seq):
    return (ROOT / "evidence/sh" / f"{seq}.txt").read_bytes().decode("utf-8", "replace")


def _sp(r):
    return [g for g in r["groups"] if g["key"] == "지원대상한부모"][0]


def test_support_wording_exempt():
    t = _text("315688")
    assert SENT in t
    g = _sp(parse_youth_safe(t))
    assert g["exempt"] is True and g["income_pct"] == "excluded" and g["name"] == "지원대상 한부모가족"


def test_old_wording_unchanged():
    g = _sp(parse_youth_safe(_text("309925")))
    assert g["exempt"] is True and g["name"] == "보호대상 한부모가족"


def test_no_exempt_sentence_not_exempt():
    """면제 문장이 없으면 면제로 보지 않음 (다른 낱말이면 읽지 않음)"""
    t = _text("315688").replace(SENT, "기타대상 한부모가족, 차상위계층은 소득·자산검증 불필요")
    g = _sp(parse_youth_safe(t))
    assert g["exempt"] is False and g["income_pct"] != "excluded"
