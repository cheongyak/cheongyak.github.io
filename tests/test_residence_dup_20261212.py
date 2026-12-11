"""거주 요건 요약 표에서 같은 거주기간 구절이 두 번 찍힌 꼴 (2026-12-12 아침 자동 고치기 — 2026000447 더루나스535).
'민영 기존 광주광역시 1년 이상 계속 거주자 1년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주) 기존 광주광역시 1년 미만 …'
— 기간(12개월)은 읽고 '이전부터' 날짜를 놓쳐 기간·날짜가 어긋났다(저장 원문 전수 시험 test_every_evidence_notice_reads_or_none 실패)."""
import json
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
HEAD = "주택유형 해당지역 기타지역 규제지역여부 민영 "
TAIL = " 기존 광주광역시 1년 미만 계속 거주자 및 기존 전라남도 거주자 비규제지역 재당첨제한"


def test_golden_residence_2026000447():
    t = (ROOT / "evidence/notices/2026000447.txt").read_text(encoding="utf-8")
    g = GOLD["2026000447"]["fields"]
    assert notice_pdf.parse_residence(t) == g["residence"]
    o = notice_pdf.parse_notice(t)
    assert o["residence"] == g["residence"] and o["score_ratio"] == g["score_ratio"]
    assert "2025.12.11." in o["quotes"]["residence"]


def test_dup_phrase_short():
    r = notice_pdf.parse_residence(HEAD + "기존 광주광역시 1년 이상 계속 거주자 1년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주)" + TAIL)
    assert (r["months"], r["since"], r["area"]["sido"]) == (12, "2025-12-11", "광주")
    # 한 번만 찍힌 예전 꼴과 같은 값
    assert r == notice_pdf.parse_residence(HEAD + "기존 광주광역시 1년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주)" + TAIL)


def test_dup_phrase_needs_same_number():
    # 두 구절의 숫자가 다르면 줄이지 않는다 — 날짜를 못 붙여 기간만 남는 예전 결과 그대로(추측하지 않음)
    r = notice_pdf.parse_residence(HEAD + "기존 광주광역시 1년 이상 계속 거주자 2년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주)" + TAIL)
    assert r is None or r["since"] is None
