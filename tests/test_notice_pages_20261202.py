"""공고문 쪽 경계 (app/notice_pdf.save_pages·pages_of, 2026-12-02) — 인용할 때 쪽 번호를 추정하지 않기 위한 것."""
import json

from app import notice_pdf
from app.notice_pdf import PAGE_ENDS, _sha, pages_of, pages_path, save_pages


def _fake(parts):
    text = "\n".join(parts)
    ends, n = [], 0
    for i, p in enumerate(parts):
        n += len(p) + (1 if i else 0)
        ends.append(n)
    PAGE_ENDS[_sha(text)] = ends
    return text


def test_pages_found_ignoring_spaces(tmp_path):
    text = _fake(["표지 2026. 12. 01", "주4) 입주시기 (10월-11월중)는\n협의가능", "입주 신청 확인금 입금 그리고 표지 2026. 12. 01"])
    tp = tmp_path / "1.txt"
    tp.write_text(text, encoding="utf-8")
    assert save_pages(tp, text) is True
    assert pages_of(tp, "입주시기(10월-11월중)는 협의가능") == [2]
    assert pages_of(tp, "입주 신청 확인금") == [3]
    assert pages_of(tp, "표지 2026.12.01") == [1, 3]
    assert pages_of(tp, "없는 문구") == []


def test_no_guess_when_text_differs(tmp_path):
    """다시 받은 글이 저장된 글과 다르면 쪽 경계를 적지 않는다(쪽 번호 = 확인 못 함). 곁 파일은 남겨 매번 다시 받지 않게 한다."""
    tp = tmp_path / "2.txt"
    tp.write_text("예전에 저장한 글", encoding="utf-8")
    assert save_pages(tp, _fake(["바뀐 글 1쪽", "2쪽"])) is False
    assert json.loads(pages_path(tp).read_text(encoding="utf-8"))["ends"] is None
    assert pages_of(tp, "예전") is None


def test_none_without_sidecar_or_after_edit(tmp_path):
    tp = tmp_path / "3.txt"
    tp.write_text("글", encoding="utf-8")
    assert pages_of(tp, "글") is None
    text = _fake(["가", "나"])
    tp.write_text(text, encoding="utf-8")
    save_pages(tp, text)
    tp.write_text(text + " 고침", encoding="utf-8")
    assert pages_of(tp, "가") is None


def test_pdf_text_records_page_ends(monkeypatch):
    class P:
        def __init__(self, t): self.t = t
        def extract_text(self): return self.t
    class R:
        def __init__(self, _): self.pages = [P("첫 쪽"), P(None), P("셋째 쪽")]
    import pypdf
    monkeypatch.setattr(pypdf, "PdfReader", R)
    t = notice_pdf.pdf_text(b"x")
    assert t == "첫 쪽\n\n셋째 쪽" and PAGE_ENDS[_sha(t)] == [3, 4, 9]
