"""LH 공고문 첨부 고르기 — 요약본이 같이 붙으면 본 공고문을 받는다 (2026-12-04 고흥도양 2015122300021116)"""
from app.lh_rental import pick_notice_pdf

U = "https://apply.lh.or.kr/lhapply/lhFile.do?fileid="


def _f(kind, name, fid):
    return {"kind": kind, "name": name, "url": U + fid}


def test_summary_first_then_full():
    # 2015122300021116 실제 첨부 순서(docs/lh-rental.json 2026-12-04)
    files = [
        _f("기타 첨부파일", "[양식1-필수]개인정보수집이용및제3자제공동의서.hwpx", "69701568"),
        _f("공고문(hwp)", "고흥도양_통합공공임대주택(고령자복지주택)_공고문요약_최종.hwpx", "69740119"),
        _f("공고문(PDF)", "고흥도양_통합공공임대주택(고령자복지주택)_공고문요약_최종.pdf", "69740110"),
        _f("공고문(hwp)", "고흥도양_통합공공임대주택(고령자복지주택)_최초_입주자_모집공고(안)(2026.12.03.공고)_최종.hwpx", "69740098"),
        _f("공고문(PDF)", "고흥도양_통합공공임대주택(고령자복지주택)_최초_입주자_모집공고(안)(2026.12.03.공고)_최종.pdf", "69740100"),
        _f("카탈로그", "고흥도양통합공공임대주택팸플릿최종.pdf", "69701556"),
    ]
    assert pick_notice_pdf(files) == U + "69740100"


def test_single_pdf_unchanged():
    files = [_f("공고문(PDF)", "어느 단지 입주자모집공고.pdf", "1"), _f("카탈로그", "팸플릿.pdf", "2")]
    assert pick_notice_pdf(files) == U + "1"


def test_only_summary_falls_back():
    # 본 공고문이 없으면 예전처럼 첫 공고문 PDF(요약본이라도)
    files = [_f("공고문(PDF)", "공고문요약.pdf", "9")]
    assert pick_notice_pdf(files) == U + "9"


def test_none():
    assert pick_notice_pdf([_f("기타 첨부파일", "양식.hwpx", "3")]) is None


# ── 같은 공고 본 공고문의 새 꼴 두 가지 (2026-12-04) ──
def test_income_add_per_plain_basis_needs_table_match():
    """'8인을 초과하는 가구의 기준소득은 1인 증가 시마다, 959,198원씩' — 100% 열 8인 − 7인 과 같을 때만 받는다"""
    from pathlib import Path
    from app.lh_terms import income_add_per
    t = (Path(__file__).resolve().parents[1] / "evidence/lh/2015122300021116.txt").read_text(encoding="utf-8")
    assert income_add_per(t) == 959198
    assert income_add_per(t.replace("959,198원씩", "959,199원씩")) is None      # 표와 안 맞으면 읽지 않음
    assert income_add_per("8인을 초과하는 가구의 기준소득은 1인 증가 시마다, 959,198원씩 증가합니다.") is None   # 표가 없으면 읽지 않음


def test_rent_row_after_rejected_row_gets_its_own_group():
    """계 ≠ 계약금 + 잔금 인 줄(원문 오타)이 버려진 뒤, 다음 줄 금액에 버려진 줄의 구간 이름을 붙이지 않는다"""
    from app.lh_terms import parse_lh_rents
    t = ("【41AS】 구간별 임대조건 임대보증금 월임대료 계 계약금(5%) 잔금(95%) "
         "1구간 8,932,000 446,600 8,485,400 124,410 + - 8,932,000 124,410 - 5,000,000 3,932,000 138,990 "
         "2구간 10,208,000 510,400 9,767,600 142,190 + - 10,208,000 142,190 - 6,000,000 4,208,000 159,690 "
         "3구간 12,761,000 638,050 12,122,950 177,740 + - 12,761,000 177,740 - 7,000,000 5,761,000 198,150 ")
    rows = {(r["group"], r["deposit"], r["rent"]) for r in parse_lh_rents(t, ["41AS"])}
    assert rows == {("1구간", 8932000, 124410), ("3구간", 12761000, 177740)}
