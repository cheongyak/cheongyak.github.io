"""영구임대 총자산 기준 문장이 '합산 기' 에서 줄이 바뀐 공고문 (2026-12-10).
원문을 세션이 직접 읽어 확인: 영암남풍 고령자복지주택(영구임대) 소득기준완화 예비입주자 모집 (LH 2015122300021181, 2026.12.09. 게시)
— evidence/lh/2015122300021181.txt 324~329줄, 공고문 6쪽 '2. 총자산 기준 세대구성원 전원이 보유하고 있는 자산(부동산, 자동차, 금융자산(부채반영), 일반자산)
가액 합산 기 / 준 24,500만원 이하', '3. 자동차 기준 … 개별 자동차가액 4,542만원 이하'."""
from pathlib import Path

from app.lh_terms import parse_lh_terms

ROOT = Path(__file__).resolve().parents[1]


def test_yeongam_asset_24500():
    for sub in ("", "pdfium/", "plumber/"):
        t = (ROOT / f"evidence/lh/{sub}2015122300021181.txt").read_text(encoding="utf-8", errors="replace")
        g = parse_lh_terms(t, "영구임대", "영암남풍 고령자복지주택(영구임대) 소득기준완화 예비입주자 모집")["groups"][0]
        assert (g["asset_manwon"], g["car_manwon"]) == (24500, 4542), sub
