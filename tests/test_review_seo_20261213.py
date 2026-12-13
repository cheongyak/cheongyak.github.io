"""기능 review_seo (2026-12-13 운영자: 광고 재심사 동안 자동 생성 페이지를 검색 노출에서 뺌).
켜면: /analysis/* 페이지에 noindex, follow · sitemap 에 /notice/*, /analysis/* 없음 · 가이드 32편과 운영 페이지는 모두 있음. 페이지·링크는 그대로.
끄면: 그 이전처럼 공고·분석 페이지가 sitemap 에 실린다."""
import re
from pathlib import Path

from tools import build_static, seo_pages
from tools.qa import seo_static

ROOT = Path(__file__).resolve().parents[1]
NOINDEX = '<meta name="robots" content="noindex, follow">'
PAGE = ('<main><p>공고 설명</p><script type="application/ld+json">{"@type": "FAQPage"}</script>'
        '<script type="application/ld+json">{"@type": "BreadcrumbList"}</script></main>')
APAGE = PAGE.replace("FAQPage", "Article")


def _site(tmp_path, monkeypatch, sitemap_slugs, analysis_head=NOINDEX, on=True):
    for slug, body in (("notice/n1/", PAGE), ("analysis/n1/", analysis_head + APAGE)):
        p = tmp_path / slug / "index.html"
        p.parent.mkdir(parents=True)
        p.write_text(body, encoding="utf-8")
    urls = "".join(f"<url><loc>https://cheongyakpass.kr/{s}</loc><lastmod>2026-12-13</lastmod></url>" for s in sitemap_slugs)
    (tmp_path / "sitemap.xml").write_text(f"<urlset>{urls}</urlset>", encoding="utf-8")
    monkeypatch.setattr(seo_static, "DOCS", tmp_path)
    monkeypatch.setattr(seo_pages, "feature", lambda k: on or k != "review_seo")
    monkeypatch.setattr(seo_pages, "gather", lambda: ({}, {}))
    monkeypatch.setattr(seo_pages, "sitemap_skip", lambda recs, days=None: set())


def test_on_pages_absent_from_sitemap_pass(tmp_path, monkeypatch):
    _site(tmp_path, monkeypatch, [])
    r = seo_static.run()
    assert r["not_in_sitemap"] == [] and r["review_hidden"] == 1 and r["noindex"] == 1


def test_on_notice_in_sitemap_fails(tmp_path, monkeypatch):
    _site(tmp_path, monkeypatch, ["notice/n1/"])
    assert seo_static.run()["not_in_sitemap"] == ["notice/n1/ (review_seo 인데 sitemap 에 있음)"]


def test_on_analysis_without_noindex_fails(tmp_path, monkeypatch):
    _site(tmp_path, monkeypatch, [], analysis_head="")
    assert "analysis/n1/ (review_seo 인데 noindex 없음)" in seo_static.run()["not_in_sitemap"]


def test_off_is_as_before(tmp_path, monkeypatch):
    """꺼져 있으면 공고·분석 페이지는 sitemap 에 있어야 한다(없으면 'sitemap 빠짐')."""
    _site(tmp_path, monkeypatch, [], analysis_head="", on=False)
    assert sorted(seo_static.run()["not_in_sitemap"]) == ["analysis/n1/", "notice/n1/"]


def test_built_site_matches_switch():
    """지금 만들어진 docs: 스위치가 켜져 있으면 sitemap 에 공고·분석 주소가 없고, 가이드 전부와 운영 페이지가 있고, 분석 페이지는 모두 noindex."""
    sm = (ROOT / "docs/sitemap.xml").read_text(encoding="utf-8")
    locs = set(re.findall(r"<loc>https://cheongyakpass\.kr(/[^<]*)</loc>", sm))
    guides = {"/guide/" + p.parent.name + "/" for p in (ROOT / "docs/guide").glob("*/index.html")}
    assert len(guides) >= 32 and guides <= locs
    assert {"/", "/guide/", "/story/", "/about/", "/about/operator/", "/about/sources/", "/about/policy/", "/terms/", "/privacy/"} <= locs
    if build_static.feature("review_seo"):
        assert not [x for x in locs if x.startswith(("/notice/", "/analysis/"))]
        for p in (ROOT / "docs/analysis").glob("*/index.html"):
            assert NOINDEX in p.read_text(encoding="utf-8"), p
