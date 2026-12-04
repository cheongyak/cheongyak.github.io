"""2026-12-05 구미인의 50년 공공임대(2015122300021164): 신청자격 첫 문장이 지역 이름 없이
'입주자모집공고일(2026.12.04.) 현재 당해 주택건설지역에 거주하는 무주택세대구성원' 이라 거주지역·소득·자산을 못 읽음(판정 검증 실패 #186·#187).
지역 이름은 익산어양4(2015122300021129)처럼 순위 결정기준 '해당 주택건설지역(구미시)의 거주자에게 우선 공급하고,
남은주택이 있을 경우 다른지역 (구미시외 경상북도 및 대구광역시)거주자에게 공급' 에서만 읽는다. 다른 시·도(대구)는 불가가 아니라 확인."""
import json
from pathlib import Path

from app.lh_terms import parse_lh_terms

ROOT = Path(__file__).resolve().parents[1]
HEAD = ("4. 신청자격\n입주자모집공고일(2026.12.04.) 현재 당해 주택건설지역에 거주하는 무주택세대구성원으로서 아래의 기준을 충족하는 \n사람.\n"
        "■ 성년자\n■ 무주택세대구성원(세대에 속하는 사람 전체가 무주택인 세대의 구성원)\n 5. 선정기준\n")
RANK = ("■ 수도권외 지역 순위 결정기준\n • 동일순위내 경쟁시 해당 주택건설지역(구미시)의 거주자에게 우선 공급하고, 남은주택이 있을 경우 다른지역   \n"
        "(구미시외 경상북도 및 대구광역시)거주자에게 공급 \n"
        "1순위  예비입주자 모집공고일(2026.12.04) 현재 주택청약종합저축(청약저축 포함)에 가입하여  6개월이 지난 자로서 매월 약정납입일에 월납입금을 6회 이상 납입한 자\n"
        "2순위  예비입주자 모집공고일(2026.12.04) 현재 주택청약종합저축(청약저축 포함)에 가입되어  있고 1순위에 해당되지 아니하는 자\n6. 모집일정\n")


def test_local_from_rank_rule_with_other_sido():
    r = parse_lh_terms(HEAD + RANK, "공공임대", "구미인의", "경상북도")
    assert r["regions"] == ["경북", "대구"]
    assert {k: r["local"][k] for k in ("name", "sido", "sigun")} == {"name": "구미시", "sido": "경북", "sigun": "구미시"}
    assert "구미시 외 경상북도 및 대구광역시" in r["local"]["sigun_others_check"]
    assert r["local"]["others_check"] == r["local"]["sigun_others_check"]   # 대구 거주자: 불가 아닌 확인
    assert not r.get("local_unread")
    g = r["groups"][0]
    assert (g["income_pct"], g["asset_manwon"], g["car_manwon"]) == ("excluded", "excluded", "excluded")


def test_same_sido_others_only_keeps_single_region():
    # 다른지역이 같은 시·도뿐이면 익산 때와 같이 시·도 하나, others_check 없음
    r = parse_lh_terms(HEAD + RANK.replace("구미시외 경상북도 및 대구광역시", "구미시외 경상북도"), "공공임대", "구미인의", "경상북도")
    assert r["regions"] == ["경북"] and "others_check" not in r["local"]


def test_without_rank_sentence_stays_unread():
    # 순위 결정기준 문장이 없으면 지역을 지어내지 않고(local_unread 로 확인), 소득·자산도 '없음'으로 보지 않는다
    r = parse_lh_terms(HEAD, "공공임대", "구미인의", "경상북도")
    assert r.get("regions") is None and r.get("local") is None and r.get("local_unread")
    assert r["groups"][0]["income_pct"] is None


def test_stored_original_matches_golden():
    g = next(n for n in json.loads((ROOT / "tests/golden/lh_rental.json").read_text(encoding="utf-8"))["notices"] if n["id"] == "2015122300021164")
    t = (ROOT / "evidence/lh/2015122300021164.txt").read_text(encoding="utf-8")
    r = parse_lh_terms(t, "공공임대", "구미인의 50년 공공임대주택 예비입주자 모집 공고", "경상북도")
    assert r["regions"] == g["regions"] and r["account"] == g["account"]
    assert {k: r["local"][k] for k in ("name", "sido", "sigun")} == g["local"]
