"""행복주택 계층 절 제목과 같은 꼴의 괄호 안 참조 '(3-4. 고령자 ■주거약자용 주택 참고)' (서울공릉·양원S1BL 2015122300021142, 2026-12-24 아침 자동 고치기).
고치기 전에는 이 괄호를 고령자 절 제목으로 잡아 그 뒤 글(주거전용면적 안내)을 고령자 절로 읽어 소득·총자산·자동차를 못 읽었다."""
from app.lh_terms import _happy_groups

XREF = "• 고령자에 배정된 주거약자용 주택은 3층 이하에 공급됩니다.(3-4. 고령자 ■주거약자용 주택 참고)\n• 주거전용면적은 주거의 용도로만 쓰이는 면적\n"
SEC = ("3-4. 고령자\n입주자모집공고일 현재, 무주택세대구성원으로서 아래의 요건을 모두 갖춘 65세 이상인 자\n"
       "① 해당 세대의 월평균소득이 전년도 도시근로자 가구원수별 가구당 월평균소득의 100퍼센트 이하 \n"
       "    ※ 단, 가구원수가 1인인 경우에는 120퍼센트, 2인인 경우에는 110퍼센트 이하일 것 \n"
       "② 해당 세대가 보유하고 있는 총 자산가액이 34,500만원 이하이고 총 자산 중 자동차가액이 4,542만원 이하\n")


def _elder(t):
    return next(g for g in _happy_groups(t)[0] if g["key"] == "고령자")


def test_skips_parenthesized_reference():
    g = _elder(XREF + "3-3. 신혼부부·한부모가족 계층 \n" + SEC)
    assert g["income_pct"] == {"1": 120, "2": 110, "3+": 100}
    assert g["asset_manwon"] == 34500 and g["car_manwon"] == 4542


def test_reference_without_closing_note_is_still_heading():
    # '참고)' 로 닫히지 않으면 참조로 보지 않는다 — 규칙을 넓히지 않음(그 자리를 제목으로 잡아 값은 비어 있게 됨)
    t = XREF.replace("주택 참고)", "주택") + SEC
    assert _elder(t)["income_pct"] is None


def test_stored_original():
    from pathlib import Path
    t = (Path(__file__).resolve().parents[1] / "evidence/lh/2015122300021142.txt").read_text(encoding="utf-8")
    g = _elder(t)
    assert (g["income_pct"], g["asset_manwon"], g["car_manwon"]) == ({"1": 120, "2": 110, "3+": 100}, 34500, 4542)
