"""기능 gh_apply (2026-12-23 운영자 '1234전부진행' ① GH주택청약센터를 수집 원천으로). 화면 구조는 2026-12-23 '근거 자료 모으기'가 받은 그대로
(tests/fixtures/gh_apply/list.html = 청약공고 > 임대주택 목록, detail.html = 공고 864 남광신우부영7 상세)."""
import json
from pathlib import Path

from app import gh_rental as G

ROOT = Path(__file__).resolve().parents[1]
FX = ROOT / "tests/fixtures/gh_apply"
LIST = (FX / "list.html").read_text(encoding="utf-8", errors="replace")
DETAIL = (FX / "detail.html").read_text(encoding="utf-8", errors="replace")


class R:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


class C:
    def __init__(self, detail=DETAIL):
        self.detail, self.posts, self.gets = detail, [], []

    def get(self, url, **k):
        self.gets.append(url)
        return R(LIST)

    def post(self, url, data=None):
        self.posts.append((url, data))
        return R(self.detail)


def test_list_rows():
    rows = G.apply_rows(LIST)
    assert len(rows) == 10
    a = next(r for r in rows if "안양냉천" in r["title"])
    assert a == {"previewYn": "N", "pbancNo": "844", "kind": "01", "type": "행복주택", "title": "안양냉천 경기행복주택 입주자 모집 공고", "posted": "2026-11-25", "close": "2026-12-09"}


def test_detail_files():
    fs = G.apply_files(DETAIL)
    assert [f["name"][-4:] for f in fs] == [".hwp", ".pdf"]
    assert fs[1]["url"].startswith("https://apply-cdn.gh.or.kr/sr/sr7150/selectFileDown.do?pbancNo=864&atchFileSn=1801923&atchFileDtlSn=6")
    assert G.pick_pdf(fs)["name"] == "(261204)_남광신우부영7_장기전세주택_입주자_및_예비입주자_모집공고(주택번호부여).pdf"


def test_center_lookup_matches_one_notice_by_title_and_date():
    c = C()
    files, msg, hit = G.apply_center(c, {"title": "(남양주)남광신우부영7(59형) 장기전세주택 입주자 및 예비입주자 모집", "date": "2026-12-04"})
    assert hit["pbancNo"] == "864" and len(files) == 2 and "공고문 2개" in msg
    assert c.posts == [(G.APPLY_DETAIL, {"previewYn": "N", "pbancNo": "864", "pbancKndCd": "01", "bizTyNm": "장기전세"})]


def test_center_lookup_refuses_when_unsure():
    # GH-65394 게시글 제목 '안양냉천 경기행복주택 입주자 모집' ↔ 목록 '… 입주자 모집 공고'(2026-11-25): 목록에서는 찾지만, 받은 상세가 다른 공고면 쓰지 않는다
    files, msg, hit = G.apply_center(C(), {"title": "안양냉천 경기행복주택 입주자 모집", "date": "2026-11-25"})
    assert files == [] and hit is None and "제목이 목록과 달라" in msg
    c = C()
    assert G.apply_center(c, {"title": "안양냉천 경기행복주택 입주자 모집", "date": "2026-11-26"})[1].endswith("못 찾음") and c.posts == []   # 공고일이 다름
    assert G.apply_center(C(), {"title": "장기전세주택 입주자 및 예비입주자 모집", "date": "2026-12-11"})[1].endswith("고르지 않음")           # 여럿이면 고르지 않음
    assert G.apply_center(C(), {"title": "모집", "date": None})[0] == []


def test_switch():
    assert json.loads((ROOT / "docs/config.json").read_text(encoding="utf-8"))["features"].get("gh_apply") is True
