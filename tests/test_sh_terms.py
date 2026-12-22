"""SH 공고문 신청자격 읽기 (app/sh_terms.py, 기능 sh_judge) — 정답 데이터(tests/golden/sh_rental.json terms)와 대조."""
import json
from pathlib import Path

from app.sh_terms import parse_sh_terms, parse_newlywed, parse_youth

ROOT = Path(__file__).resolve().parents[1]
GOLD = json.loads((ROOT / "tests/golden/sh_rental.json").read_text(encoding="utf-8"))["notices"]


def _text(seq):
    return (ROOT / "evidence/sh" / f"{seq}.txt").read_bytes().decode("utf-8", "replace")


def _strip(t):
    """비교에서 뺄 칸: 공고문 인용·이름·읽기 문제 목록"""
    t = {k: v for k, v in t.items() if k not in ("quote", "issues")}
    t["groups"] = [{k: v for k, v in g.items() if k != "name"} for g in t["groups"]]
    return t


def test_golden_sh_terms():
    n = 0
    for g in GOLD:
        if "terms" not in g:
            continue
        got = parse_sh_terms(_text(g["seq"]), g["type"])
        assert got is not None, g["seq"]
        if g["type"] != "사회주택":   # 사회주택은 일부 기준을 일부러 비운 공고가 있어(읽기 문제 목록 있음) 값만 비교
            assert got["issues"] == [], (g["seq"], got["issues"])
        assert _strip(got) == _strip(g["terms"]), g["seq"]
        n += 1
    assert n >= 5


def test_unsupported_kinds_have_no_terms():
    for g in GOLD:
        if g["type"] not in ("신혼·신생아 매입임대", "청년 매입임대", "장기전세", "사회주택", "행복주택", "청년안심주택"):
            assert parse_sh_terms(_text(g["seq"]), g["type"]) is None, g["seq"]


def test_income_table_mismatch_blanks_income():
    """공고문 소득표 금액이 앱의 도시근로자 2025 × 퍼센트와 다르면 소득 기준을 비운다(→ 화면 '공고문 확인')"""
    t = _text("310650").replace("4,693,016", "4,793,016")
    r = parse_newlywed(t)
    assert r["issues"] and all(g["income_pct"] is None for g in r["groups"] if g["key"] != "지원대상한부모")
    t = _text("310950").replace("4,576,036", "4,576,999")
    assert parse_youth(t)["groups"][0]["income_pct"] is None


def test_exempt_needs_sentence():
    """'지원대상 한부모가족 … 소득·자산검증 불필요' 문장이 없으면 면제로 보지 않는다"""
    t = _text("310650").replace("자산검증 불필요", "자산검증 필요")
    g = [x for x in parse_newlywed(t)["groups"] if x["key"] == "지원대상한부모"][0]
    assert g["exempt"] is False and g["income_pct"] == {"2": 80, "3+": 70}


def test_youth_without_single_sentence_flags_issue():
    t = _text("310950").replace("혼인 중이 아닐 것", "").replace("미혼의 청년", "청년")
    r = parse_youth(t)
    assert "미혼 요건 문장 못 찾음" in r["issues"]


def test_jeonse_schedule_golden():
    """장기전세 순위별 접수일 (기능 sh_jeonse) — 정답 tests/golden/sh_rental.json ranks"""
    from app.sh_terms import jeonse_schedule
    n = 0
    for g in GOLD:
        if "ranks" in g:
            assert jeonse_schedule(_text(g["seq"]), g["posted"]) == g["ranks"], g["seq"]
            n += 1
    assert n >= 1


def test_jeonse_income_table_mismatch_blanks_income():
    """장기전세 소득표 금액이 도시근로자 2025 × % 와 다르면 소득 기준을 비운다(→ 화면 '공고문 확인')"""
    from app.sh_terms import parse_jeonse
    t = _text("309467").replace("8,576,850원", "8,676,850원")
    r = parse_jeonse(t)
    assert r["issues"] and all(g["income_pct"] is None for g in r["groups"])
    t = _text("309467").replace("상기의 출생자녀에 따른 가산과 중복적용되지 않음", "")
    assert all(g["income_pct"] is None for g in parse_jeonse(t)["groups"])   # 맞벌이·출산 가산 중복 여부를 모르면 소득 판정 안 함


def test_mirinae_not_read_as_jeonse():
    """미리내집(장기전세Ⅱ)은 신혼·출산 가구 대상이라 기준이 달라 읽지 않는다"""
    from app.sh_terms import parse_jeonse
    assert parse_jeonse("미리내집(장기전세주택Ⅱ) 입주자 모집 " + _text("309467")) is None


def test_social_unread_notices_stay_unsupported():
    """사회주택 중 형식이 섞이거나 기준이 둘인 공고는 읽지 않는다(→ 화면 '판정 미지원') — 정답 데이터 social_unread"""
    from app.sh_terms import parse_social
    d = json.loads((ROOT / "tests/golden/sh_rental.json").read_text(encoding="utf-8"))
    for seq in d["social_unread"]:
        assert parse_social(_text(seq)) is None, seq


def test_social_wrong_income_table_blanks_income():
    """사회주택 소득표가 도시근로자 2025 × % 와 다르면(지난해 표·다른 비율) 소득을 비운다 — 310037 표를 1천원 바꾸면 비움"""
    from app.sh_terms import parse_social
    r = parse_social(_text("310037").replace("7,039천원", "7,139천원"))
    assert all(g["income_pct"] is None for g in r["groups"])
    r = parse_social(_text("310037").replace("세대 구성원 전원의 세전소득", "본인의 세전소득"))
    assert all(g["income_pct"] is None for g in r["groups"])


def test_social_lower_income_table_kept_as_amounts():
    """표 금액이 모두 도시근로자 2025 × % 보다 낮으면(쌍문생활 310575 '1인가구 2인가구 3인가구 4,317천원 이하 6,582천원 이하 9,152천원 이하')
    비율과 표 금액을 함께 둔다 — 화면은 표 이하 충족, 둘 사이 확인 (2026-10-14 사용자 '이어서 고쳐줘')"""
    from app.sh_terms import parse_social
    g = parse_social(_text("310575"))["groups"][0]
    assert g["income_pct"] == {"1": 120, "2": 120, "3+": 120} and g["income_amt"] == {"1": 4317000, "2": 6582000, "3": 9152000}
    r = parse_social(_text("310575").replace("9,152천원", "9,952천원"))   # 3인 금액이 120% 계산보다 높으면 어느 쪽인지 몰라 비움
    assert r["groups"][0]["income_pct"] is None


def test_happy_income_table_mismatch_blanks_income():
    """SH 행복주택(기능 sh_happy): 소득표 100% 줄이 도시근로자 2025 × % 와 다르면(지난해 표) 소득 기준을 비운다 — 2025년 공고(298109)가 그 예"""
    from app.sh_terms import parse_happy
    t = _text("309337").replace("4,576,036", "4,576,999")
    r = parse_happy(t)
    assert r["issues"] and all(g["income_pct"] is None for g in r["groups"])
    old = (ROOT / "evidence/qa/sh-archive/298109.txt").read_text(encoding="utf-8", errors="replace")
    r = parse_happy(old)
    assert all(g["income_pct"] is None for g in r["groups"]) and any("소득표" in i for i in r["issues"])


def test_happy_newcomer_and_dual_need_sentence():
    """사회초년생·맞벌이 가산은 공고문 문장이 있을 때만"""
    from app.sh_terms import parse_happy
    t = _text("309337")
    r = parse_happy(t.replace("나이에 관계없이", "나이 기준에 맞는"))
    assert not [g for g in r["groups"] if g["key"] == "청년"][0].get("newcomer")
    r = parse_happy(t.replace("맞벌이 신혼부부의 경우 120퍼센트 이하", "").replace("맞벌이 신혼부부의 경우 120", ""))
    assert [g for g in r["groups"] if g["key"] == "신혼부부·한부모"][0].get("dual_add") is None


def test_youth_safe_rules():
    """SH 청년안심주택(기능 sh_youth_safe): 소득표가 올해 기준과 다르면 청년 소득 비움, 2순위 문장이 없으면 3순위만(tier_note 없음 → 넘으면 미충족)"""
    from app.sh_terms import parse_youth_safe, _flat
    t = _flat(_text("309925").replace("\x00", " "))
    r = parse_youth_safe(t.replace("4,576,036", "4,576,999"))
    assert [g for g in r["groups"] if g["key"] == "청년"][0]["income_pct"] is None and r["issues"]
    r = parse_youth_safe(t.replace("2순위 일반 - 본인과 부모의", "2순위 일반 - 본인 및 형제의"))
    y = [g for g in r["groups"] if g["key"] == "청년"][0]
    assert "tier_note" not in y and "청년 2순위 기준 못 읽음" in r["issues"]
    r = parse_youth_safe(t.replace("차상위계층은 소득·자산검증 불필요", "차상위계층도 소득·자산검증 필요"))
    assert [g for g in r["groups"] if g["key"] == "지원대상한부모"][0]["exempt"] is False
    old = (ROOT / "evidence/qa/sh-archive/298207.txt").read_text(encoding="utf-8", errors="replace")   # 2025년 3차: 지난해 소득표
    assert [g for g in parse_youth_safe(old)["groups"] if g["key"] == "청년"][0]["income_pct"] is None


def test_jeonse_52_big_table_title():
    """제52차 장기전세(SH-315155, 2026-12-21 공고): 60㎡ 초과 소득표 제목이 '60㎡ 초과 - 우선공급 포함 가구원수별 …' 로 바뀌어 소득 기준을 못 읽던 것 (2026-12-22).
    원문을 세션이 직접 읽음 — evidence/sh/315155.txt: '60㎡ 이하 (건설형 3·4순위, 매입형) - 우선공급 포함 … 기준 105% … 맞벌이인 경우 140%',
    '60㎡ 초과 - 우선공급 포함 … 기준 150% … 맞벌이인 경우 200%', '총자산 66,200만원 이하 자동차 4,542만원 이하'."""
    from app.sh_terms import parse_jeonse
    r = parse_jeonse(_text("315155"))
    assert r["issues"] == []
    assert [(g["key"], g["income_pct"]["3+"], g["dual_add"], g["asset_manwon"], g["car_manwon"]) for g in r["groups"]] == \
        [("일반·60이하", 105, 35, 66200, 4542), ("일반·60초과", 150, 50, 66200, 4542)]
