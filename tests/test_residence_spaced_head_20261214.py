"""거주 요건 요약 표 머리 '해당 지역'(띄어 씀)을 놓치던 것 (2026-12-14 주간 원문 대조 P1 — 2026000606 양정엘리온, 2026-12-14 밤 자동 개선).
원문 9~10줄 '주택 유형 해당 지역 기타지역 규제지역여부 / 민영 부산광역시 1년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주) …'
— 요약 표 규칙이 '해당지역'(붙여 씀)만 찾아 표를 건너뛰고, 기간 없는 대상자 문장으로 내려가 '부산 거주기간 요건 없음(0)'으로 읽었다.
그러면 부산에 1년이 안 된 사람이 화면에서 해당지역(우선)으로 보인다."""
import json
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
MID = " 기타지역 규제지역여부 민영 부산광역시 1년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주) 부산광역시 1년 미만 계속 거주자 및 울산광역시, 경상남도 거주자 비규제지역 재당첨제한"


def test_golden_residence_2026000606():
    t = (ROOT / "evidence/notices/2026000606.txt").read_text(encoding="utf-8")
    g = GOLD["2026000606"]["fields"]["residence"]
    assert notice_pdf.parse_residence(t) == g
    o = notice_pdf.parse_notice(t)
    assert o["residence"] == g
    assert "2025.12.11." in o["quotes"]["residence"]


def test_spaced_head_same_as_joined():
    spaced = notice_pdf.parse_residence("주택 유형 해당 지역" + MID)
    assert (spaced["months"], spaced["since"], spaced["area"]["sido"]) == (12, "2025-12-11", "부산")
    assert spaced == notice_pdf.parse_residence("주택유형 해당지역" + MID)
