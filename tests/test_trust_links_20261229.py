"""2026-12-29 운영자 요청 (애드센스 5차 재검토 전 신뢰성 보강): /contact/ 내부 링크(contact_links) · 신뢰 페이지 최종 검토일과 데이터 출처 보강(trust_review).
정상 반영된 설정(광고 꺼짐, /rental/ 색인 제외, /analysis/ 루트, sitemap)은 그대로여야 한다."""
import json
import re
from pathlib import Path

from app import rules as R
from tools import seo_pages as S

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
CFG = json.loads((DOCS / "config.json").read_text(encoding="utf-8"))
LINK = '<a href="/contact/">문의·오류 제보</a>'


def html(rel: str) -> str:
    return (DOCS / rel / "index.html").read_text(encoding="utf-8") if rel else (DOCS / "index.html").read_text(encoding="utf-8")


def text(rel: str) -> str:
    m = re.search(r"<main[^>]*>(.*?)</main>", html(rel), re.S)
    return re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", m.group(1), flags=re.S)).strip()


def test_untouched_settings():
    f = CFG["features"]
    assert f["ads"] is False and CFG.get("adsense_client") == ""
    assert f["rental_noindex_all"] is True and f["analysis_root"] is True and f["review_seo"] is True
    assert f["contact_links"] is True and f["trust_review"] is True
    sm = re.findall(r"<loc>https://cheongyakpass\.kr/([^<]*)</loc>", (DOCS / "sitemap.xml").read_text(encoding="utf-8"))
    assert "contact/" in sm and not [s for s in sm if s.startswith(("rental/", "analysis/", "notice/"))]
    assert "Disallow: /analysis/index.json" in (DOCS / "robots.txt").read_text(encoding="utf-8")
    assert 'content="noindex, follow"' in html("analysis") and 'content="noindex, follow"' in html("rental")


def test_contact_link_on_every_static_page_next_to_sources():
    pages = [p for p in DOCS.rglob("index.html") if p != DOCS / "index.html"]
    assert len(pages) > 100
    for p in pages:
        h = p.read_text(encoding="utf-8")
        assert '<a href="/about/sources/">데이터 출처</a> · ' + LINK in h, p     # 아래 신뢰 링크 줄, '데이터 출처' 바로 다음
    for rel in ("guide/deposit", "about/operator", "about/policy", "about/sources", "about", "story", "privacy", "terms", "analysis", "guide"):
        assert LINK in html(rel), rel


def test_home_has_the_link_in_static_html_and_app_footer():
    h = html("")
    pre = h[h.index("<!--seo:start-->"):h.index("<!--seo:end-->")] if "<!--seo:end-->" in h else h[h.index("<!--seo:start-->"):h.index("<!--seo:start-->") + 20000]
    assert '<a href="/about/sources/">데이터 출처</a> · ' + LINK in pre
    assert "${on('contact_links') ? ' · <a href=\"/contact/\">문의·오류 제보</a>' : ''}</nav>`;" in h      # 앱 화면 아래 안내 줄 (스위치)


def test_review_date_on_four_trust_pages_like_guides():
    line = f'<p class="muted small">최종 검토일: {S.TRUST_REVIEWED}</p>'
    assert re.fullmatch(r"2026-12-2[89]|20\d\d-\d\d-\d\d", S.TRUST_REVIEWED)
    for rel in ("about/operator", "contact", "about/sources", "story"):
        h = html(rel)
        assert h.count(line) == 1 and re.search(r"</h1>" + re.escape(line), h), rel     # 제목 바로 아래 한 번
    assert "최종 검토일" not in html("guide/deposit") and '<p class="muted small">' in html("guide/account-first-rank")   # 가이드는 '글 고친 날' 그대로
    assert S.reviewed("<h1>가</h1><p>나</p>") == f"<h1>가</h1>{line}<p>나</p>" and S.reviewed("제목 없음") == "제목 없음"


def test_sources_page_is_longer_and_matches_the_code():
    t = text("about/sources")
    assert len(re.sub(r"\s", "", t)) >= 1800
    for w in ("출처별 갱신 주기", "수집이나 읽기에 실패하면", "추정 시세를 계산하는 기준과 한계", "틀린 내용을 발견하면", "공고문 확인", "공고문 미수집", "데이터 확인 필요",
              "검증 미완료 · 확인 중", "○월 ○일 조회값", "비교할 거래가 부족해요", "확정 수익이 아니니"):
        assert w in t, w
    assert 'href="/contact/">문의·오류 제보</a>로 알려 주세요' in html("about/sources")
    # 글의 숫자는 시세 계산 코드의 값 그대로 (app/rules.py)
    for w in (f"최근 {R.MARKET_MONTHS}개월", f"±{R.AREA_BAND:g}㎡", f"준공 {R.NEW_BUILD_YEARS}년 이내", f"(±{R.AREA_BAND_WIDE:g}㎡) 매매 {R.AREA_FALLBACK_MIN}건 이상",
              f"전용 {R.LARGE_AREA:g}㎡ 이상", f"기준 시세의 {int(R.LOW_DISCOUNT * 100)}%", f"{R.COMPLEX_CAP}건을 넘으면"):
        assert w in t, w
    # 글의 시각은 예약 실행 그대로 (.github/workflows — UTC, 한국 시각은 +9시간)
    wf = lambda n: (ROOT / ".github/workflows" / n).read_text(encoding="utf-8")
    assert 'cron: "30 20 * * *"' in wf("collect.yml") and "05시 30분쯤" in t
    assert 'cron: "40 21 * * *"' in wf("lh-rental.yml") and 'cron: "50 21 * * *"' in wf("sh-rental.yml") and 'cron: "57 21 * * *"' in wf("gh-rental.yml")
    assert "LH 06:40, SH 06:50, GH 06:57" in t
    assert re.search(r'cron: "\d+ \d+ \* \* 0"', wf("law-probe.yml")) and "매주 한 번 국가법령정보센터" in t
    assert "1-13/2,23" in wf("notice-retry.yml") and "두 시간마다 다시 받아요" in t
    assert "실거래가 조회에 실패해 시세를 계산하지 못했어요" in (ROOT / "app/pipeline.py").read_text(encoding="utf-8") and "실거래가 조회에 실패해 시세를 계산하지 못했어요" in t


def test_titles_and_descriptions_stay_unique():
    seen_t, seen_d = {}, {}
    sm = re.findall(r"<loc>https://cheongyakpass\.kr/([^<]*)</loc>", (DOCS / "sitemap.xml").read_text(encoding="utf-8"))
    for s in sm:
        h = html(s.rstrip("/"))
        t = re.search(r"<title>(.*?)</title>", h, re.S).group(1)
        d = re.search(r'<meta name="description" content="([^"]*)"', h).group(1)
        c = re.search(r'<link rel="canonical" href="([^"]*)"', h).group(1)
        assert c == f"https://cheongyakpass.kr/{s}", s
        assert t not in seen_t and d not in seen_d, (s, seen_t.get(t), seen_d.get(d))
        seen_t[t], seen_d[d] = s, s
