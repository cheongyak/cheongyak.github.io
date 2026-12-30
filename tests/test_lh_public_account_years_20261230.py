"""2026-12-30 문산당동1 50년 공공임대 예비입주자(2015122300021232): 순위 표 1순위 가입 기간이 '6개월이 지난 자'가 아니라
'가입하여 1년이 지난 자로서 … 12회 이상 납입한 자' 로 적혀 청약통장 순위를 못 읽었고, 그 때문에 소득·자산·자동차 '기준 없음'도
판단하지 못해 '공고문에서 읽지 못함' 4건이 떴다. 1년 = 12개월로 읽는다. 1순위 줄 머리가 붙어 있을 때만."""
import json
from pathlib import Path

from app.lh_terms import parse_lh_terms

ROOT = Path(__file__).resolve().parents[1]
HEAD = ("4. 신청자격\n입주자모집공고일( 2026. 12. 29. ) 현재 주택건설지역(경기도, 인천광역시, 서울특별시)에 거주하는 무주택세대구성원\n"
        "으로서 아래의 기준을 충족하는 사람\n■ 성년자\n■ 무주택세대구성원(세대에 속하는 사람 전체가 무주택인 세대의 구성원)\n구 분 순위결정 방법\n")
RANK = ("1순위  예비입주자 모집공고일(2026.12.29) 현재 주택청약종합저축(청약저축 포함)에 가입하여  1년이 지난 자로서 매월 약정납입일에 월납입금을 12회 이상 납입한 자\n"
        "2순위  예비입주자 모집공고일(2026.12.29) 현재 주택청약종합저축(청약저축 포함)에 가입되어  있고 1순위에 해당되지 아니하는 자\n"
        "■ 불법전대자 입주자격 제한\n 5. 선정기준\n 6. 모집일정\n")


def test_years_account_reads_as_months():
    r = parse_lh_terms(HEAD + RANK, "공공임대", "문산당동1", "경기도")
    assert r["account"] == {"months": 12, "count": 12, "rank2_any": True}
    assert r["regions"] == ["경기", "서울", "인천"]
    g = r["groups"][0]
    assert (g["income_pct"], g["asset_manwon"], g["car_manwon"]) == ("excluded", "excluded", "excluded")
    assert "1년이 지난 자로서" in r["quotes"]["일반"]["account"]


def test_two_years_is_24_months():
    r = parse_lh_terms(HEAD + RANK.replace("1년이 지난", "2년이 지난").replace("12회 이상", "24회 이상"), "공공임대", "문산당동1", "경기도")
    assert r["account"] == {"months": 24, "count": 24, "rank2_any": True}


def test_without_rank1_head_stays_unread():
    # 1순위 줄 머리('1순위 … 모집공고일(…) 현재')가 없이 문장만 있으면(plumber 글처럼 줄이 섞임) 읽지 않고, 소득·자산도 '없음'으로 보지 않는다
    mixed = RANK.replace("1순위  예비입주자 모집공고일(2026.12.29) 현재 주택청약종합저축(청약저축 포함)에 가입하여  1년",
                         "예비입주자 모집공고일(2026.12.29) 현재 주택청약종합저축(청약저축 포함)에 가입하여\n1순위\n1년")
    r = parse_lh_terms(HEAD + mixed, "공공임대", "문산당동1", "경기도")
    assert not r.get("account")
    assert r["groups"][0]["income_pct"] is None


def test_stored_original_matches_golden():
    g = next(n for n in json.loads((ROOT / "tests/golden/lh_rental.json").read_text(encoding="utf-8"))["notices"] if n["id"] == "2015122300021232")
    for sub in ("", "pdfium/"):
        t = (ROOT / f"evidence/lh/{sub}2015122300021232.txt").read_text(encoding="utf-8")
        r = parse_lh_terms(t, "공공임대", "문산당동1_(공임50년)예비입주자모집", "경기도")
        assert r["regions"] == g["regions"] and r["account"] == g["account"], sub
        x = r["groups"][0]
        assert all(x[f] == g["groups"][0][f] for f in ("homeless", "income_pct", "asset_manwon", "car_manwon")), sub
