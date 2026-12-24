"""가점제·추첨제 비율 표 제목과 머리 사이에 쪽 번호 '- 25 -' 가 낀 꼴 (2026-12-25 아침 자동 고치기).
'- 전용면적별 1순위 가점제/추첨제 적용비율 / - 25 - / 구분 가점제 추첨제 / 전용면적 60㎡ 이하 40% 60% / 전용면적 60㎡ 초과 85㎡ 이하 70% 30%'
(2026000652 서대문포레스트힐 중앙하이츠)"""
import json
from pathlib import Path

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
P = notice_pdf.parse_score_ratio
HEAD = "- 전용면적별 1순위 가점제/추첨제 적용비율 - 25 - 구분 가점제 추첨제 "
GOLD = [{"over": 0, "upto": 60, "score": 40, "lottery": 60}, {"over": 60, "upto": 85, "score": 70, "lottery": 30}]


def test_golden_score_ratio_pagenum_2026000652():
    gold = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))["2026000652"]["fields"]["score_ratio"]
    text = (ROOT / "evidence/notices/2026000652.txt").read_text(encoding="utf-8")
    assert gold == {"rows": GOLD}
    assert P(text) == gold
    o = notice_pdf.parse_notice(text)
    assert o["score_ratio"] == gold
    assert "적용비율" in o["quotes"]["score_ratio"]


def test_pagenum_short():
    assert P(HEAD + "전용면적 60㎡ 이하 40% 60% 전용면적 60㎡ 초과 85㎡ 이하 70% 30% - 가점 산정기준") == {"rows": GOLD}


def test_pagenum_reject_bad_numbers():
    assert P(HEAD + "전용면적 60㎡ 이하 40% 50% - 가점 산정기준") == {"unknown": True}   # 합이 100 이 아님
    assert P(HEAD + "전용면적 60㎡ 이하 40% 60% 전용면적 70㎡ 초과 85㎡ 이하 70% 30% - 가점 산정기준") == {"unknown": True}   # 면적이 안 이어짐
    # 쪽 번호 뒤에 머리 '구분'이 바로 오지 않으면 이 꼴로 보지 않음
    assert P("- 전용면적별 1순위 가점제/추첨제 적용비율 - 25 - 기타 안내 구분 가점제 추첨제 전용면적 60㎡ 이하 40% 60%") == {"unknown": True}
