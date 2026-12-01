"""지방 공사 공고문 찾기 점검(tools/qa/local_notice_probe.py)의 링크 뽑기 — 네트워크 없이 (2026-12-02)."""
from tools.qa.local_notice_probe import links


def test_links_split_files_and_posts():
    h = ('<a href="/upload/notice.pdf">공고문.pdf</a>'
         '<a href="javascript:void(0)" onclick="fn_fileDown(\'123\')">첨부</a>'
         '<a href="/board/view?id=9">안양시 청년임대주택 모집공고</a>'
         '<a href="/x">회사소개</a>'
         '<a href="/f?name=%EA%B3%B5%EA%B3%A0.hwp">입주자모집공고문.hwp</a>')
    files, posts = links(h, "https://auchome.auc.or.kr/b/")
    assert [f["href"] for f in files] == ["https://auchome.auc.or.kr/upload/notice.pdf", "javascript:void(0)", "https://auchome.auc.or.kr/f?name=%EA%B3%B5%EA%B3%A0.hwp"]
    assert files[1]["onclick"] == "fn_fileDown('123')"          # 자바스크립트 내려받기는 onclick 을 남긴다
    assert [p["text"] for p in posts] == ["안양시 청년임대주택 모집공고"]   # '회사소개'는 버림
