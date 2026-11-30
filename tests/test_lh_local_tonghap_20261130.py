"""2026-11-30: '현재 전남광주통합특별시 나주시에 거주하는 성년자' — 통합특별시 아래 시·군 거주 요건 (나주용산1 영구임대 2015122300021159, 공고문 원문 68째 줄을 세션이 읽음)"""
from pathlib import Path

from app.lh_terms import flat, parse_local

ROOT = Path(__file__).resolve().parents[1]


def test_golden_naju_local():
    t = flat((ROOT / "evidence/lh/2015122300021159.txt").read_text(encoding="utf-8"))
    L = parse_local(t, "전남광주통합특별시")
    assert (L["name"], L["sido"], L["sigun"]) == ("나주시", "전남", "나주시")
    assert "전남광주통합특별시 나주시에 거주하는 성년자인 무주택세대구성원" in L["quote"]


def test_gu_under_tonghap_is_not_guessed():
    base = "3. 신청자격 입주자 모집공고일(2026.11.30.) 현재 전남광주통합특별시 %s에 거주하는 성년자인 무주택세대구성원"
    assert parse_local(base % "북구", "전남광주통합특별시") is None            # 구 하나만 — 추측하지 않음
    assert parse_local(base % "광산구, 동구, 서구, 남구, 북구", "전남광주통합특별시")["sido"] == "광주"   # 기존 규칙 그대로
    assert parse_local(base % "담양군", "전남광주통합특별시")["sigun"] == "담양군"
