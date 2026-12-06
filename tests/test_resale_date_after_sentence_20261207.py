"""무순위 전매제한 문장이 뒤섞인 꼴 '당첨자발표일 로부터 개월간 적용됩니다(2026.11.10.) 6 .' — 날짜와 숫자가 모두 문장 끝
(2026910308 화성 향남 롯데캐슬 시그니처 무순위(사후), 2026-12-07 — 새 원문이 '모든 저장 원문 전매제한' 시험을 깨뜨림, 화면에는 전매제한이 비어 있었음).
1쪽 표 칸 '최초 당첨자발표일(2026.11.10.)로부터 개월6'과 날짜·단위·숫자가 맞을 때만 읽는다."""
import re
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]


def _flat(t):
    return re.sub(r"\s+", "", t)


def test_original_910308():
    r = notice_pdf.parse_resale(_flat((ROOT / "evidence/notices/2026910308.txt").read_text(encoding="utf-8")))
    assert (r["months"], r["base"], r["passed"], r["registration"]) == (6, "2026-11-10", False, False)


def test_table_disagree_not_read():
    t = _flat((ROOT / "evidence/notices/2026910308.txt").read_text(encoding="utf-8"))
    assert notice_pdf.parse_resale(t.replace("로부터개월6없음미적용", "로부터개월3없음미적용")) is None            # 표 숫자가 다르면 짐작하지 않음
    assert notice_pdf.parse_resale(t.replace("(2026.11.10.)로부터개월6", "(2026.11.09.)로부터개월6")) is None   # 날짜가 다르면 읽지 않음
