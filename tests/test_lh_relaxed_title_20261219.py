"""LH 국민임대 자격완화 기준 표 제목에 '(총자산가액, 자동차가액)'이 낀 꼴 (2026-12-19 아침 자동 고치기).
원문을 세션이 직접 읽어 확인: 충주시지역 국민(매입)임대주택 입주자 모집 공고('26.12.18) (LH 2015122300021229)
— evidence/lh/2015122300021229.txt 374~394줄 '■ 소득 및 자산보유(총자산가액, 자동차가액) 기준 – 적용배제 / … - 소득 기준(적용배제) /
가구원수 본래조건 완화조건 / … / 자 / 산 / 총자산가액  적용 배제 / 자동차가액  세대구성원 전원이 보유하고 있는 개별 자동차가액 (4,542)만원 이하'."""
from pathlib import Path

from app.lh_terms import parse_lh_terms

ROOT = Path(__file__).resolve().parents[1]
NAME = "충주시지역 국민(매입)임대주택 입주자 모집 공고('26.12.18)"
HEAD = ("■ 소득 및 자산보유(총자산가액, 자동차가액) 기준 – 적용배제 구분 소득 및 자산보유 기준 소득 - 소득 기준(적용배제) "
        "가구원수 본래조건 완화조건 1인가구 3,432,027원 적용 배제 2인가구 4,693,016원 ")


def _g(t):
    return parse_lh_terms(t, "국민임대", NAME)["groups"][0]


def test_chungju_relaxed_terms():
    for sub in ("", "pdfium/"):
        t = (ROOT / f"evidence/lh/{sub}2015122300021229.txt").read_text(encoding="utf-8", errors="replace")
        r = parse_lh_terms(t, "국민임대", NAME)
        g = r["groups"][0]
        assert (g["income_pct"], g["asset_manwon"], g["car_manwon"]) == ("excluded", "excluded", 4542), sub
        q = r["quotes"]["일반"]
        assert "소득 기준(적용배제)" in q["income"] and "총자산가액 적용 배제" in q["asset"] and "(4,542)만원 이하" in q["car"], sub


def test_title_form_short():
    t = HEAD + "* 월평균소득액은 세전금액 자 산 총자산가액 적용 배제 자동차가액 세대구성원 전원이 보유하고 있는 개별 자동차가액 (4,542)만원 이하 ■ 소득·자산 산정방법"
    g = _g(t)
    assert (g["income_pct"], g["asset_manwon"], g["car_manwon"]) == ("excluded", "excluded", 4542)


def test_title_form_without_exclusion_reads_nothing():
    # 같은 제목이어도 표에 '적용 배제'가 없으면 배제로 읽지 않는다
    t = ("■ 소득 및 자산보유(총자산가액, 자동차가액) 기준 구분 소득 및 자산보유 기준 소득 가구원수 1인가구 3,432,027원 "
         "자 산 총자산가액 세대구성원 전원 자동차가액 세대구성원 전원이 보유하고 있는 개별 자동차가액 (4,542)만원 이하")
    g = _g(t)
    assert g["income_pct"] is None and g["asset_manwon"] is None and g["car_manwon"] == 4542
    # 다른 괄호 제목은 이 꼴로 보지 않는다
    g = _g(HEAD.replace("(총자산가액, 자동차가액)", "(금융자산)") + "자 산 총자산가액 적용 배제 자동차가액 개별 자동차가액 (4,542)만원 이하")
    assert (g["income_pct"], g["asset_manwon"], g["car_manwon"]) == (None, None, None)
