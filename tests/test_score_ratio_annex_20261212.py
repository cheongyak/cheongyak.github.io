"""가점제·추첨제 비율 표 새 꼴 (2026-12-12 아침 자동 고치기 — 2026000609 대신 해모로 클래시움·2026000624 e편한세상 센텀 리버루체).
제목과 머리 사이에 끼어든 다음 표 제목의 별표 표기가 '별표1의2 나목' 대신 '별표1 제2호나목':
'- 전용면적별 1순위 가점제/추첨제 적용비율 - 가점 산정기준(「주택공급에 관한 규칙」 별표1 제2호나목) 구분 가점제 추첨제 …'"""
import json
from pathlib import Path

import pytest

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
P = notice_pdf.parse_score_ratio
HEAD = "- 전용면적별 1순위 가점제/추첨제 적용비율 - 가점 산정기준(「주택공급에 관한 규칙」 별표1 제2호나목) 구분 가점제 추첨제 "
ROWS = [{"over": 0, "upto": 60, "score": 40, "lottery": 60}, {"over": 60, "upto": 85, "score": 40, "lottery": 60}]


@pytest.mark.parametrize("no", ["2026000609", "2026000624"])
def test_golden_score_ratio_annex_form(no):
    gold = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))[no]["fields"]["score_ratio"]
    text = (ROOT / "evidence/notices" / f"{no}.txt").read_text(encoding="utf-8")
    assert gold == {"rows": ROWS}
    assert P(text) == gold
    o = notice_pdf.parse_notice(text)
    assert o["score_ratio"] == gold
    assert "적용비율" in o["quotes"]["score_ratio"]


def test_annex_form_short():
    t = HEAD + "전용면적 60㎡ 이하 40% 60% 전용면적 60㎡ 초과 85㎡ 이하 40% 60% 가점항목 가점상한"
    assert P(t) == {"rows": ROWS}
    # 예전 표기 '별표1의2 나목' 도 그대로 읽는다
    assert P(t.replace("별표1 제2호나목", "별표1의2 나목")) == {"rows": ROWS}


def test_annex_form_rejects_bad_numbers():
    assert P(HEAD + "전용면적 60㎡ 이하 40% 50% 전용면적 60㎡ 초과 85㎡ 이하 40% 60% 가점항목") == {"unknown": True}   # 합이 100 이 아니면 읽지 않음
    assert P(HEAD + "전용면적 60㎡ 이하 40% 60% 전용면적 85㎡ 초과 0% 100% 가점항목") == {"unknown": True}             # 면적이 안 이어지면 읽지 않음
    # 다른 별표 번호(모르는 제목)가 끼면 이 꼴로 보지 않는다
    assert P(HEAD.replace("별표1 제2호나목", "별표2 제1호가목") + "전용면적 60㎡ 이하 40% 60%") == {"unknown": True}
