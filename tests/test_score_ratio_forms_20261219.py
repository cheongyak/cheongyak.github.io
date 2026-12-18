"""가점제·추첨제 비율 표 새 꼴 두 가지 (2026-12-19 아침 자동 고치기).
① 머리 '구분'을 띄어 쓴 꼴 '… 적용비율 / 구 분 가점제 추첨제 / 전용면적 60㎡ 이하 40% 60%' (2026000620 괴정역 푸르지오 더 센트럴)
② 머리에 '단지명 (약식표기)' 칸이 있는 꼴 '… 적용비율 / 구분 에르노 클래식 청주 (약식표기) 가점제 추첨제 /
   전용면적 60㎡ 초과 85㎡ 이하 84A, 84B, 84C 40% 60% / 전용면적 85㎡ 초과 96A, 96B - 100%' (2026000569 에르노 클래식 청주)"""
import json
from pathlib import Path

import pytest

from app import notice_pdf

ROOT = Path(__file__).resolve().parents[1]
P = notice_pdf.parse_score_ratio
TITLE = "- 전용면적별 1순위 가점제/추첨제 적용비율 "
SPACED = TITLE + "구 분 가점제 추첨제 "
NAMED = TITLE + "구분 에르노 클래식 청주 (약식표기) 가점제 추첨제 "
GOLD = {
    "2026000620": [{"over": 0, "upto": 60, "score": 40, "lottery": 60}],
    "2026000569": [{"over": 60, "upto": 85, "score": 40, "lottery": 60}, {"over": 85, "upto": None, "score": 0, "lottery": 100}],
}


@pytest.mark.parametrize("no", sorted(GOLD))
def test_golden_score_ratio_forms_20261219(no):
    gold = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))[no]["fields"]["score_ratio"]
    text = (ROOT / "evidence/notices" / f"{no}.txt").read_text(encoding="utf-8")
    assert gold == {"rows": GOLD[no]}
    assert P(text) == gold
    o = notice_pdf.parse_notice(text)
    assert o["score_ratio"] == gold
    assert "적용비율" in o["quotes"]["score_ratio"]


def test_spaced_head_short():
    assert P(SPACED + "전용면적 60㎡ 이하 40% 60% - 가점 산정기준") == {"rows": GOLD["2026000620"]}


def test_named_head_short():
    t = NAMED + "전용면적 60㎡ 초과 85㎡ 이하 84A, 84B, 84C 40% 60% 전용면적 85㎡ 초과 96A, 96B - 100% ③ 청약통장 가입기간"
    assert P(t) == {"rows": GOLD["2026000569"]}


def test_new_forms_reject_bad_numbers():
    assert P(SPACED + "전용면적 60㎡ 이하 40% 50% - 가점 산정기준") == {"unknown": True}   # 합이 100 이 아니면 읽지 않음
    # 면적이 안 이어지면 읽지 않음 (85 이하 다음 줄이 100 초과)
    assert P(NAMED + "전용면적 60㎡ 초과 85㎡ 이하 84A 40% 60% 전용면적 100㎡ 초과 102A - 100% ③") == {"unknown": True}
    assert P(NAMED + "전용면적 60㎡ 초과 85㎡ 이하 84A 40% 70% ③") == {"unknown": True}
