"""2026-12-26 운영자 요청 (애드센스 5차 재요청 전): /rental/ 전체 색인 제외(rental_noindex_all) · /analysis/ 루트 HTML(analysis_root) ·
운영자 소개·문의 페이지 보강(trust_more) · 예치금 가이드 보강(deposit_more) · 애드센스 연동 방식 일관성(광고는 꺼 둠)."""
import json
import re
from pathlib import Path

from tools import seo_pages as S

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
F = json.loads((DOCS / "config.json").read_text(encoding="utf-8"))["features"]
NOINDEX = '<meta name="robots" content="noindex, follow">'


def text(rel: str) -> str:
    h = (DOCS / rel / "index.html").read_text(encoding="utf-8")
    m = re.search(r"<main[^>]*>(.*?)</main>", h, re.S)
    return re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", m.group(1) if m else h, flags=re.S)).strip()


def locs() -> list:
    return re.findall(r"<loc>https://cheongyakpass\.kr/([^<]*)</loc>", (DOCS / "sitemap.xml").read_text(encoding="utf-8"))


def test_switches_exist_and_ads_stay_off():
    assert all(F.get(k) is True for k in ("rental_noindex_all", "analysis_root", "trust_more", "deposit_more"))
    assert F.get("ads") is False
    assert (DOCS / "ads.txt").read_text(encoding="utf-8").strip().startswith("google.com, pub-")


def test_every_rental_page_is_noindex_and_out_of_sitemap():
    pages = list((DOCS / "rental").rglob("index.html"))
    assert len(pages) > 10
    for p in pages:
        h = p.read_text(encoding="utf-8")
        assert h.count(NOINDEX) == 1, p            # 한 번만, 빠짐없이
        assert "<h1" in h and "</main>" in h       # 페이지는 그대로 열림
    assert not [s for s in locs() if s.startswith("rental/")]


def test_rental_all_switch_off_means_thin_only(monkeypatch):
    monkeypatch.setattr(S, "DOCS", ROOT / "tests" / "nope")   # config 를 못 읽으면 꺼진 것으로 (적혀 있을 때만 켜짐)
    assert S.RENTAL_ALL() is False


def test_analysis_root_is_html_not_json():
    h = (DOCS / "analysis" / "index.html").read_text(encoding="utf-8")
    assert h.lstrip().lower().startswith("<!doctype html") and NOINDEX in h and "단지 분석 리포트" in h
    ids = json.loads((DOCS / "analysis" / "index.json").read_text(encoding="utf-8"))["ids"]   # 앱이 읽는 목록은 그대로
    assert ids and all(f'href="/analysis/{i}/"' in h for i in ids)
    assert "Disallow: /analysis/index.json" in (DOCS / "robots.txt").read_text(encoding="utf-8")
    assert "Disallow: /analysis/\n" not in (DOCS / "robots.txt").read_text(encoding="utf-8")   # 폴더를 막으면 하위 페이지의 noindex 를 검색엔진이 못 읽는다
    assert not [s for s in locs() if s.startswith(("analysis/", "notice/"))]


def test_deposit_guide_is_longer_and_keeps_law_numbers():
    t = text("guide/deposit")
    assert len(re.sub(r"\s", "", t)) >= 3000
    for w in ("자주 틀리는 사례", "지역별로 다시 보면", "85㎡ 이하 250만원, 102㎡ 이하 400만원, 135㎡ 이하 700만원, 모든 면적 1,000만원", "별표 2", "가상 사례"):
        assert w in t, w
    # 글의 금액이 앱이 쓰는 예치금 표(공고문과 매일 대조하는 값)와 같다
    app = (DOCS / "index.html").read_text(encoding="utf-8")
    m = re.search(r"ACCOUNT_DEPOSIT\s*=\s*(\{.*?\});", app, re.S)
    assert m
    nums = [int(x) for x in re.findall(r"\b(\d{3,4})\b", m.group(1))]
    assert sorted(set(nums)) == [200, 250, 300, 400, 500, 600, 700, 1000, 1500]


def test_operator_and_contact_pages():
    t = text("about/operator")
    assert len(t) >= 1500
    for w in ("데이터를 모으는 방법", "검증하는 방법", "업데이트 주기", "틀린 내용을 고치는 원칙", "매일 새벽", "매주", "정정 기록"):
        assert w in t, w
    c = (DOCS / "contact" / "index.html").read_text(encoding="utf-8")
    assert "문의·오류 제보" in c and "mailto:" in c and NOINDEX not in c and 'href="/about/operator/"' in c
    assert "contact/" in locs() and 'href="/contact/"' in (DOCS / "about/operator/index.html").read_text(encoding="utf-8")


def test_adsense_hookup_is_the_same_on_every_page():
    """연동 방식: 모든 페이지 <head> 에 계정 확인 메타 태그 하나 + ads.txt. 광고 스크립트(adsbygoogle.js)는 어느 페이지에도 고정으로 넣지 않는다
    (첫 화면 앱이 features.ads 가 켜지고 adsense_client 가 있을 때만 불러옴)."""
    cfg = json.loads((DOCS / "config.json").read_text(encoding="utf-8"))
    pages = [DOCS / "index.html"] + [DOCS / s / "index.html" for s in locs() if s]
    assert len(pages) >= 40
    for p in pages:
        h = p.read_text(encoding="utf-8")
        head = h[: h.index("</head>")]
        assert head.count('<meta name="google-adsense-account" content="ca-pub-8680972365235939">') == 1, p
        assert not re.search(r"<script[^>]+pagead2\.googlesyndication\.com", h), p
        assert "<ins class=\"adsbygoogle\"" not in head
    assert cfg["features"]["ads"] is False and not cfg.get("adsense_client")
