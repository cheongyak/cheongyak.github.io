"""거주 요건 요약 표 머리 '기타 지역'(띄어 씀)을 놓치던 것 (PR #232 다른 눈 검토 — 2026000517·518 GTX운정중앙역 시티프라디움 3·4단지, 2026-12-24 밤 자동 개선).
원문 1쪽 표 '주택유형 해당지역 기타경기 기타 지역 규제지역여부 / 민영 경기도 파주시 1년 이상 계속 거주자 (2025.10.23. 이전부터 계속 거주) …'
— 요약 표 규칙이 '기타지역'(붙여 씀)만 찾아 표를 건너뛰고, 기간 없는 대상자 문장으로 내려가 '파주 거주기간 요건 없음(0)'으로 읽었다.
그러면 파주에 1년이 안 된 사람이 화면에서 해당지역(우선)으로 보이고, 경기 6개월 몫(20%)도 빠진다."""
import json
from pathlib import Path

import pytest

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
MID = (" 규제지역여부 민영 경기도 파주시 1년 이상 계속 거주자 (2025.10.23. 이전부터 계속 거주) 경기도 6개월 이상 계속 거주자 (2026.04.23. 이전부터 계속 거주)"
       " 경기도 6개월 미만 계속 거주자 및 서울특별시, 인천광역시 거주자 비규제지역 재당첨제한")


@pytest.mark.parametrize("no", ["2026000517", "2026000518"])
def test_golden_residence_paju(no):
    t = (ROOT / f"evidence/notices/{no}.txt").read_text(encoding="utf-8")
    g = GOLD[no]["fields"]["residence"]
    assert notice_pdf.parse_residence(t) == g
    o = notice_pdf.parse_notice(t)
    assert o["residence"] == g
    assert "2025.10.23." in o["quotes"]["residence"]


def test_spaced_gita_same_as_joined():
    spaced = notice_pdf.parse_residence("주택유형 해당지역 기타경기 기타 지역" + MID)
    assert (spaced["months"], spaced["since"], spaced["area"]["sigungu"]) == (12, "2025-10-23", "파주시")
    assert spaced["gyeonggi"] == {"months": 6, "since": "2026-04-23"}
    assert spaced == notice_pdf.parse_residence("주택유형 해당지역 기타경기 기타지역" + MID)
