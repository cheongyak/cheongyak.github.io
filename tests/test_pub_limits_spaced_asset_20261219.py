"""공공분양 신청자격 요약 표 — 소득 줄 다음 자산 줄 머리가 글자마다 띄어 쓴 '자 산(부 동 산, 자 동 차)' 꼴 (2026-12-19 아침 자동 고치기).
원문: 왕숙 한신더휴 센텀(남양주 왕숙 A-17BL) 공공분양주택 (2026000575) 저장 원문 201~211줄
'(세대) 월평균소득 100% 이하 (맞벌이 200%) / 자 산(부 동 산, / 자 동 차) 해당 없음 … (세대) 부동산 215,500천원 이하 자동차 45,420천원 이하'."""
import json
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
P = notice_pdf.parse_pub_limits
ROW = "(세대) 월평균소득 140% 이하 (맞벌이 200%) (세대) 월평균소득 100% 이하 (맞벌이 200%) "
ASSET = "(세대) 부동산 215,500천원 이하 자동차 45,420천원 이하 <표2> 부동산 (건물+토지) 215,500천원 이하 건축물 자동차 45,420천원 이하"


def test_golden_pub_limits_spaced_asset():
    gold = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))["2026000575"]["fields"]["pub_limits"]
    text = (ROOT / "evidence/notices/2026000575.txt").read_text(encoding="utf-8")
    assert gold == {"cap": [100, 200], "real_estate": 21550, "car": 4542, "area_max": None}
    assert P(text) == gold
    o = notice_pdf.parse_notice(text)
    assert o["pub_limits"] == gold


def test_spaced_asset_head_short():
    assert P(ROW + "자 산(부 동 산, 자 동 차) 해당 없음 " + ASSET) == {"cap": [100, 200], "real_estate": 21550, "car": 4542, "area_max": None}
    # 붙여 쓴 예전 꼴도 그대로
    assert P(ROW + "자산(부동산, 자동차) 해당 없음 " + ASSET)["cap"] == [100, 200]


def test_spaced_asset_head_needs_asset_row():
    # 소득 칸 뒤에 자산 줄 머리가 없으면 요약 표로 읽지 않는다
    assert P(ROW + "주택소유 해당 없음 " + ASSET) is None
