"""GH주택청약센터(apply.gh.or.kr) 구조 확인 (2026-12-23 운영자 '1234전부진행' ① — 안양냉천 경기행복주택(GH-65394)처럼 공고문이 여기에만 있는 공고).
수집 코드를 만들기 전에: ① robots.txt 가 자동 수집을 허용하는지 ② 첫 화면·공고 목록 화면이 어떤 주소·형식인지 ③ 공고문 파일 주소 꼴을 본다.
요청은 몇 번만(최대 12번, 사이 1초) 보내고 받은 것을 evidence/qa/gh-apply/ 에 그대로 남긴다. 여기서 숫자를 읽어 화면에 싣지 않는다.
사용: python -m tools.gh_apply_probe"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

BASE = "https://apply.gh.or.kr"
OUT = Path(__file__).resolve().parents[1] / "evidence" / "qa" / "gh-apply"
UA = "Mozilla/5.0 (compatible; cheongyakpass-probe; +https://cheongyakpass.kr)"
MAX_REQ = 12


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    rep: dict = {"at": time.strftime("%Y-%m-%d %H:%M"), "base": BASE, "requests": []}
    seen: set[str] = set()

    def get(c: httpx.Client, url: str, name: str):
        if len(rep["requests"]) >= MAX_REQ or url in seen:
            return None
        seen.add(url)
        time.sleep(1)
        try:
            r = c.get(url)
        except Exception as e:
            rep["requests"].append({"url": url, "error": e.__class__.__name__})
            return None
        ct = r.headers.get("content-type", "")
        rep["requests"].append({"url": url, "final": str(r.url), "status": r.status_code, "type": ct, "bytes": len(r.content), "saved": name})
        (OUT / name).write_bytes(r.content[:600_000])
        return r

    with httpx.Client(headers={"User-Agent": UA}, timeout=httpx.Timeout(25, connect=10), follow_redirects=True) as c:
        rb = get(c, BASE + "/robots.txt", "robots.txt")
        rules = rb.text if rb is not None and rb.status_code == 200 else ""
        rep["robots"] = rules[:2000]
        # 모든 로봇에 전체 금지('Disallow: /')면 더 보지 않는다
        star = re.search(r"User-agent:\s*\*\s*(.*?)(?=User-agent:|\Z)", rules, re.S | re.I)
        if star and re.search(r"^\s*Disallow:\s*/\s*$", star.group(1), re.M | re.I):
            rep["stop"] = "robots.txt 가 전체 금지 — 수집하지 않음"
        else:
            get(c, BASE + "/", "home.html")          # 첫 화면은 스크립트로 /co/coa/selectMainView.do 로 넘긴다 (2026-12-23 첫 확인)
            home = get(c, BASE + "/co/coa/selectMainView.do", "main.html")
            links: dict[str, str] = {}
            scripts: list[str] = []
            if home is not None and home.status_code == 200:
                h = home.text
                for m in re.finditer(r"<a\b[^>]*href=[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", h, re.S | re.I):
                    u = urljoin(str(home.url), m.group(1))
                    if urlparse(u).netloc == urlparse(BASE).netloc:
                        links.setdefault(u, re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2))).strip()[:60])
                scripts = [urljoin(str(home.url), s) for s in re.findall(r"<script\b[^>]*src=[\"']([^\"']+)[\"']", h, re.I)]
                rep["home_title"] = (re.search(r"<title>(.*?)</title>", h, re.S | re.I) or [None, ""])[1].strip()[:120]
                rep["home_text"] = re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", h, flags=re.S))[:1500]
                # 메뉴가 onclick·스크립트로 움직이는 화면: 글 안의 .do 주소를 모두 모은다
                rep["do_urls"] = sorted(set(re.findall(r"[\"'(]((?:/[A-Za-z0-9_\-]+)+\.do(?:\?[^\"')\s]*)?)", h)))[:120]
                rep["onclick"] = sorted(set(x[:160] for x in re.findall(r"onclick=\"([^\"]{5,200})\"", h)))[:80]
                for u in rep["do_urls"]:
                    links.setdefault(urljoin(BASE, u), "(.do)")
            rep["links"] = links
            rep["scripts"] = scripts[:40]
            # 공고·모집·임대 낱말이 있는 안쪽 화면 몇 개만 더
            pick = [u for u, t in links.items() if re.search(r"공고|모집", t) or re.search(r"notice|gonggo|pblanc|pbanc|rcrit|sply.*list|list", u, re.I)]
            for i, u in enumerate(pick[:5]):
                r = get(c, u, f"page{i + 1}.html")
                if r is not None and r.status_code == 200:
                    t = r.text
                    rep.setdefault("pages", []).append({
                        "url": u, "label": links[u],
                        "has_anyang": "안양냉천" in t, "rows": len(re.findall(r"<tr\b", t, re.I)),
                        "files": sorted(set(re.findall(r"[\"']([^\"']*(?:download|fileDown|atchFile|\.pdf|\.hwp)[^\"']*)[\"']", t, re.I)))[:15],
                        "ajax": sorted(set(re.findall(r"[\"'](/[A-Za-z0-9_/\-.]+\.(?:do|json|ajax)[^\"']*)[\"']", t)))[:25],
                        "text": re.sub(r"\s+", " ", re.sub(r"<script.*?</script>|<style.*?</style>|<[^>]+>", " ", t, flags=re.S))[:1200]})
            # 첫 화면이 스크립트로 그려지면(SPA) 스크립트 안의 주소 꼴을 본다 — 앞 2개만
            for i, u in enumerate([s for s in scripts if urlparse(s).netloc == urlparse(BASE).netloc][:2]):
                r = get(c, u, f"script{i + 1}.js")
                if r is not None and r.status_code == 200:
                    rep.setdefault("script_paths", []).extend(sorted(set(re.findall(r"[\"'](/(?:api|[a-z]+)/[A-Za-z0-9_/\-.]{3,60})[\"']", r.text)))[:60])
    (OUT / "report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[GH주택청약센터 확인] 요청 {len(rep['requests'])}번 · 첫 화면 '{rep.get('home_title', '')}' · 안쪽 링크 {len(rep.get('links', {}))}개 · 본 화면 {len(rep.get('pages', []))}개 · {rep.get('stop', '')}")
    for q in rep["requests"]:
        print("  ", q.get("status", q.get("error")), q.get("bytes", ""), q["url"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
