"""지방 공사 임대 공고문 찾기 점검 — 조사 단계 (2026-12-02 운영자 '안양시 청년 행복주택 예비입주자(삼신6차·비산초교, 안양도시공사) 왜 PDF 못 읽어?' → '진행해').

지방 공사 공고(docs/local-rental.json, app/local_rental.py)는 마이홈포털 목록 API 로만 모아 공고문 파일 주소가 없다.
공고문을 어디서 받을 수 있는지 보려고, 공고마다 ① 마이홈포털 상세 화면(myhome_url) ② 공급기관 공고 글(url)을 받아
첨부파일처럼 보이는 링크(pdf·hwp·hwpx·내려받기)와 공고·모집 글 링크를 evidence/qa/local-probe.json 에, 받은 화면은 evidence/qa/local-probe/ 에 남긴다.
이 작업 환경(클라우드 세션)에서는 두 사이트에 들어갈 수 없어 Actions 에서 돈다(local-probe.yml). 수집·화면과 따로 — 결과를 보고 기관별 읽기를 만든다.
실행: python -m tools.qa.local_notice_probe
"""
from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin

import httpx

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "local-rental.json"
OUT = ROOT / "evidence" / "qa" / "local-probe.json"
PAGES = ROOT / "evidence" / "qa" / "local-probe"
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
MAX_SAVE = 400_000
FILE_HINT = re.compile(r"\.(pdf|hwpx?|zip)\b|down|atch|file|첨부", re.I)
NOTICE_HINT = re.compile(r"공고|모집|청년|행복주택|임대")
# 공고 화면만으로 공고문 위치를 모를 때 더 받아 볼 주소 (조사가 끝나면 지움)
EXTRA = []
# 찾은 공고문을 내려받아 글로 (evidence/local/<id>.txt) — 안양 notice_view.jsp 의 file_download('209','466') = POST ../jsp/admin/fileDownload.jsp
PDFS = [
    ("LOC-21629", "https://auchome.auc.or.kr/jsp/admin/fileDownload.jsp", {"file_id": "209", "detail_file_id": "466"}),
    ("LOC-21615", "https://www.gdco.co.kr/lib/fileDown3.php?filename=/file_upload/NOTI/1794273934_0.pdf&orgfilename=%EC%86%8D%EC%B4%88%EA%B5%AD%EB%AF%BC%EC%9E%84%EB%8C%80%20%EC%98%88%EB%B9%84%EC%9E%85%EC%A3%BC%EC%9E%90%20%EB%AA%A8%EC%A7%91%20%EC%95%88%EB%82%B4.pdf&intIdx=10661", None),
]
A_TAG = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.I | re.S)
ATTR = re.compile(r"""(href|onclick)\s*=\s*("([^"]*)"|'([^']*)')""", re.I)


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def links(page: str, base: str) -> tuple[list[dict], list[dict]]:
    """(첨부파일 같은 링크, 공고·모집 글 링크) — 화면 글에서 <a> 를 뽑는다"""
    files, posts = [], []
    for m in A_TAG.finditer(page):
        attrs = {a.group(1).lower(): (a.group(3) if a.group(3) is not None else a.group(4)) for a in ATTR.finditer(m.group(1))}
        text = _text(m.group(2))[:120]
        href = html.unescape(attrs.get("href") or "")
        onclick = html.unescape(attrs.get("onclick") or "")
        item = {"text": text, "href": urljoin(base, href) if href and not href.lower().startswith("javascript") else href, "onclick": onclick[:200]}
        if FILE_HINT.search(href) or FILE_HINT.search(onclick) or re.search(r"\.(pdf|hwpx?)\b", text, re.I):
            files.append(item)
        elif NOTICE_HINT.search(text):
            posts.append(item)
    return files[:60], posts[:60]


def fetch(client: httpx.Client, url: str) -> dict:
    r = {"url": url}
    try:
        resp = client.get(url)
        r.update(status=resp.status_code, final_url=str(resp.url), bytes=len(resp.content), ctype=resp.headers.get("content-type", ""))
        r["_body"] = resp.text if "html" in r["ctype"] or "text" in r["ctype"] or not r["ctype"] else ""
    except Exception as e:   # 기록만 — 조사 단계
        r["error"] = f"{e.__class__.__name__}: {str(e)[:200]}"
    return r


def main() -> int:
    notices = json.loads(SRC.read_text(encoding="utf-8")).get("notices", [])
    PAGES.mkdir(parents=True, exist_ok=True)
    out = {"at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"), "notices": []}
    with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"}) as c:
        for N in notices:
            rec = {"id": N["id"], "inst": N.get("inst"), "name": N.get("name"), "pages": []}
            for kind, url in (("myhome", N.get("myhome_url")), ("agency", N.get("url"))):
                if not url:
                    continue
                r = fetch(c, url)
                body = r.pop("_body", "")
                if body:
                    (PAGES / f"{N['id']}-{kind}.html").write_text(body[:MAX_SAVE], encoding="utf-8")
                    r["files"], r["posts"] = links(body, r.get("final_url") or url)
                    r["title"] = _text((re.search(r"<title[^>]*>(.*?)</title>", body, re.I | re.S) or [None, ""])[1])[:120]
                rec["pages"].append({"kind": kind, **r})
                print(f"[지방 공사 공고문 찾기] {N['id']} {N.get('inst')} {kind}: {r.get('status') or r.get('error')} · 첨부 같은 링크 {len(r.get('files', []))} · 공고 글 링크 {len(r.get('posts', []))}")
            out["notices"].append(rec)
        out["extra"] = []
        for name, url, *how in EXTRA:
            try:
                resp = c.post(url, data=(how[1] if len(how) > 1 else None), headers={"X-Requested-With": "XMLHttpRequest", "Referer": url.split("/jsp/")[0] + "/"}) if how and how[0] == "post" else c.get(url)
                (PAGES / f"extra-{name}.txt").write_text(resp.text[:MAX_SAVE], encoding="utf-8")
                out["extra"].append({"name": name, "url": url, "status": resp.status_code, "bytes": len(resp.content)})
            except Exception as e:
                out["extra"].append({"name": name, "url": url, "error": f"{e.__class__.__name__}: {str(e)[:200]}"})
            print(f"[지방 공사 공고문 찾기] 더 받기 {name}: {out['extra'][-1].get('status') or out['extra'][-1].get('error')}")
        out["pdfs"] = []
        txt_dir = ROOT / "evidence" / "local"
        txt_dir.mkdir(parents=True, exist_ok=True)
        from app.notice_pdf import pdf_text, pdf_text_alt
        for nid, url, form in PDFS:
            rec = {"id": nid, "url": url}
            try:
                resp = c.post(url, data=form) if form else c.get(url)
                rec.update(status=resp.status_code, bytes=len(resp.content), ctype=resp.headers.get("content-type", ""), pdf=resp.content[:4] == b"%PDF")
                if rec["pdf"]:
                    txt = pdf_text(resp.content)
                    if len(txt or "") < 500:
                        txt = pdf_text_alt(resp.content) or txt
                    (txt_dir / f"{nid}.txt").write_text(txt or "", encoding="utf-8")
                    rec["chars"] = len(txt or "")
            except Exception as e:
                rec["error"] = f"{e.__class__.__name__}: {str(e)[:200]}"
            out["pdfs"].append(rec)
            print(f"[지방 공사 공고문 찾기] 공고문 {nid}: {rec.get('status') or rec.get('error')} · PDF {rec.get('pdf')} · 글 {rec.get('chars')}자")
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
