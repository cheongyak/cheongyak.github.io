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
