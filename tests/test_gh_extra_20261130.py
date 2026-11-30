"""기능 gh_extra (2026-11-30): GH 공고문 보강 데이터 — 원문과 대조해 통과한 값만 붙는지.
정답: 경기주택도시공사 공고 제2026-0587호(2026.11.27., GH 글번호 65397) 공고문을 세션이 직접 읽어 확인한 값 (2026-11-30)."""
import copy
import json
from pathlib import Path

from app import gh_extra as G

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "evidence/gh/65397.txt").read_text(encoding="utf-8")
RAW = json.loads((ROOT / "evidence/gh/extra/65397.json").read_text(encoding="utf-8"))


def _sec(ok, sid):
    return next(s for s in ok["sections"] if s["id"] == sid)


def test_golden_gh_65397_passes_with_no_drop():
    ok, drop = G.check(RAW, TEXT)
    assert drop == []
    assert [(s["apply_start"], s["apply_end"]) for s in ok["schedule"]] == [("2026-12-09", "2026-12-09"), ("2026-12-10", "2026-12-11")]
    t = _sec(ok, "recruit")["table"]
    assert len(t["rows"]) == 17 and t["sum"] == {"col": 3, "groups": {"남부": 503, "북부": 114, "동부": 10}, "total": 627}
    assert ["남부", "오산", "세교동", "363"] in t["rows"] and ["북부", "파주", "금촌동", "50"] in t["rows"]
    m = {r[0]: r for r in _sec(ok, "money")["table"]["rows"]}
    assert "4,576,036원" in m["월평균 소득"][2] and "6,452,897원" in m["월평균 소득"][2] and "8,168,429원" in m["월평균 소득"][2]
    assert "34,500만원" in m["총자산"][2] and "25,100만원" in m["총자산"][3] and m["총자산"][1] == "검증 안 함"
    assert "4,542만원" in m["자동차"][2] and "4,542만원" in m["자동차"][3]
    assert {r["k"]: r["v"] for r in _sec(ok, "contact")["rows"]} == {"남부 매입임대주택센터": "031-214-8463~4", "북부 매입임대주택센터": "031-852-4208~9", "동부 매입임대주택센터": "031-567-2486~7"}


def test_wrong_number_row_is_dropped():
    x = copy.deepcopy(RAW)
    r = next(r for s in x["sections"] if s["id"] == "after" for r in s["rows"] if r["k"] == "입주")
    r["v"] = "계약체결일부터 90일 이내"
    ok, drop = G.check(x, TEXT)
    assert any("입주" in d and "90" in d for d in drop)
    assert "입주" not in [r["k"] for r in _sec(ok, "after")["rows"]]


def test_quote_not_in_notice_is_dropped():
    x = copy.deepcopy(RAW)
    x["sections"][0]["rows"][0]["q"] = ["경기주택도시공사 공고 제 2026-9999호"]
    ok, drop = G.check(x, TEXT)
    assert any("근거 문장이 원문에 없음" in d for d in drop)


def test_table_sum_and_cells_checked():
    x = copy.deepcopy(RAW)
    x["sections"][2]["table"]["sum"]["total"] = 700
    ok, drop = G.check(x, TEXT)
    assert _sec(ok, "recruit")["table"] is None and any("합계" in d for d in drop)
    y = copy.deepcopy(RAW)
    y["sections"][2]["table"]["rows"][6][3] = "999"
    y["sections"][2]["table"]["sum"] = None
    ok, drop = G.check(y, TEXT)
    assert _sec(ok, "recruit")["table"] is None and any("999" in d for d in drop)


def test_schedule_date_must_be_in_quote_and_changed_notice_detaches():
    x = copy.deepcopy(RAW)
    x["schedule"][0]["apply_start"] = x["schedule"][0]["apply_end"] = "2026-12-08"
    ok, drop = G.check(x, TEXT)
    assert len(ok["schedule"]) == 1 and any("2026-12-08" in d for d in drop)
    assert G.check(RAW, TEXT + "\n정정: 접수 기간 변경")[0] is None


def test_apply_fills_schedule_only_when_rule_did_not(tmp_path):
    (tmp_path / "65397.json").write_text(json.dumps(RAW, ensure_ascii=False), encoding="utf-8")
    rec = {"id": "GH-65397", "schedule": [], "close": None}
    G.apply(rec, TEXT, tmp_path)
    assert [s["complex"] for s in rec["schedule"]] == ["1순위 접수", "2·3순위 접수"] and rec["close"] == "2026-12-11" and rec["extra"]["sections"]
    rec2 = {"id": "GH-65397", "schedule": [{"apply_start": "2026-12-01", "apply_end": "2026-12-02"}], "close": "2026-12-02"}
    lines = G.apply(rec2, TEXT, tmp_path)
    assert rec2["schedule"][0]["apply_start"] == "2026-12-01" and any("다름" in ln for ln in lines)
    rec3 = {"id": "GH-1", "schedule": []}
    assert G.apply(rec3, TEXT, tmp_path) == [] and "extra" not in rec3


def test_screen_and_static_page_use_switch():
    h = (ROOT / "docs/index.html").read_text(encoding="utf-8")
    assert "function ghExtraHtml" in h and "on('gh_extra')" in h and "on('rent_dday_range')" in h
    assert "접수 기간 · 공고문 확인 " in h
    assert 'feature("gh_extra")' in (ROOT / "tools/seo_pages.py").read_text(encoding="utf-8")
