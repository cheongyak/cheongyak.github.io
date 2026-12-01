"""LH 임대조건 표 줄의 주택형·단지 이름 다듬기 (2026-12-02).
원문을 세션이 직접 읽어 확인한 값:
- 서울가좌,휘경 행복주택 예비입주자 모집공고(2026.11.30) 2015122300021145 — evidence/lh/2015122300021145.txt 80~190줄 (확인 2026-12-02)
  가좌 16 대학생 37,400천·155,830 / 16 청년 39,600천·165,000 / 29 주거급여 59,400천·247,500 (29.66㎡), 60,000천·250,000 (29.98㎡)
  / 36 신혼부부·한부모 94,800천·395,000, 휘경 14A 대학생 36,720천·153,000 / 14B 대학생(주거약자용) 36,040천·150,160
- [선계약후검증]이천갈산3 국민임대주택 추가 모집 2015122300021124 — evidence/lh/2015122300021124.txt 187~193줄 (확인 2026-12-02)
  51형 34,045,000·232,850 (46형 줄은 원문의 계 27,508,000 ≠ 계약금 1,375,000 + 잔금 26,132,600 이라 읽지 않음)
"""
import json
from pathlib import Path

from app.lh_terms import parse_lh_rents, tidy_rents

ROOT = Path(__file__).resolve().parents[1]
GAJWA = [{"complex": "서울가좌역 행복주택", "type": "16형(대학생)", "area": 16.19}, {"complex": "서울가좌역 행복주택", "type": "16형(청년)", "area": 16.19},
         {"complex": "서울가좌역 행복주택", "type": "29형(주거급여)", "area": 29.66}, {"complex": "서울가좌역 행복주택", "type": "36형(신혼부부)", "area": 36.39},
         {"complex": "서울휘경 행복주택", "type": "14A(대학생)", "area": 14.97}, {"complex": "서울휘경 행복주택", "type": "14B(대학생)", "area": 14.97}]


def _row(c, t, d, r, g=None):
    return {"complex": c, "type": t, "group": g, "deposit": d, "rent": r}


def test_gajwa_no_wrong_type_shown():
    """가좌·휘경: 금액 7줄은 원문 그대로, 주택형 이름은 원문과 같거나(36형의 전용면적 36.39·29·29.98·14A) '공고문 확인'(type_unsure) — 틀린 이름을 보여 주지 않는다."""
    from app.lh_pdf_merge import read_all
    texts = {"pypdf": (ROOT / "evidence/lh/2015122300021145.txt").read_text(encoding="utf-8")}
    for k in ("pdfium", "plumber"):
        texts[k] = (ROOT / "evidence/lh" / k / "2015122300021145.txt").read_text(encoding="utf-8")
    tables = json.loads((ROOT / "evidence/lh/plumber/2015122300021145.tables.json").read_text(encoding="utf-8"))
    m = read_all(texts, "행복주택", "서울가좌,휘경 행복주택 예비입주자 모집공고(2026.11.30)", "서울특별시", [u["type"] for u in GAJWA], True, tables)
    rows = tidy_rents(m["rents"], GAJWA)
    truth = {(37400000, 155830): "16", (39600000, 165000): "16", (59400000, 247500): "29", (60000000, 250000): "29.98",
             (94800000, 395000): "36.39", (36720000, 153000): "14A", (36040000, 150160): "14B"}
    assert {(r["deposit"], r["rent"]) for r in rows} == set(truth)
    for r in rows:
        assert r.get("type_unsure") or r["type"] == truth[(r["deposit"], r["rent"])], r
        assert r["complex"] is None, r      # '콘크 리트'·'자녀'·'개별 수급자' 는 단지 이름이 아니다
    by = {(r["deposit"], r["rent"]): r for r in rows}
    assert by[(94800000, 395000)]["type"] == "36.39" and not by[(94800000, 395000)].get("type_unsure")
    assert by[(60000000, 250000)]["type"] == "29.98"


def test_icheon_type_not_joined_across_amounts():
    """이천갈산3: 앞 줄(46)과 사이에 금액이 있었으면 주택형을 묶지 않는다 — 34,045,000·232,850 은 51형."""
    t = (ROOT / "evidence/lh/2015122300021124.txt").read_text(encoding="utf-8")
    rows = parse_lh_rents(t, ["46", "51"])
    assert [(r["complex"], r["type"], r["deposit"], r["rent"]) for r in rows] == [("이천갈산3", "51", 34045000, 232850)]


def test_adjacent_types_still_joined():
    """금액 없이 붙어 있는 주택형('25A 25B')은 지금처럼 한 줄로 묶는다."""
    t = "임대보증금 계약금 잔금 월임대료 가나단지 25A 25B 10,000,000 500,000 9,500,000 100,000"
    assert [r["type"] for r in parse_lh_rents(t, [])] == ["25A/25B"]


def test_tidy_mixed_parts():
    u = [{"complex": "대구신서 A-5", "type": "26A", "area": 26.92}, {"complex": "원주푸른숨10단지", "type": "36", "area": 36.71}, {"complex": "고창무장 1블록", "type": "29B", "area": 29.75}]
    got = tidy_rents([_row("대구신서", "13/26A", 11801000, 163600), _row("원주푸른숨", "10/36", 10637000, 212770), _row("고창무장", "63.290/29B", 5801000, 118290),
                      _row("해당없음", "36", 1, 1)], u)
    assert [(r["complex"], r["type"], r.get("type_unsure", False)) for r in got] == [("대구신서", "26A", False), ("원주푸른숨", "36", False), ("고창무장", "29B", False), (None, "36", False)]


def test_tidy_unsure_and_kept():
    """공급 주택형과 동떨어진 정수(최대 거주기간 10·20)는 '공고문 확인', 전용면적 꼴(30.48)·반올림(31 ↔ 30.48)은 그대로."""
    u = [{"complex": "나주용산", "type": "26.34", "area": 26.34}, {"complex": "나주용산", "type": "30.48", "area": 30.48}]
    got = tidy_rents([_row(None, "10", 1, 1), _row(None, "20", 1, 1), _row(None, "31", 1, 1), _row(None, "26", 1, 1), _row(None, "46.6469", 1, 1)], u)
    assert [r.get("type_unsure", False) for r in got] == [True, True, False, False, True]
    got = tidy_rents([_row(None, "30.48", 1, 1)], [{"complex": "서귀포 동홍(3)", "type": "40.9400", "area": 26.34}])   # 서귀포동홍3 21084: 공급 API 에 없는 30.48 형
    assert got[0]["type"] == "30.48" and not got[0].get("type_unsure")


def test_tidy_without_units_is_noop():
    rows = [_row("콘크 리트", "10/36", 1, 1)]
    assert tidy_rents(rows, []) == rows
