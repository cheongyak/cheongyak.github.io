"""교차 규칙 LH-ELIG-001·002·MONO-001 이 SH 청년안심주택 청년 3순위(self_basis)를 본인 소득·본인 총자산으로 보는지 (2026-12-29 아침 자동 고치기).

SH-315688 '2026년 3차 청년안심주택'(공고문 '3순위 … 1인가구 기준으로 본인 소득과 자산을 심사', 화면도 본인 소득 income·본인 총자산 youthAsset 으로 판정)에서
검사기가 세대 소득(hhIncomeYear)·세대 총자산·가구원 수로 따져 거짓 경보 37건(CRITICAL)을 내 검증 현황이 '문제 있음'이 됐다.
세대 기준 검사는 빼고, 본인 기준 검사(본인 소득·본인 총자산 초과, 본인 총자산 모름)를 대신 넣었는지 확인한다.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "tools/qa/cross_rule.cjs").read_text(encoding="utf-8")


def test_self_basis_uses_self_fields():
    assert "const selfB = G.key === '청년' && G.self_basis === true;" in SRC
    assert "' 본인 소득 월 '" in SRC and "rIncomeBase(N, 1)" in SRC            # 본인 소득 · 1인 가구 기준
    assert "' 본인 총자산 '" in SRC and "Number(p.youthAsset) > G.asset_manwon * 1.2 + 1" in SRC
    assert "unk.push('youthAsset')" in SRC                                      # 본인 총자산 모름 → 확인


def test_household_checks_skip_self_basis():
    elig1 = next(s for s in SRC.splitlines() if "p.hhIncomeYear != null && p.hhIncomeYear !== '' && p.hhSize" in s)
    assert "!selfB" in elig1
    asset = next(s for s in SRC.splitlines() if "townAssetParts(p).total > G.asset_manwon * 1.2 + 1" in s)
    assert "!selfB" in asset
    hh = next(s for s in SRC.splitlines() if "unk.push('hhSize')" in s)
    assert "G.self_basis === true" in hh
