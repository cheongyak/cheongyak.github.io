"""SH 사회주택 자동차 기준 표 '입주자 자동차가액 기준 비고 / 4,542만원 이하 행복주택 자동차가액 산정기준 적용' 꼴 (2026-12-28 아침 자동 고치기).
SH-315392 유디하우스 창동(이전 공고 309717 도 같은 꼴) — 청년·신혼부부·1인 가구 자동차 기준을 '못 읽음'으로 두던 것."""
from pathlib import Path

from app.sh_terms import parse_social

ROOT = Path(__file__).resolve().parents[1]


def _text(seq):
    return (ROOT / "evidence/sh" / f"{seq}.txt").read_bytes().decode("utf-8", "replace")


def _cars(r):
    return [g["car_manwon"] for g in r["groups"]]


def test_happy_car_table_read():
    for seq in ("315392", "309717"):
        r = parse_social(_text(seq))
        assert _cars(r) == [4542, 4542, 4542], seq
        assert not any("자동차" in i for i in r["issues"]), seq


def test_happy_car_table_needs_amount_and_basis():
    t = _text("315392")
    # 금액이 둘이면(어느 쪽인지 모름) 읽지 않음
    r = parse_social(t.replace("4,542만원 이하 행복주택 자동차가액 산정기준 적용",
                               "4,542만원 이하 행복주택 자동차가액 산정기준 적용 3,683만원 이하 행복주택 자동차가액 산정기준 적용"))
    assert _cars(r) == [None, None, None] and any("자동차 기준 못 읽음" in i for i in r["issues"])
    # '산정기준' 근거가 없으면 읽지 않음
    r = parse_social(t.replace("행복주택 자동차가액 산정기준 적용", "적용"))
    assert _cars(r) == [None, None, None]


def test_public_rental_car_rule_unchanged():
    """기존 꼴 '4,563만 원 이하 공공임대주택 자동차가액'(315262·310672)은 그대로"""
    for seq in ("315262", "310672"):
        assert set(_cars(parse_social(_text(seq)))) == {4563}, seq
