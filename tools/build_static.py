"""검색엔진·광고 심사용 정적 페이지 만들기 (기능: static_pages)

앱은 한 페이지(docs/index.html)에서 화면을 바꾸는 구조라 검색엔진·광고 심사 크롤러가 문서 내용을 잘 못 읽는다.
그래서 문서 화면과 청약 기준 가이드를 별도 주소의 일반 HTML 페이지로 만든다.
  - /story/ /about/ /terms/ /privacy/ /updates/ : 앱 화면 그대로 (tools/snapshot_docs.cjs 가 그린 조각)
  - /guide/ /guide/income/ /guide/score/ /guide/deposit/ : 모집공고문 원문 표에서 뽑은 기준표 (공고문 대조로 앱 수치와 같음이 검증된 숫자)
  - /notice/ /notice/<공고번호>/ : 공고별 일정·분양가·물량 (tools/notice_pages.py, 기능 notice_pages)
  - docs/sitemap.xml 갱신
실행: node tools/snapshot_docs.cjs && python -m tools.build_static
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import notice_pdf
from tools.make_judge_cases import PUB, MIN, amt, score

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
SITE = "https://cheongyakpass.kr"
NOTICE = ROOT / "evidence" / "notices"
TODAY = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d")
APPLYHOME = "https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancDetail.do?houseManageNo={0}&pblancNo={0}"


def style() -> str:
    s = (DOCS / "index.html").read_text(encoding="utf-8")
    return re.search(r"<style>(.*?)</style>", s, re.S).group(1)


NAV = [("/", "공고 보기"), ("/guide/", "청약 기준 가이드"), ("/about/", "이용 안내"), ("/updates/", "업데이트 소식"), ("/privacy/", "개인정보처리방침")]


SEO_NAV = [("/", "공고 보기"), ("/notice/", "청약 공고"), ("/rental/", "임대 공고"), ("/guide/", "청약 가이드"), ("/about/", "이용 안내")]
SEO_FOOT = [("/notice/", "청약 공고 모아 보기"), ("/rental/", "임대 공고 모아 보기"), ("/guide/", "청약 가이드"), ("/about/operator/", "운영자 소개"),
            ("/about/policy/", "판정·편집 원칙"), ("/about/sources/", "데이터 출처"), ("/about/", "이용 안내"), ("/story/", "만든 이유"), ("/terms/", "이용약관"), ("/privacy/", "개인정보처리방침")]


def seo_on() -> bool:
    """기능 seo_content (2026-11-04 애드센스·애드핏 재심사): 적혀 있지 않으면 켜진 것으로 보지만, config 에 false 로 시작한다."""
    return feature("seo_content")


# ---------- 사이트 연관 채널·서비스 소개 (기능 site_identity, 2026-11-25 운영자: 네이버 검색·AI 브리핑이 공식 출처로 알아보게) ----------
# 네이버 서치어드바이저 '사이트 연관 채널' 규격: <head> 의 JSON-LD 에 사이트 주소(url)와 연관 채널 주소(sameAs)를 적는다. 값은 운영자가 정해 준 그대로.
SITE_ID = {"name": "청약패스", "url": SITE, "sameAs": ["https://blog.naver.com/cheongyakpass"],
           "description": "청약홈 모집공고마다 신청 자격(일반·특별공급), 시세 대비 마진, 계약금·중도금·잔금 필요 자금을 계산해 주는 아파트 청약 정리 서비스"}
SITE_ID_SLUGS = {"about/", "about/operator/", "about/policy/", "about/sources/", "story/", "guide/", "notice/", "rental/"}   # 메인(docs/index.html)과 주요 정적 페이지 — 공고·가이드 낱장에는 넣지 않는다


def site_jsonld() -> str:
    """Organization·WebSite JSON-LD 두 덩어리. docs/index.html <head> 에도 같은 글자가 들어 있다(tests/test_site_identity_20261125.py 가 같은지 본다)."""
    return "".join('<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@type": t, **SITE_ID}, ensure_ascii=False) + "</script>"
                   for t in ("Organization", "WebSite"))


ABOUT_INTRO = (
    '<section class="card doc" id="about-intro"><h2>청약패스 소개</h2>'
    '<p><b>청약패스(cheongyakpass.kr)</b>는 청약홈 모집공고마다 내가 신청할 수 있는지(자격 판정), 주변 시세보다 얼마나 싼지(시세 마진), '
    '당첨되면 현금이 얼마나 필요한지(필요 자금)를 계산해 보여 주는 아파트 청약 정리 서비스예요.</p>'
    '<h3>주요 기능</h3>'
    '<ol>'
    '<li><b>일반·특별공급 자격 판정</b> — 무주택 여부, 세대, 거주 지역, 청약통장, 소득·자산을 넣으면 공고마다 일반공급과 특별공급(신혼부부·생애최초·다자녀·노부모부양 등)에 신청할 수 있는지와 그 이유를 보여 줘요.</li>'
    '<li><b>주변 실거래가 대비 시세 마진·등급 비교</b> — 분양가를 국토교통부 실거래가로 계산한 주변 추정 시세와 비교해 마진과 등급을 보여 줘요. 여러 공고를 같은 기준으로 견줄 수 있어요.</li>'
    '<li><b>필요 현금 계산</b> — 계약금·중도금·잔금 일정과 대출 한도(집값 기준·소득 기준)를 따져, 당첨되면 내 돈이 얼마나 필요한지와 모자란 금액을 계산해요.</li>'
    '</ol>'
    '<h3>데이터 출처와 갱신 주기</h3>'
    '<p>공고·일정·분양가는 청약홈(한국부동산원)과 모집공고문에서, 시세는 국토교통부 실거래가에서 가져와요. 매일 새벽 새로 수집해 하루 한 번 갱신해요. '
    "판정과 금액은 공개 자료와 내가 넣은 정보로 계산한 참고용 추정이에요. 최종 확인은 모집공고문과 청약홈 '청약자격확인'으로 해 주세요. "
    '자세한 출처는 <a href="/about/sources/">데이터 출처</a>, 판정 기준은 <a href="/about/policy/">판정·편집 원칙</a>에 정리했어요.</p>'
    '<h3>자주 묻는 질문</h3>'
    '<dl class="faq">'
    '<dt>Q. 청약패스에서 청약 신청까지 할 수 있나요?</dt><dd>A. 아니요. 신청은 청약홈에서 해요. 청약패스는 신청 전에 자격·마진·필요 자금을 미리 따져 보는 서비스예요.</dd>'
    "<dt>Q. 판정 결과를 그대로 믿어도 되나요?</dt><dd>A. 참고용 추정이에요. 공고문에서 읽지 못해 추정한 값은 '추정'으로, 확인이 필요한 공고는 '데이터 확인 필요'로 표시해요. 신청 전에 모집공고문과 청약홈 '청약자격확인'으로 꼭 확인하세요.</dd>"
    '<dt>Q. 내가 넣은 소득·자산 정보는 어디에 저장되나요?</dt><dd>A. 내 기기의 브라우저에만 저장되고 서버로 보내지 않아요. 판정도 기기 안에서 계산해요.</dd>'
    '<dt>Q. 청약홈이나 LH가 운영하는 서비스인가요?</dt><dd>A. 아니요. 청약홈(한국부동산원)·LH·국토교통부와 관계없는 개인이 공개 자료로 운영해요. <a href="/about/operator/">운영자 소개</a>에서 볼 수 있어요.</dd>'
    '</dl></section>')


def about_body(frag_about: str) -> str:
    """이용 안내 본문. 기능 site_identity 가 켜져 있으면 '청약패스 소개'를 '데이터 검증 현황' 카드 바로 위에 넣는다(카드를 못 찾으면 제목 바로 아래). 꺼져 있으면 예전과 글자 하나 다르지 않다."""
    body = ("" if "<h1" in frag_about else "<h1>이용 안내</h1>") + frag_about
    if not feature("site_identity"):
        return body
    m = re.search(r'<section class="card"><div class="row"><h2>데이터 검증 현황</h2>', body)
    if m:
        return body[: m.start()] + ABOUT_INTRO + body[m.start():]
    h = re.search(r"</h1>", body)
    return body[: h.end()] + ABOUT_INTRO + body[h.end():] if h else ABOUT_INTRO + body


def page(slug: str, title: str, desc: str, body: str, head: str = "", crumbs: list | None = None) -> str:
    """head·crumbs 는 기능 seo_content 가 켜졌을 때만 쓴다 (꺼져 있으면 예전과 글자 하나 다르지 않게)."""
    if seo_on():
        return seo_page(slug, title, desc, body, head, crumbs)
    url = f"{SITE}/{slug}" if slug else SITE + "/"
    navs = [(h, t) for h, t in NAV if (h != "/guide/" or feature("guide_pages")) and (h != "/updates/" or not feature("about_menu"))]
    nav = " · ".join(f'<a href="{h}">{t}</a>' for h, t in navs)
    foot = " · ".join(f'<a href="{h}">{t}</a>' for h, t in navs + [("/story/", "만든 이유"), ("/terms/", "이용약관")])
    return f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="google-adsense-account" content="ca-pub-8680972365235939">
<meta name="google-site-verification" content="hm524U3tqr-uUo_Z_lrNUELcT50r_XoLYj-nWxrd0tc">
<meta name="naver-site-verification" content="50974e1a153093c35ecc5c65c65a9b8b920839e0">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} | 청약패스</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article"><meta property="og:site_name" content="청약패스"><meta property="og:locale" content="ko_KR">
<meta property="og:url" content="{url}"><meta property="og:title" content="{html.escape(title)} | 청약패스"><meta property="og:description" content="{html.escape(desc)}">
<meta property="og:image" content="{SITE}/og.png">
<link rel="icon" type="image/png" href="/favicon.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&display=swap">
<style>{style()}
.static-wrap{{max-width:720px;margin:0 auto;padding:16px 16px 48px}} .static-nav{{font-size:14px;margin:4px 0 14px;line-height:1.8}} .static-nav a{{white-space:nowrap}}
.static-brand{{font-size:20px;font-weight:800;text-decoration:none;color:inherit}} .gtbl{{width:100%;border-collapse:collapse;font-size:13px}} .gtbl th,.gtbl td{{padding:6px 5px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}}
.gtbl th:first-child,.gtbl td:first-child{{text-align:left}} .gwrap{{overflow-x:auto}} .static-foot{{margin-top:24px;font-size:13px;line-height:1.9;color:var(--muted)}}
</style>
</head><body>
<div class="static-wrap">
<header><a class="static-brand" href="/">청약패스</a> <span class="beta">베타</span><nav class="static-nav">{nav}</nav></header>
<div class="betabar" role="note"><b>베타 · 참고용</b><span>이 사이트의 판정과 기준표는 공개 자료로 만든 참고용이에요. 신청 전 <b>모집공고문</b>과 <b>청약홈 '청약자격확인'</b>에서 꼭 확인하세요.</span></div>
<main>
{body}
</main>
<footer class="static-foot">{foot}<br>청약패스는 청약홈(한국부동산원)·LH·국토교통부와 관계없는 개인이 운영해요. 페이지 생성 {TODAY}</footer>
</div>
</body></html>
"""


def seo_page(slug: str, title: str, desc: str, body: str, head: str = "", crumbs: list | None = None) -> str:
    """기능 seo_content 의 정적 페이지 틀: '베타' 띠를 빼고(참고용 안내는 유지) 이동 경로·신뢰 페이지 링크를 모든 페이지 아래에 둔다."""
    url = f"{SITE}/{slug}" if slug else SITE + "/"
    nav = " · ".join(f'<a href="{h}">{t}</a>' for h, t in SEO_NAV)
    links = list(SEO_FOOT)
    if feature("contact_links") and feature("trust_more"):   # /contact/ 페이지는 trust_more 가 만든다
        # 기능 contact_links (2026-12-29 운영자: /contact/ 가 sitemap 에는 있는데 다른 페이지에서 가는 링크가 없음) — 모든 정적 페이지 아래 신뢰 링크 줄에, '데이터 출처' 다음
        i = next((k for k, (h, _) in enumerate(links) if h == "/about/sources/"), len(links) - 1)
        links.insert(i + 1, ("/contact/", "문의·오류 제보"))
    foot = " · ".join(f'<a href="{h}">{t}</a>' for h, t in links)
    if slug in SITE_ID_SLUGS and feature("site_identity"):
        head += site_jsonld()
    crumb = ""
    if crumbs:
        crumb = '<nav class="crumbs small" aria-label="이동 경로">' + " › ".join(
            (f'<a href="{h}">{html.escape(t)}</a>' if h else f'<span aria-current="page">{html.escape(t)}</span>') for h, t in crumbs) + "</nav>"
        items = [{"@type": "ListItem", "position": i + 1, "name": t, **({"item": SITE + h} if h else {"item": url})} for i, (h, t) in enumerate(crumbs)]
        head += '<script type="application/ld+json">' + json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}, ensure_ascii=False) + "</script>"
    return f"""<!doctype html>
<html lang="ko"><head>
<meta charset="utf-8">
<meta name="google-adsense-account" content="ca-pub-8680972365235939">
<meta name="google-site-verification" content="hm524U3tqr-uUo_Z_lrNUELcT50r_XoLYj-nWxrd0tc">
<meta name="naver-site-verification" content="50974e1a153093c35ecc5c65c65a9b8b920839e0">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} | 청약패스</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article"><meta property="og:site_name" content="청약패스"><meta property="og:locale" content="ko_KR">
<meta property="og:url" content="{url}"><meta property="og:title" content="{html.escape(title)} | 청약패스"><meta property="og:description" content="{html.escape(desc)}">
<meta property="og:image" content="{SITE}/og.png">
<link rel="icon" type="image/png" href="/favicon.png">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&display=swap">
<style>{style()}
.static-wrap{{max-width:720px;margin:0 auto;padding:16px 16px 48px}} .static-nav{{font-size:14px;margin:4px 0 14px;line-height:1.8}} .static-nav a{{white-space:nowrap}}
.static-brand{{font-size:20px;font-weight:800;text-decoration:none;color:inherit}} .gtbl{{width:100%;border-collapse:collapse;font-size:13px}} .gtbl th,.gtbl td{{padding:6px 5px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}}
.gtbl th:first-child,.gtbl td:first-child{{text-align:left}} .gwrap{{overflow-x:auto}} .static-foot{{margin-top:24px;font-size:13px;line-height:1.9;color:var(--muted)}}
.crumbs{{margin:0 0 10px;color:var(--muted);line-height:1.7}} .crumbs a{{color:inherit}} .doc p{{line-height:1.75}} .doc h2 .secno{{color:var(--muted);font-weight:600;margin-right:6px}}
.quote{{margin:6px 0 10px;padding:8px 10px;border-left:3px solid var(--line);color:var(--muted);font-size:13px;line-height:1.6}} .faq dt{{font-weight:700;margin-top:12px}} .faq dd{{margin:4px 0 0;line-height:1.7}}
.linklist li{{margin:4px 0}}
</style>
{head}
</head><body>
<div class="static-wrap">
<header><a class="static-brand" href="/">청약패스</a><nav class="static-nav">{nav}</nav></header>
{crumb}
<div class="betabar" role="note"><b>참고용</b><span>이 사이트의 판정과 기준표는 공개 자료로 만든 참고용이에요. 신청 전 <b>모집공고문</b>과 <b>청약홈 '청약자격확인'</b>에서 꼭 확인하세요.</span></div>
<main>
{body}
</main>
<footer class="static-foot">{foot}<br>청약패스는 청약홈(한국부동산원)·LH·국토교통부와 관계없는 개인이 운영해요. 페이지 생성 {TODAY}</footer>
</div>
</body></html>
"""


def won(v: int) -> str:
    return f"{v:,}"


def notice_link(no: str, name: str) -> str:
    return f'<a href="{APPLYHOME.format(no)}" target="_blank" rel="noopener">{html.escape(name)} 모집공고 ({no})</a>'


def guide_income() -> str:
    pub = notice_pdf.notice_facts((NOTICE / "2026000414.txt").read_text(encoding="utf-8"))["income_rows"]
    town = notice_pdf.notice_facts((NOTICE / "2026820010.txt").read_text(encoding="utf-8"))["income_rows"]
    rows = {**town, **pub}
    tr = "".join(f"<tr><td>{p}%</td>{''.join(f'<td>{won(v)}</td>' for v in rows[p])}</tr>" for p in sorted(rows, key=int))
    stages = lambda d, dual=True: "".join(
        f"<tr><td>{n}</td><td>{a}%</td><td>{b if b else '-'}{'%' if b else ''}</td></tr>" for n, a, b in d)
    return f"""<h1>2026년 청약 소득 기준표</h1>
<p class="muted small">2025년도 도시근로자 가구원수별 가구당 월평균소득 기준 · 2026년 모집공고문 원문 표 · 마지막 대조 {TODAY}</p>
<section class="card doc"><h2>월평균소득 금액표 (원)</h2>
<p>특별공급(신생아·신혼부부·생애최초·다자녀·노부모부양), 공공분양 일반공급(전용 60㎡ 이하), 신혼희망타운은 세대의 <b>월평균소득</b>이 아래 금액 이하여야 해요.
가구원수는 무주택세대구성원 전원(태아 포함)이고, 9인 이상은 8인 금액에 1인당 579,278원(100% 기준)을 더해요.</p>
<div class="gwrap"><table class="gtbl"><thead><tr><th>기준</th><th>3인 이하</th><th>4인</th><th>5인</th><th>6인</th><th>7인</th><th>8인</th></tr></thead><tbody>{tr}</tbody></table></div>
<p class="small muted">출처: {notice_link('2026000414', '인천계양지구 A6블록 공공분양')}, {notice_link('2026820010', '인천계양 A17블록 신혼희망타운')} 소득 기준 표. 청약패스는 매일 수집한 모든 모집공고문의 이 표를 앱 계산값과 자동 대조해요.</p></section>
<section class="card doc"><h2>공공분양 특별공급 단계별 기준 (LH 공고문 기준)</h2>
<p>소득에 맞는 첫 단계부터 경쟁하고, 떨어지면 다음 단계로 자동으로 넘어가요. 맞벌이는 본인과 배우자 모두 근로·사업소득이 있는 경우예요.</p>
<div class="gwrap"><table class="gtbl"><thead><tr><th>신생아 특별공급</th><th>외벌이</th><th>맞벌이</th></tr></thead><tbody>{stages(PUB['newborn'])}</tbody></table></div>
<div class="gwrap"><table class="gtbl"><thead><tr><th>신혼부부·생애최초</th><th>외벌이</th><th>맞벌이</th></tr></thead><tbody>{stages(PUB['newlywed'])}</tbody></table></div>
<div class="gwrap"><table class="gtbl"><thead><tr><th>다자녀가구</th><th>외벌이</th><th>맞벌이</th></tr></thead><tbody>{stages(PUB['multichild'])}</tbody></table></div>
<div class="gwrap"><table class="gtbl"><thead><tr><th>노부모부양</th><th>외벌이</th><th>맞벌이</th></tr></thead><tbody>{stages(PUB['elder'])}</tbody></table></div>
<p><b>출산가구 완화:</b> 2023.3.28 이후 태어난 자녀(태아 포함)가 1명이면 소득 기준이 10%p, 2명 이상(그 뒤 출생 1명 + 그 전 출생 자녀 포함)이면 20%p 올라가요.
자산 기준도 부동산 2억 1,550만원 → 2억 3,705만원·2억 5,860만원, 자동차 4,542만원 → 4,996만원·5,451만원으로 완화돼요.</p>
<p class="small muted">출처: {notice_link('2026000414', '인천계양지구 A6블록 공공분양')} 신청자격·당첨자 선정방법, (출산가구 소득기준 완화) 문단과 &lt;표3&gt;.</p></section>
<section class="card doc"><h2>민영주택 특별공급 기준 (2026.6.15 시행 규칙 공고)</h2>
<div class="gwrap"><table class="gtbl"><thead><tr><th>신혼부부</th><th>외벌이</th><th>맞벌이</th></tr></thead><tbody>{stages(MIN['newlywed'])}<tr><td>추첨</td><td colspan="2">소득 초과해도 부동산 3억 3,100만원 이하</td></tr></tbody></table></div>
<p>맞벌이는 부부 중 1명의 소득이 외벌이 기준(우선공급 100%, 일반공급 140%) 이하여야 해요. 생애최초·신생아는 우선공급 130%, 일반공급 160%, 그 위는 부동산 3억 3,100만원 이하면 추첨이에요.</p>
<p class="small muted">출처: {notice_link('2026000453', '광명 시티프라디움 에듀하임')} 신혼부부 특별공급 소득구분 표.</p></section>
<p class="small muted">공고마다 기준이 다를 수 있어요. 신청 전에 해당 모집공고문의 소득 기준 표를 꼭 확인하세요.</p>"""


LAW_XML = ROOT / "evidence" / "law" / "rule.xml"
LAW_PAGE = "https://www.law.go.kr/법령/주택공급에관한규칙"
LAW_TABLES = "https://www.law.go.kr/법령별표서식/(주택공급에관한규칙,1)"


def law_tables() -> dict | None:
    """법제처 OPEN API 로 받은 '주택공급에 관한 규칙' 원문(tools/law_probe.py → evidence/law/)에서 별표 1·2 와 시행일을 읽는다.
    가이드의 가점표·예치금은 이 법령 원문 기준이다 (2026-10-01 사용자 지적: 특정 공고문을 기준으로 삼지 말 것)."""
    import xml.etree.ElementTree as ET
    if not LAW_XML.exists():
        return None
    root = ET.parse(LAW_XML).getroot()
    out: dict = {"effective": (root.findtext(".//시행일자") or "").strip(), "promulgated": (root.findtext(".//공포일자") or "").strip(), "tables": {}}
    for b in root.iter("별표단위"):
        if (b.findtext("별표구분") or "").strip() != "별표":
            continue
        no = (b.findtext("별표번호") or "").strip().lstrip("0")
        body = b.findtext("별표내용") or ""
        rev = re.search(r"<개정\s*([0-9]{4})\.\s*([0-9]+)\.\s*([0-9]+)\.", body)
        out["tables"][no] = {"title": (b.findtext("별표제목") or "").strip(), "body": body,
                             "revised": f"{rev.group(1)}.{int(rev.group(2))}.{int(rev.group(3))}." if rev else ""}
    dep = {}
    t2 = out["tables"].get("2", {}).get("body", "")
    for key, label in (("85", "85제곱미터 이하"), ("102", "102제곱미터 이하"), ("135", "135제곱미터 이하"), ("all", "모든 면적")):
        m = re.search(re.escape(label) + r"\s*│\s*([\d,]+)\s*│\s*([\d,]+)\s*│\s*([\d,]+)", t2)
        if m:
            dep[key] = {"seoul_busan": int(m.group(1).replace(",", "")), "metro": int(m.group(2).replace(",", "")), "other": int(m.group(3).replace(",", ""))}
    out["deposit"] = dep
    t1 = out["tables"].get("1", {}).get("body", "")
    # 별표1 2 나목 표: '구간 │점수' 쌍을 모두 읽는다 (무주택기간·부양가족·통장 가입기간 순서로 나온다)
    pairs = re.findall(r"(\d+년 미만|\d+년 이상～\d+년 미만|\d+년 이상|6개월 미만|6개월 이상～1년 미만|\d+명이상|\d+명)\s*│\s*(\d+)", t1)
    out["score_pairs"] = pairs
    return out


def fmt_ymd(d: str) -> str:
    return f"{d[:4]}.{int(d[4:6])}.{int(d[6:8])}." if len(d) == 8 else d


def law_note(no: str) -> str:
    lt = law_tables()
    if not lt:
        return ""
    rev = lt["tables"].get(no, {}).get("revised")
    return f" · 별표 개정 {rev}" * bool(rev) + f" · 법령 시행 {fmt_ymd(lt['effective'])}" * bool(lt.get("effective"))


def guide_score() -> str:
    ex = [("만 36세 미혼 무주택, 부양가족 0명, 통장 6년", dict(birth="1990-01-01", married=False, dependents=0, acctSince="2020-09-01")),
          ("만 38세 기혼(만 30세 전 혼인), 자녀 2명, 통장 12년", dict(birth="1988-05-01", married=True, marriedOn="2016-05-01", dependents=3, acctSince="2014-09-01")),
          ("만 42세 기혼, 부모님 부양 포함 4명, 통장 15년 이상 + 배우자 통장 4년", dict(birth="1984-01-01", married=True, marriedOn="2012-01-01", dependents=4, acctSince="2008-01-01", spouseAcctSince="2022-01-01"))]
    rows = "".join(f"<tr><td>{html.escape(t)}</td>{''.join(f'<td>{v}</td>' for v in score(p, '2026-09-18'))}<td><b>{sum(score(p, '2026-09-18'))}</b></td></tr>" for t, p in ex)
    nohome = "".join(f"<tr><td>{'1년 미만' if y == 0 else f'{y}년 이상'}</td><td>{2 if y == 0 else min(32, 2 + 2 * y)}</td></tr>" for y in range(0, 16))
    acct = "<tr><td>6개월 미만</td><td>1</td></tr><tr><td>6개월~1년</td><td>2</td></tr>" + "".join(f"<tr><td>{y}년 이상</td><td>{min(17, y + 2)}</td></tr>" for y in range(1, 16))
    return f"""<h1>청약 가점 계산표 (84점 만점)</h1>
<p class="muted small">「주택공급에 관한 규칙」 [별표 1] 가점제 적용기준 2 나목{law_note('1')}</p>
<section class="card doc"><h2>세 항목의 합이 내 가점이에요</h2>
<ul class="doclist"><li><b>무주택기간 (최대 32점)</b>: 만 30세가 된 날(그 전에 혼인했으면 혼인신고일)부터 계산하고, 집을 판 적이 있으면 판 날부터 다시 계산해요. 만 30세 미만 미혼이면 무주택기간이 아직 시작되지 않아 0점.</li>
<li><b>부양가족 (최대 35점)</b>: 본인 제외, 공고일 현재 나 또는 배우자와 같은 등본에 있는 세대원. 0명 5점, 1명마다 5점, 6명 이상 35점.
<br><span class="small">배우자는 등본이 달라도 포함 · 직계존속(부모님 등)은 내가 세대주이고 공고일 기준 최근 3년 이상 계속 같은 등본에 있어야 하며, 직계존속과 그 배우자 중 한 명이라도 집이 있으면 둘 다 빼요 · 자녀는 미혼만(같은 등본의 손자녀는 그 부모가 모두 사망한 경우 포함), 만 30세 이상 자녀는 최근 1년 이상 계속 같은 등본. 그 밖의 세부 인정 기준은 모집공고문을 확인하세요.</span></li>
<li><b>청약통장 가입기간 (최대 17점)</b>: 본인 가입기간 점수 + 배우자 통장 가입기간 50%에 해당하는 점수(최대 3점). 합계 17점까지.</li></ul></section>
<section class="card doc"><h2>무주택기간</h2><div class="gwrap"><table class="gtbl"><thead><tr><th>기간</th><th>점수</th></tr></thead><tbody><tr><td>만 30세 미만 미혼</td><td>0</td></tr>{nohome}</tbody></table></div></section>
<section class="card doc"><h2>청약통장 가입기간 (본인)</h2><div class="gwrap"><table class="gtbl"><thead><tr><th>기간</th><th>점수</th></tr></thead><tbody>{acct}</tbody></table></div>
<p>배우자 통장: 배우자 가입기간의 50%에 해당하는 기간을 위 표로 계산하되 최대 3점 (6개월 미만 1점, 6개월~1년 2점, 1년 이상 3점), 본인 점수와 합쳐 17점까지 (별표 1 비고 2).</p></section>
<section class="card doc"><h2>계산 예시 (공고일 2026.9.18 기준)</h2>
<div class="gwrap"><table class="gtbl"><thead><tr><th>예시</th><th>무주택</th><th>부양가족</th><th>통장</th><th>합계</th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="small muted">예시 점수는 청약패스 판정 검증 사례와 같은 계산으로 만들었어요. 내 점수는 <a href="/">청약패스</a>에서 내 조건을 넣으면 공고마다 계산돼요.</p></section>
<section class="card doc"><h2>가점제에서 빠지는 경우</h2><p>공고일 현재 세대에 주택이 있거나, 세대에 과거 2년 안에 가점제로 당첨된 사람이 있으면 1순위 가점제 대상에서 빠지고 추첨제 대상에 들어가요 (별표 1 비고 1, 제28조제6항이 적용되는 공고). 적용 여부는 공고문에서 확인하세요.</p></section>
<p class="small muted">출처: 「주택공급에 관한 규칙」 <a href="{LAW_TABLES}" target="_blank" rel="noopener">[별표 1] 가점제 적용기준</a> (가점 산정기준 표·비고, 부양가족의 인정 적용기준){law_note('1')} 배우자 통장 점수는 특별공급(제46조)에는 더하지 않아요. 법령 원문은 매주 법제처에서 다시 받아 이 표와 대조해요.</p>"""


def guide_deposit() -> str:
    dep = (law_tables() or {}).get("deposit") or {}
    lab = {"85": "전용 85㎡ 이하", "102": "전용 102㎡ 이하", "135": "전용 135㎡ 이하", "all": "모든 면적"}
    tr = "".join(f"<tr><td>{lab[k]}</td><td>{won(dep[k]['seoul_busan'])}</td><td>{won(dep[k]['metro'])}</td><td>{won(dep[k]['other'])}</td></tr>" for k in ("85", "102", "135", "all") if k in dep)
    return f"""<h1>청약통장 1순위 조건과 예치금 기준표</h1>
<p class="muted small">민영주택 1순위 · 「주택공급에 관한 규칙」 [별표 2]·제27조·제28조{law_note('2')}</p>
<section class="card doc"><h2>민영주택 예치금 (만원)</h2>
<p>공고일 현재 주민등록상 사는 지역 기준이에요. 주택청약종합저축은 공고일까지 예치금을 채우면 돼요.</p>
<div class="gwrap"><table class="gtbl"><thead><tr><th>면적</th><th>서울·부산</th><th>그 밖의 광역시</th><th>그 밖의 지역</th></tr></thead><tbody>{tr}</tbody></table></div>
<p class="small muted">출처: 「주택공급에 관한 규칙」 <a href="{LAW_TABLES}" target="_blank" rel="noopener">[별표 2] 민영주택 청약 예치기준금액</a>{law_note('2')} 청약패스는 매일 모든 민영 공고문의 예치금 표도 이 기준과 대조해요.</p></section>
<section class="card doc"><h2>1순위 가입기간</h2>
<ul class="doclist"><li><b>투기과열지구·청약과열지역</b>: 가입 2년 경과 + 예치금, 세대주, 과거 5년 안에 당첨된 세대가 아닐 것, 2주택 이상 세대가 아닐 것 (제28조제1항제1호다목)</li>
<li><b>그 밖의 수도권</b>: 1년 · <b>수도권 밖</b>: 6개월. 청약과열이 우려되면 시·도지사가 이 기간을 수도권은 24개월, 수도권 밖은 12개월까지 늘려 공고할 수 있어요. 공고문에 적힌 기간을 따르세요 (제28조제1항제1호가·나목)</li>
<li><b>공공분양(국민주택)</b>은 예치금 대신 가입기간과 납입 횟수로 봐요: 수도권 1년·12회, 수도권 밖 6개월·6회, 투기과열지구·청약과열지역 2년·24회 (제27조제1항). 납입 인정 금액은 매달 최대 25만원까지예요.</li>
<li>규제지역 1순위는 세대주여야 하고, 2주택 이상 세대나 5년 안에 당첨된 세대는 1순위가 안 돼요.</li></ul></section>
<p class="small muted">공고마다 조건이 다를 수 있어요. 신청 전에 모집공고문의 '신청자격' 부분을 꼭 확인하세요.</p>"""


def feature(name: str) -> bool:
    try:
        return bool(json.loads((DOCS / "config.json").read_text(encoding="utf-8")).get("features", {}).get(name, True))
    except Exception:
        return True


def main() -> None:
    frag = json.loads((ROOT / "tools" / "static_fragments.json").read_text(encoding="utf-8"))
    pages = {
        "story/": ("만든 이유와 데이터", "청약패스가 답하려는 질문과 쓰는 데이터(청약홈, 모집공고문, 국토부 실거래가)", frag["story"]),
        "about/": ("이용 안내", "청약패스 판정의 범위, 데이터와 검증 방식, 개인정보 안내", about_body(frag["about"])),
        "terms/": ("이용약관", "청약패스 이용약관", frag["terms"]),
        "privacy/": ("개인정보처리방침", "청약패스 개인정보처리방침", frag["privacy"]),
        "updates/": ("업데이트 소식", "청약패스 업데이트 소식 — 새로 생기고 바뀐 것", frag["updates"]),
        "guide/score/": ("청약 가점 계산표", "무주택기간·부양가족·청약통장 가입기간 가점표(84점)와 계산 예시 — 주택공급에 관한 규칙 별표 1 법령 원문", guide_score()),
        "guide/deposit/": ("청약통장 1순위 조건과 예치금", "민영주택 지역·면적별 예치금 표와 1순위 가입기간 조건 — 주택공급에 관한 규칙 별표 2·제27조·제28조 법령 원문", guide_deposit()),
    }
    if feature("trust_review"):   # 기능 trust_review (2026-12-29 운영자): 신뢰 페이지에 최종 검토일 — 가이드의 '글 고친 날'과 같은 자리(제목 바로 아래)·같은 모양
        t_, d_, b_ = pages["story/"]
        from tools.seo_pages import reviewed as _reviewed
        pages["story/"] = (t_, d_, _reviewed(b_))
    # 업데이트 소식은 이용 안내 메뉴(기능: about_menu)를 켜면 공개하지 않는다 — 기록(docs/changelog.json·VERSIONS.md·WORK.md)은 내부에서 관리 (2026-10-01 사용자 요청)
    if feature("about_menu"):
        del pages["updates/"]
        if (DOCS / "updates").exists():
            import shutil
            shutil.rmtree(DOCS / "updates")
    # 청약 기준 가이드 (기능: guide_pages). 2026-10-01 사용자 지적으로 꺼 둠: 기준표 출처가 특정 공고문이고, 소득 기준·비율은 공고마다 달라
    # 하나의 고정 표로 안내하기 어렵다. 꺼져 있으면 /guide/ 를 만들지 않고 지운다 (가점표·예치금은 법령 출처로 다시 만들 수 있음)
    if (not feature("guide_pages") and not seo_on()) or not law_tables():   # 법령 원문(evidence/law/rule.xml)이 없으면 가이드를 만들지 않는다 (seo_content 가 켜지면 가이드를 되살린다)
        for k in [k for k in pages if k.startswith("guide/")]:
            del pages[k]
        if (DOCS / "guide").exists():
            import shutil
            shutil.rmtree(DOCS / "guide")
    if seo_on():   # 기능 seo_content: 공고·임대·가이드·신뢰 페이지와 첫 화면 블록 (tools/seo_pages.py)
        return seo_main(pages)
    from tools import seo_pages
    seo_pages.clean()
    idx = "".join(f'<li><a href="/{slug}"><b>{html.escape(t)}</b></a><br><span class="small muted">{html.escape(d)}</span></li>' for slug, (t, d, _) in pages.items() if slug.startswith("guide/"))
    if idx:
            pages["guide/"] = ("청약 기준 가이드", "청약 가점 계산표와 청약통장 예치금 기준 — 주택공급에 관한 규칙 법령 원문",
                         f"<h1>청약 기준 가이드</h1><p>모든 공고에 똑같이 적용되는 기준만 「주택공급에 관한 규칙」 법령 원문에서 그대로 옮겼어요. 소득·자산·거주 요건처럼 공고마다 다른 기준은 <a href=\"/\">청약패스</a>의 공고 화면과 <a href=\"/notice/\">공고별 페이지</a>에서 그 공고문 기준으로 보여드려요.</p><section class=\"card doc\"><ul class=\"doclist\">{idx}</ul></section>")
    for slug, (t, d, body) in pages.items():
        out = DOCS / slug / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(page(slug, t, d, body), encoding="utf-8")
    urls = [("", "daily", "1.0")] + [(s, "weekly" if s.startswith("guide") else "monthly", "0.7" if s.startswith("guide") else "0.5") for s in pages]
    from tools import notice_pages   # 공고별 검색 유입 페이지 (기능: notice_pages) — 꺼져 있으면 빈 목록
    urls += [(s, "daily", "0.8") for s in notice_pages.build()]
    sm = "".join(f"  <url><loc>{SITE}/{s}</loc><lastmod>{TODAY}</lastmod><changefreq>{c}</changefreq><priority>{p}</priority></url>\n" for s, c, p in urls)
    (DOCS / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm}</urlset>\n', encoding="utf-8")
    print(f"[정적 문서] {len(pages)}쪽 · sitemap {len(urls)}개 주소")


def seo_main(pages: dict) -> None:
    """기능 seo_content 가 켜졌을 때의 전체 만들기: 기존 문서 페이지 + 법령 가이드 2쪽 + tools/seo_pages 의 새 페이지, sitemap 은 페이지마다 lastmod."""
    from tools import seo_pages
    out, guides = seo_pages.build_all()
    # 관련 가이드 링크는 두 편씩 (2026-12-13: 이 두 글만 관련 글 링크가 한 편이었음)
    for k, extra, more in (("guide/score/", seo_pages.SCORE_EXTRA, ("score-calc", "score-vs-lottery")), ("guide/deposit/", seo_pages.DEPOSIT_EXTRA, ("account-first-rank", "account-payment"))):
        if k in pages:
            t, d, b = pages[k]
            ls = [seo_pages.glink(x) for x in more if seo_pages.glink(x)]
            if k == "guide/deposit/" and feature("deposit_more"):
                extra = seo_pages.DEPOSIT_MORE + extra
            pages[k] = (t, d, b + extra + (f'<p class="small">더 자세한 설명: {" · ".join(ls)}</p>' if ls else ""))
    gidx = [(f"guide/{g['slug']}/", g["title"], g["desc"]) for g in guides] + [(k, t, d) for k, (t, d, _) in pages.items() if k.startswith("guide/")]
    if gidx:
        body = ("<h1>청약 가이드</h1>"
                "<p>청약 제도를 처음 준비하는 분을 위해 「주택공급에 관한 규칙」 등 법령 원문을 기준으로 정리한 해설이에요. 무순위·특별공급·가점·청약통장·자금 준비·임대주택까지 주제별로 나눴고, 글마다 관련 공고를 함께 걸어 두었어요.</p>"
                "<p>소득·자산 금액이나 거주기간처럼 공고마다 다른 기준은 글에 고정 숫자로 적지 않고, 공고별 페이지에서 그 공고문 기준으로 보여 드려요. 글은 이해를 돕는 해설이고, 신청 자격의 최종 기준은 모집공고문이에요.</p>"
                '<section class="card doc"><ul class="doclist linklist">' + "".join(f'<li><a href="/{s}"><b>{html.escape(t)}</b></a><br><span class="small muted">{html.escape(d)}</span></li>' for s, t, d in gidx) + "</ul></section>")
        pages["guide/"] = ("청약 가이드 — 무순위·특별공급·가점·청약통장·자금", f"청약 제도 해설 {len(gidx)}편 — 법령 원문 기준, 관련 공고 링크", body)
    lm = {}
    for slug, (t, d, body) in pages.items():
        out_p = DOCS / slug / "index.html"
        out_p.parent.mkdir(parents=True, exist_ok=True)
        crumbs = [("/", "홈"), ("/guide/", "청약 가이드"), (None, t)] if slug.startswith("guide/") and slug != "guide/" else [("/", "홈"), (None, t)]
        out_p.write_text(page(slug, t, d, body, "", crumbs), encoding="utf-8")
        lm[slug] = seo_pages.CONTENT_DATES.get(slug, seo_pages.CONTENT_DATE) if slug.startswith("guide") else TODAY
    urls = [("", TODAY, "daily", "1.0")] + [(s, lm[s], "weekly" if s.startswith("guide") else "monthly", "0.7" if s.startswith("guide") else "0.5") for s in pages]
    review = seo_pages.feature("review_seo")   # 기능 review_seo: 자동 생성 공고·분석 페이지(/notice/*, /analysis/*)는 sitemap 에 싣지 않는다 (페이지·링크는 그대로)
    for s, m in out:
        if s in seo_pages.SITEMAP_SKIP or (review and s.startswith(("notice/", "analysis/"))):
            continue
        pr = "0.8" if s.startswith("notice/") and s.count("/") == 2 else "0.6"
        urls.append((s, m, "daily" if s.startswith(("notice/", "rental/")) else "monthly", pr))
    seen, uniq = set(), []
    for u in urls:
        if u[0] not in seen:
            seen.add(u[0]); uniq.append(u)
    from urllib.parse import quote
    sm = "".join(f"  <url><loc>{SITE}/{quote(s)}</loc><lastmod>{m}</lastmod><changefreq>{c}</changefreq><priority>{p}</priority></url>\n" for s, m, c, p in uniq)
    (DOCS / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{sm}</urlset>\n', encoding="utf-8")
    print(f"[정적 문서·seo_content] {len(pages)}쪽 + 새 페이지 {len(out)}쪽 · sitemap {len(uniq)}개 주소" + (f" (오래된 마감 공고·색인 제외 임대 공고 {len(seo_pages.SITEMAP_SKIP)}쪽은 sitemap 에서 뺌)" if seo_pages.SITEMAP_SKIP else ""))


if __name__ == "__main__":
    main()
