"""GH 임대 공고문 접수 기간이 순위별 줄('[1순위] 26.12.09(수) … [2, 3순위] 26.12.10(목) ~ 26.12.11(금)')로만 적혀 있으면
못 읽어 '공고문 확인'으로 남던 것 (app/sh_rental._rank_rows_period, 2026-12-01 밤 자동 개선).

정답(공고문 원문을 직접 읽어 확인, 2026-12-01):
- GH-65322 (의정부)탑석센트럴자이(49형) 장기전세 입주자 모집(공고일 2026.11.06.) evidence/gh/65322.txt —
  선정절차 표 '인터넷 청약접수 … ‘26.11.16.( ) 목 11.19.( ) ～', 공급일정 '순위 1 월 ‘26.11.16.( )' · '순위 2 화 ‘26.11.17.( )' ·
  '순위 3 수 ‘26.11.18.( )' · '월평균 소득 초과 50% ~ 이하 70% 1~3 순위 목 ‘26.11.19.( )' → 접수 2026-11-16 ~ 2026-11-19
- GH-65397 2026년 2차 청년 매입임대(공고 제2026-0587호, 2026.11.27.) evidence/gh/65397.txt — '청약신청 [1순위] 26.12.09(수) 10:00~17:00
  [2, 3순위] 26.12.10(목) 10:00 ~ 26.12.11(금) 17:00' → 2026-12-09 ~ 2026-12-11 (손 세션이 원문으로 확인한 보강 파일 evidence/gh/extra/65397.json 과 같음)
"""
import json
from pathlib import Path

from app import gh_extra as G
from app.sh_rental import apply_period

ROOT = Path(__file__).resolve().parents[1]


def _rng(r):
    return r and (r["apply_start"], r["apply_end"])


def test_gh_65322_rank_rows_scrambled_table():
    r = apply_period((ROOT / "evidence/gh/65322.txt").read_text(encoding="utf-8"), "2026-11-06")
    assert _rng(r) == ("2026-11-16", "2026-11-19") and r["rank1"] is False


def test_gh_65397_rank_rows_bracket():
    r = apply_period((ROOT / "evidence/gh/65397.txt").read_text(encoding="utf-8"), "2026-11-27")
    assert _rng(r) == ("2026-12-09", "2026-12-11")
    x = json.loads((ROOT / "evidence/gh/extra/65397.json").read_text(encoding="utf-8"))
    assert _rng(r) == (min(s["apply_start"] for s in x["schedule"]), max(s["apply_end"] for s in x["schedule"]))


def test_golden_gh_rental():
    """정답 데이터(tests/golden/gh_rental.json, 원문 확인 값)와 저장된 공고문 글에서 읽은 접수 기간이 같아야 한다."""
    for g in json.loads((ROOT / "tests/golden/gh_rental.json").read_text(encoding="utf-8"))["notices"]:
        r = apply_period((ROOT / "evidence/gh" / f"{g['no']}.txt").read_text(encoding="utf-8"), g["posted"])
        assert _rng(r) == (g["apply"]["apply_start"], g["apply"]["apply_end"]), g["no"]


def test_rank_rows_stop_at_next_stage():
    """순위가 다시 1로 돌아가면 다음 단계(서류제출 대상자 발표 등)의 순위별 날짜 — 마감일을 늦게 잡지 않는다 (다른 눈 검토)."""
    r = apply_period("청약신청 [1순위] 26.12.09(수) [2순위] 26.12.10(목) 서류제출 대상자 발표 [1순위] 26.12.18(금) [2순위] 26.12.21(월)", "2026-11-27")
    assert _rng(r) == ("2026-12-09", "2026-12-10")
    r = apply_period("신청접수 순위 1 월 ‘26.12.07.( ) 순위 2 화 ‘26.12.08.( ) 서류제출 순위 1 ‘26.12.15.( ) 순위 2 ‘26.12.16.( )", "2026-11-27")
    assert _rng(r) == ("2026-12-07", "2026-12-08")


def test_quote_keeps_time_range():
    r = apply_period((ROOT / "evidence/gh/65397.txt").read_text(encoding="utf-8"), "2026-11-27")
    assert "10:00~17:00" in r["quote"] and "26.12.11(금) 17:00" in r["quote"]


def test_rank_rows_negative():
    ok = "청약신청 [1순위] 26.12.09(수) 10:00~17:00 [2, 3순위] 26.12.10(목) 10:00 ~ 26.12.11(금) 17:00"
    assert _rng(apply_period(ok, "2026-11-27")) == ("2026-12-09", "2026-12-11")
    assert apply_period("청약신청 [1순위] 26.12.09(수) 10:00~17:00 안내", "2026-11-27") is None                         # 줄 하나뿐
    assert apply_period("청약신청 [2순위] 26.12.09(수) [3순위] 26.12.10(목)", "2026-11-27") is None                     # 첫 줄이 1순위 아님
    assert apply_period("청약신청 [1순위] 26.12.10(목) [2순위] 26.12.09(수)", "2026-11-27") is None                     # 날짜가 거꾸로
    assert apply_period("청약신청 [1순위] 26.12.01(화) [2순위] 26.12.20(일)", "2026-11-27") is None                     # 14일 넘음
    assert apply_period("청약신청 [1순위] 25.12.09(화) [2순위] 25.12.10(수)", "2026-11-27") is None                     # 등록일보다 한참 전
    assert apply_period("서류접수 [1순위] 26.12.09(수) [2순위] 26.12.10(목)", "2026-11-27") is None                     # 서류 접수
    assert apply_period("우편 신청접수 [1순위] 26.12.09(수) [2순위] 26.12.10(목)", "2026-11-27") is None               # 우편 접수


def test_extra_rows_kept_when_rule_reads_same_range(tmp_path):
    """읽기 규칙이 같은 전체 기간을 읽어도 순위별 줄·시간이 있는 보강 값(65397)을 그대로 쓴다."""
    raw = (ROOT / "evidence/gh/extra/65397.json").read_text(encoding="utf-8")
    (tmp_path / "65397.json").write_text(raw, encoding="utf-8")
    text = (ROOT / "evidence/gh/65397.txt").read_text(encoding="utf-8")
    r = apply_period(text, "2026-11-27")
    rec = {"id": "GH-65397", "schedule": [{"complex": None, "apply_start": r["apply_start"], "apply_end": r["apply_end"], "rank1": False, "quote": r["quote"]}],
           "close": r["apply_end"]}
    lines = G.apply(rec, text, tmp_path)
    assert [s["complex"] for s in rec["schedule"]] == ["1순위 접수", "2·3순위 접수"] and rec["close"] == "2026-12-11"
    assert not any("다름" in ln for ln in lines) and rec["extra"]["times"]
