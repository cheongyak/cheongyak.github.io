"""기능 ocr_period (2026-12-23 운영자 '1234전부진행' ③ SH-314821 글자 인식본의 신청기간을 '글자 인식·확인 필요'로 보이기)."""
import json
from pathlib import Path

from app.notice_alt import ocr_period

ROOT = Path(__file__).resolve().parents[1]
Q = "신청기간 : 2026. 12. 21.(월) ~ 2027. 1. 4.(월)"


def test_real_ocr_text_sh_314821():
    """evidence/sh/ocr/314821.txt (동작구 신혼부부 맞춤형, 그림 PDF 글자 인식본): 같은 문장이 두 번, 요일이 달력과 맞음"""
    p = ocr_period((ROOT / "evidence/sh/ocr/314821.txt").read_text(encoding="utf-8"))
    assert p == {"start": "2026-12-21", "end": "2027-01-04", "quote": "신청기간 : 2026. 12. 21.(월) ~ 2027. 1. 4.(월)"}


def test_weekday_mismatch_or_two_periods_is_not_shown():
    assert ocr_period("O " + Q)["start"] == "2026-12-21"
    assert ocr_period("신청기간 : 2026. 12. 27.(월) ~ 2027. 1. 4.(월)") is None          # 21 을 27 로 잘못 읽으면 요일(일)이 어긋남
    assert ocr_period("신청기간 : 2026. 12. 21.(월) ~ 2027. 1. 4.(화)") is None
    assert ocr_period(Q + "\n접수기간 : 2026. 12. 28.(월) ~ 2027. 1. 4.(월)") is None  # 두 가지가 읽히면 고르지 않음
    assert ocr_period("2026. 12. 21(%) 2027. 1. 5.(})") is None and ocr_period("") is None
    assert ocr_period("신청기간 : 2026. 13. 41.(월) ~ 2027. 1. 4.(월)") is None


def test_screen_and_switch():
    html = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    assert "on('ocr_period') && N.ocr_period ? `<div style=\"margin-top:6px\"><b>신청기간(글자 인식 · 확인 필요)</b>" in html
    assert json.loads((ROOT / "docs/config.json").read_text(encoding="utf-8"))["features"].get("ocr_period") is True
