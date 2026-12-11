"""공공분양 신청자격 요약 표 소득 줄 '* 전용면적 60㎡ 이하에 적용' 꼴 (2026-12-12 아침 자동 고치기 — 2026000644 시흥거모지구 A-10블록 공공분양 본청약).
'이하만 적용' 대신 '이하에 적용'이라 60㎡ 이하 일반공급 소득·자산 기준을 못 읽어 화면이 '확인 필요'였다."""
import json
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
ROW = ("소득 해당 없음 (세대) 월평균소득 100% 이하 (맞벌이 200%) {tail} 자산 (부동산, 자동차) 해당 없음 (세대) 부동산 215,500천원 이하 자동차 45,420천원 이하 "
       "<표2> 구분 자산보유기준 부동산 (건물+토지) 215,500천원 이하 건축물 자동차 45,420천원 이하 ")


def test_golden_pub_limits_2026000644():
    t = (ROOT / "evidence/notices/2026000644.txt").read_text(encoding="utf-8")
    g = GOLD["2026000644"]["fields"]["pub_limits"]
    assert notice_pdf.parse_pub_limits(t) == g
    o = notice_pdf.parse_notice(t)
    assert o["pub_limits"] == g
    assert "이하에 적용" in o["quotes"]["pub_limits"]


def test_apply_form_short():
    for tail in ("* 전용면적 60㎡ 이하에 적용", "* 전용면적 60㎡ 이하만 적용", "※ 전용면적 60㎡ 이하에 적용"):
        pl = notice_pdf.parse_pub_limits(ROW.format(tail=tail))
        assert pl and pl["cap"] == [100, 200] and pl["area_max"] == 60 and (pl["real_estate"], pl["car"]) == (21550, 4542), tail


def test_apply_form_rejects_other_text():
    # 다른 낱말('이하도 적용' 등)이나 다른 면적이 끼면 읽지 않는다 — 소득 칸과 자산 줄 사이에 모르는 글이 끼면 읽지 않음
    assert notice_pdf.parse_pub_limits(ROW.format(tail="* 전용면적 60㎡ 이하도 적용")) is None
    assert notice_pdf.parse_pub_limits(ROW.format(tail="* 전용면적 85㎡ 이하에 적용")) is None
