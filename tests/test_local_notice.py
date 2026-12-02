"""지방 공사 공고문 받기·읽기 (app/local_notice.py, 기능 local_rental_read, 2026-12-02).

정답은 안양도시공사 '안양시 청년임대주택(행복주택) 예비입주자 우선공급 모집 [공고일 : 2026. 11. 30.]'(마이홈포털 pblancId 21629,
누리집 공지사항 글 281 첨부 '청년임대주택 예비입주자 모집공고문(삼신6차,비산초교).pdf')의 글 evidence/local/LOC-21629.txt 에서 직접 읽은 값:
  78줄 '◾ 신청기간 : 2026.12.14.(월) 10:00 ~ 12.18.(금) 17:00' (인터넷 청약) — 마이홈포털 API 는 2026-11-30~2027-03-31
  167~187줄 '◆ 임대조건 … 삼신6차 아파트 59 소득 없는 청년 115,260,000 11,526,000 103,734,000 470,640 …'
목록·상세 화면은 evidence/qa/local-probe/extra-auc-notice_list.txt · extra-auc-notice_view-281.txt (Actions local-probe.yml 이 받은 것).
"""
from pathlib import Path

import app.local_notice as LN
from app import local_rental

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / "evidence" / "local" / "LOC-21629.txt").read_text(encoding="utf-8")
NAME = "안양시 청년임대주택(행복주택) 예비입주자(우선공급) 모집공고(삼신6차,비산초교)"


def test_apply_window_from_notice_not_api():
    a = LN.read_apply(TEXT)
    assert (a["apply_start"], a["apply_end"], a["apply_time"]) == ("2026-12-14", "2026-12-18", "2026.12.14 10:00 ~ 2026.12.18 17:00")
    assert "인터넷 청약" in a["quote"]


def test_rent_table():
    R = LN.read_rents(TEXT)
    assert [(r["complex"], r["type"], r["group"], r["deposit"], r["rent"]) for r in R] == [
        ("삼신6차아파트", "59", "소득 없는 청년", 115260000, 470640),
        ("삼신6차아파트", "59", "소득 있는 청년", 122040000, 498330),
        ("삼신6차아파트", "59", "(예비)신혼부부, 한부모가족, 다자녀가구", 135600000, 553700),
        ("비산초교주변", "", "소득 없는 청년", 153153000, 612610),       # 비산초교 줄에는 형 숫자가 없다 — 앞 지구의 59 를 빌리지 않음
        ("비산초교주변", "", "소득 있는 청년", 162162000, 648640),
        ("비산초교주변", "", "(예비)신혼부부, 한부모가족, 다자녀가구", 180180000, 720720)]


def test_rent_row_rejected_when_numbers_do_not_pair():
    bad = TEXT.replace("115,260,000 11,526,000 103,734,000", "115,260,000 11,526,000 103,000,000")   # 계약금 + 잔금 ≠ 보증금
    assert all(r["deposit"] != 115260000 for r in LN.read_rents(bad))


def test_find_post_and_pdf_on_agency_pages():
    lst = (ROOT / "evidence" / "qa" / "local-probe" / "extra-auc-notice_list.txt").read_text(encoding="utf-8")
    items = LN.auc_list(lst)
    assert items[0] == ("281", "청년임대주택(행복주택) 예비입주자(우선공급) 모집 공고(삼신6차, 비산초교 주변)")
    assert LN.pick(items, NAME) == "281"
    assert LN.pick(items, "광주 남구 국민임대 예비입주자 모집") is None   # 겹치는 낱말이 적으면 고르지 않음
    view = (ROOT / "evidence" / "qa" / "local-probe" / "extra-auc-notice_view-281.txt").read_text(encoding="utf-8")
    assert LN.auc_pdf(view) == ("209", "466", "청년임대주택 예비입주자 모집공고문(삼신6차,비산초교).pdf")


def test_collector_fills_schedule_and_rents(monkeypatch, tmp_path):
    N = {"id": "LOC-21629", "inst": "안양도시공사", "name": NAME, "url": "https://auchome.auc.or.kr",
         "schedule": [{"complex": "평촌두산위브더프라임아파트", "apply_start": "2026-11-30", "apply_end": "2027-03-31", "winner": "2027-03-31"}],
         "rents": [{"complex": "평촌두산위브더프라임아파트", "type": "아파트", "group": None, "deposit": 135600000, "rent": 553700}]}   # 12-02 실제 API 값(계층 없음)
    monkeypatch.setitem(LN.HOSTS, "auchome.auc.or.kr", lambda name, client, log: {"pdf": b"%PDF-x", "file": "공고문.pdf", "post": "281"})
    monkeypatch.setattr("app.notice_pdf.pdf_text", lambda data: TEXT)
    monkeypatch.setattr(local_rental, "TXT", tmp_path)
    log = []
    assert local_rental.read_notices([N], log, client=object()) == 1
    s = N["schedule"][0]
    assert (s["apply_start"], s["apply_end"], s["winner"]) == ("2026-12-14", "2026-12-18", "2027-03-31")   # 발표일은 API 값 그대로
    assert len(N["rents"]) == 6 and N["read"]["rents_api"][0]["deposit"] == 135600000   # 공고문 6줄이 API 1줄보다 우선, API 값은 대조용
    assert N["read"]["file"] == "공고문.pdf" and N["read"]["apply_api"] == [["2026-11-30", "2027-03-31"]]
    assert (tmp_path / "LOC-21629.txt").exists()
    assert "API ['2026-11-30', '2027-03-31']" in log[-1]


def test_unknown_agency_is_left_alone():
    N = {"id": "LOC-1", "inst": "광주광역시도시공사", "name": "x", "url": "https://www.gmcc.co.kr/board", "schedule": [], "rents": []}
    assert local_rental.read_notices([N], [], client=object()) == 0 and "read" not in N
