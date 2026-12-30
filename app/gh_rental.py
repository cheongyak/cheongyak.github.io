"""GH(경기주택도시공사) 임대 모집공고 수집 — 1단계: 목록·접수 기간·공고문 연결만, 자격 판정은 하지 않음 (기능 gh_rental).
2026-10-21 사용자 'GH 임대 → 공공지원 민간임대 순서로 추가'.

LH·SH·청약 수집과 완전히 따로 돈다 — 결과는 docs/gh-rental.json, 공고문 글은 evidence/gh/<글번호>.txt(한 번 저장하면 다시 쓰지 않음).
공공데이터 API 가 없고 GH 청약센터(apply.gh.or.kr)는 Actions 서버에서 접속이 안 돼(2026-10-21 tools/qa/gh_probe.py, 시간 초과),
GH 누리집 '청약정보 > 분양/임대 공고' 게시판의 '주택' 분류(srCategoryId=12)를 읽는다:
 - 목록  https://www.gh.or.kr/gh/announcement-of-salerental001.do?mode=list&srCategoryId=12&articleLimit=10&article.offset=<0,10,…>
         <td class="title"><a href="?mode=view&articleNo=65277…">제목</a> · <td class="date">26.10.16</td> · 첨부 ?mode=download&articleNo&attachNo (alt 에 파일 이름)
 - 상세  ?mode=view&articleNo=<글번호> — 첨부가 목록에 없으면 여기서 찾는다
읽는 것: 글번호·제목·등록일·공고 종류(제목 낱말)·접수 기간(공고문 글, SH 와 같은 규칙 app.sh_rental.apply_period). 분양 공고(청약홈에 있음)는 뺀다.
모르면 비워 두고 화면은 '공고문 확인'. 자격 판정은 2단계(종류별 정답 데이터 뒤)에서.
실행: python -m app.gh_rental (Actions 'GH 임대 수집' gh-rental.yml)"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx

from app.sh_rental import apply_period

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "gh-rental.json"
TEXT_DIR = ROOT / "evidence" / "gh"
LOG = ROOT / "evidence" / "qa" / "gh-rental-log.txt"
KST = timezone(timedelta(hours=9))
BOARD = "https://www.gh.or.kr/gh/announcement-of-salerental001.do"
LOOKBACK_DAYS = 60
MAX_PAGES = 8
UA = {"User-Agent": "Mozilla/5.0 (cheongyak-bot; +https://github.com/cheongyak/cheongyak.github.io)", "Accept-Language": "ko-KR,ko;q=0.9"}

WANT = re.compile(r"모집")
SKIP = re.compile(r"발표|결과|당첨|계약\s?안내|심사|재계약|설명회|서류\s?제출|안내문|연기|취소|경쟁률|게시|변동|명단|선정")
SALE = re.compile(r"분양주택|분양\s?전환\s?(?!공공임대)|임의공급|공공분양|민영주택")   # 분양 공고는 청약홈(일반분양·임의공급)에서 다룬다
KINDS = [
    (r"행복\s?주택", "행복주택"),
    (r"장기\s?전세", "장기전세"),
    (r"신혼|신생아", "신혼·신생아 매입임대"),
    (r"청년.{0,10}매입|매입.{0,20}청년|청년형", "청년 매입임대"),
    (r"매입\s?임대", "매입임대"),
    (r"전세\s?임대", "전세임대"),
    (r"국민\s?임대", "국민임대"),
    (r"영구\s?임대", "영구임대"),
    (r"통합\s?공공\s?임대", "통합공공임대"),
    (r"공공\s?임대", "공공임대"),
    (r"기숙사", "기숙사"),
]
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def feature_on(name: str) -> bool:
    try:
        return json.loads((ROOT / "docs" / "config.json").read_text(encoding="utf-8")).get("features", {}).get(name) is not False
    except Exception:
        return True


def kind_of(title: str) -> str:
    return next((k for p, k in KINDS if re.search(p, title)), "기타 임대")


def _date(s: str) -> Optional[str]:
    m = re.search(r"(\d{2,4})\.(\d{1,2})\.(\d{1,2})", s or "")
    if not m:
        return None
    y = int(m.group(1)) + (2000 if len(m.group(1)) == 2 else 0)
    return f"{y:04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"


def files_in(chunk: str) -> list[dict]:
    """?mode=download&articleNo=…&attachNo=… 링크와 파일 이름 (img alt 'GH <이름> - 다운로드' 또는 링크 글자)"""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="(\?mode=download&(?:amp;)?articleNo=(\d+)&(?:amp;)?attachNo=(\d+))"[^>]*>(.*?)</a>', chunk, re.S):
        if m.group(3) in seen:
            continue
        seen.add(m.group(3))
        alt = re.search(r'alt="(?:GH\s)?(.*?)\s?-\s?다운로드"', m.group(4))
        name = html.unescape(alt.group(1)) if alt else strip(m.group(4))
        name = re.sub(r"\s*\(\s*다운로드\s*\)\s*$", "", name).strip()   # 2026-11-30: 이름 끝에 ' (다운로드)' 가 붙는 글(GH-65397)은 '.pdf' 로 끝나지 않아 공고문을 못 읽었다
        out.append({"name": name, "url": f"{BOARD}?mode=download&articleNo={m.group(2)}&attachNo={m.group(3)}"})
    return out


def rows_from(page: str) -> list[dict]:
    out = []
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        r = m.group(1)
        a = re.search(r'<td class="title">.*?<a href="\?mode=view&(?:amp;)?articleNo=(\d+)[^"]*"[^>]*>(.*?)</a>', r, re.S)
        if not a:
            continue
        d = re.search(r'<td class="date">(.*?)</td>', r, re.S)
        cat = re.search(r'<td class="category">(.*?)</td>', r, re.S)
        out.append({"no": a.group(1), "title": strip(a.group(2)), "date": _date(strip(d.group(1))) if d else None,
                    "category": strip(cat.group(1)) if cat else None, "files": files_in(r)})
    return out


def pick_pdf(files: list[dict]) -> Optional[dict]:
    pdfs = [f for f in files if str(f.get("name", "")).lower().endswith(".pdf")]
    pdfs.sort(key=lambda f: (0 if re.search(r"공고", f["name"]) else 1, 1 if re.search(r"명단|서식|신청서|목록|안내문", f["name"]) else 0))
    return pdfs[0] if pdfs else None


APPLY = "https://apply.gh.or.kr"
APPLY_LIST = APPLY + "/sb/sr/sr7150/selectPbancRentHouseList.do"      # GH주택청약센터 > 청약공고 > 임대주택
APPLY_DETAIL = APPLY + "/sb/sr/sr7150/selectPbancDetailView.do"


def _title_key(s: str) -> str:
    """제목 견주기용: 괄호·대괄호 말머리, '공고', 띄어쓰기·기호를 뺀 글"""
    return re.sub(r"공고|[^0-9A-Za-z가-힣]", "", re.sub(r"\[[^\]]*\]", "", s or ""))


def apply_rows(page: str) -> list[dict]:
    """GH주택청약센터 청약공고 목록 한 쪽 → [{'pbancNo','kind','type','title','posted','close'}] (구조 확인 evidence/qa/gh-apply/, 2026-12-23)"""
    out = []
    for m in re.finditer(r"<a\b[^>]*class=\"text_cut\"[^>]*data-previewYn=\"([^\"]*)\"[^>]*data-pbancNo=\"(\d+)\"[^>]*data-pbancKndCd=\"([^\"]*)\"[^>]*data-bizTyNm=\"([^\"]*)\"[^>]*>(.*?)</a>(.*?)</tr>", page, re.S):
        ds = re.findall(r"(20\d\d-\d\d-\d\d)", m.group(6))
        out.append({"previewYn": m.group(1), "pbancNo": m.group(2), "kind": m.group(3), "type": html.unescape(m.group(4)),
                    "title": re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(5)))).strip(),
                    "posted": ds[0] if ds else None, "close": ds[1] if len(ds) > 1 else None})
    return out


def apply_files(page: str) -> list[dict]:
    """GH주택청약센터 공고 상세 → 공고문 파일 [{'name','url'}] ('공고문' 칸의 selectFileDown.do 링크와 '이름 (N Byte)')"""
    out, seen = [], set()
    for m in re.finditer(r"<a href=\"(https://apply(?:-cdn)?\.gh\.or\.kr/sr/sr\d+/selectFileDown\.do\?[^\"]+)\"\s*>\s*([^<]+?)\s*\(\d+ ?Byte\)", page):
        url, name = html.unescape(m.group(1)), html.unescape(m.group(2)).strip()
        if url not in seen:
            seen.add(url)
            out.append({"name": name, "url": url})
    return out


def apply_center(c, row: dict) -> tuple[list[dict], str, Optional[dict]]:
    """게시글에 첨부가 없는 GH 공고의 공고문을 GH주택청약센터에서 찾는다 (기능 gh_apply, 2026-12-23 운영자 '1234전부진행' ① — GH-65394 안양냉천).
    목록 첫 쪽에서 제목이 같고(말머리·'공고'·띄어쓰기 무시) 공고일이 같은 공고가 **하나뿐**일 때만 그 상세의 공고문 파일을 돌려준다. 아니면 빈 목록과 이유.
    요청은 목록 1번 + 상세 1번 (robots.txt: 모두 허용). (파일 목록, 기록용 문장, 찾은 공고)"""
    try:
        rows = apply_rows(c.get(APPLY_LIST).text)
    except Exception as e:
        return [], f"GH주택청약센터 목록 받기 실패 {e.__class__.__name__}", None
    k = _title_key(row.get("title", ""))
    hit = [r for r in rows if len(k) >= 6 and (lambda t: t == k or (len(t) >= 6 and (t in k or k in t)))(_title_key(r["title"]))
           and (not row.get("date") or not r["posted"] or r["posted"] == row["date"])]
    if len(hit) != 1:
        return [], f"GH주택청약센터 목록 {len(rows)}건에서 같은 공고를 {'못 찾음' if not hit else str(len(hit)) + '건 찾아 고르지 않음'}", None
    h = hit[0]
    try:
        d = c.post(APPLY_DETAIL, data={"previewYn": h["previewYn"] or "N", "pbancNo": h["pbancNo"], "pbancKndCd": h["kind"], "bizTyNm": h["type"]})
        files = apply_files(d.text) if d.status_code == 200 else []
        if _title_key(h["title"]) not in _title_key(re.sub(r"<[^>]+>", " ", d.text)):
            return [], f"GH주택청약센터 상세(공고 {h['pbancNo']}) 제목이 목록과 달라 쓰지 않음", None
    except Exception as e:
        return [], f"GH주택청약센터 상세 받기 실패 {e.__class__.__name__}", None
    return files, f"GH주택청약센터 공고 {h['pbancNo']} '{h['title'][:30]}' 공고문 {len(files)}개", h


def notice_pdfs(files: list[dict]) -> list[dict]:
    """공고문 PDF 모두 (이름에 '공고', 서식·명단·안내문 제외) — 단지별 공고문이 여럿인 공고(GH-65477 안산·구리 정정: 2개)"""
    return [f for f in files if str(f.get("name", "")).lower().endswith(".pdf") and re.search(r"공고", f["name"]) and not re.search(r"명단|서식|양식|신청서|목록|안내문", f["name"])][:6]


def read_all_pdfs(c, pdfs: list[dict]) -> tuple[Optional[str], str]:
    """공고문 PDF 여러 개를 모두 읽어 '═══ 파일 이름 ═══' 줄로 나눠 한 글로. 하나라도 못 읽으면 None (반쪽 글로 임대조건을 싣지 않으려고)."""
    from app.lh_rental import pdf_to_text
    parts = []
    for f in pdfs:
        p = c.get(f["url"])
        t, m = pdf_to_text(p.content) if p.status_code == 200 and p.content[:4] == b"%PDF" else (None, f"PDF 아님(HTTP {p.status_code})")
        if not t:
            return None, f"공고문 {len(pdfs)}개 중 '{f['name'][:30]}' {m}"
        parts.append(f"═══ {f['name']} ═══\n{t}")
    t = "\n\n".join(parts)
    return t, f"PDF 읽음 {len(t)}자(공고문 {len(pdfs)}/{len(pdfs)}개)"


def body_text(page: str, title: str) -> Optional[str]:
    """게시글 본문 글 — 제목 다음 '조회수 : N' 뒤부터 '이전글 :' 앞까지 (GH-65394 안양냉천: 첨부 없이 'GH주택청약센터를 참고' 한 문장뿐)."""
    t = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", " ", page, flags=re.S)
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))
    m = re.search(r"조회수 ?: ?(?:--> ?)?[\d,]+ (.*?) (?:이전글|다음글|목록) ?[:：]?", t)
    b = m.group(1).strip() if m else ""
    return b[:600] if len(b) >= 5 else None


def alt_text(c, files: list[dict], no: str, msg: str, tp: Path) -> tuple[Optional[str], str, Optional[int], Optional[str]]:
    """PDF 글을 못 얻었을 때 (2026-12-22): ① 공고문 .hwpx ② 옛 .hwp → 글(evidence/gh/<번호>.txt, 읽기 규칙에 씀) ③ 그림 PDF → 글자 인식본을
    evidence/gh/ocr/<번호>.txt 에 따로(판정에 안 씀) ④ 첨부가 하나도 없으면 게시글 본문을 그대로 남긴다.
    한글 파일이 여럿인 공고(GH-65449 단지별 공고문 4개)는 첫 파일만 읽고 그 사실을 기록에 적는다. (글, 기록용 문장, 글자 인식본 글자 수, 게시글 본문)"""
    from app.hwpx_text import hwpx_to_text
    from app.notice_alt import hwp_to_text, ocr_pdf
    for ext, fn in ((".hwpx", hwpx_to_text), (".hwp", lambda d: hwp_to_text(d, feature_on("hwp_dist")))):   # 기능 hwp_dist: 배포용 문서도 풀어 읽음
        docs = [f for f in files if str(f.get("name", "")).lower().endswith(ext) and re.search(r"공고", f["name"]) and not re.search(r"명단|서식|양식|신청서", f["name"])][:6]
        got, bad = [], []
        for h in docs:     # 단지별 공고문이 여럿이면(GH-65449 4개) 모두 읽어 '═══ 파일 이름 ═══' 줄로 나눠 한 글로 둔다
            try:
                p = c.get(h["url"])
                t, m = fn(p.content) if p.status_code == 200 else (None, f"{ext} 받기 HTTP {p.status_code}")
            except Exception as e:
                t, m = None, f"{ext} 받기 실패 {e.__class__.__name__}"
            (got if t else bad).append((h["name"], t or m))
        if got:
            t = "\n\n".join((f"═══ {n} ═══\n" if len(docs) > 1 else "") + x for n, x in got)
            tp.write_text(t, encoding="utf-8")
            return t, f"{ext[1:].upper()} 읽음 {len(t)}자(공고문 {len(got)}/{len(docs)}개)" + ("".join(f" · 못 읽음 '{n[:30]}': {x}" for n, x in bad)), None, None
        if bad:
            msg = f"{msg} · " + " · ".join(x for _, x in bad[:2])
    if (f := pick_pdf(files)) and "글자를 못 읽는 PDF" in msg:
        op = TEXT_DIR / "ocr" / f"{no}.txt"
        if op.exists():
            return None, f"{msg} · 글자 인식본 있음(참고용, 판정에 안 씀)", len(op.read_text(encoding="utf-8")), None
        try:
            p = c.get(f["url"])
            t, m = ocr_pdf(p.content) if p.status_code == 200 else (None, f"PDF 받기 HTTP {p.status_code}")
        except Exception as e:
            t, m = None, f"글자 인식 실패 {e.__class__.__name__}"
        if t:
            op.parent.mkdir(parents=True, exist_ok=True)
            op.write_text(t, encoding="utf-8")
            return None, f"{msg} · {m}", len(t), None
        msg = f"{msg} · {m}"
    if not files:
        try:
            b = body_text(c.get(BOARD, params={"mode": "view", "articleNo": no}).text, "")
        except Exception:
            b = None
        if b:
            (TEXT_DIR / "body").mkdir(parents=True, exist_ok=True)
            (TEXT_DIR / "body" / f"{no}.txt").write_text(b + "\n", encoding="utf-8")
            return None, f"첨부 파일 없음 — 게시글 본문: '{b[:120]}'", None, b
        return None, "첨부 파일 없음 · 게시글 본문도 못 읽음", None, None
    return None, msg, None, None


def notice_record(row: dict, files: list[dict], text: Optional[str]) -> dict:
    title, f = row["title"], pick_pdf(files)
    per = apply_period(text or "", row.get("date"))
    return {
        "id": "GH-" + row["no"], "org": "GH", "name": title, "type": kind_of(title),
        "youth": bool(re.search(r"청년|대학생", title)), "judge_type": False,   # 1단계: 자격 판정 안 함
        "region": "경기도", "posted": row.get("date"), "close": per["apply_end"] if per else None, "status": None,
        "url": f"{BOARD}?mode=view&articleNo={row['no']}", "url_mobile": f"{BOARD}?mode=view&articleNo={row['no']}",
        "schedule": [{"complex": None, "apply_start": per["apply_start"], "apply_end": per["apply_end"], "docs_target": None, "winner": None,
                      "rank1": per.get("rank1", False), "quote": per["quote"]}] if per else [],
        "complexes": [], "units": [], "rents": [], "terms": None,
        "files": [{"kind": "PDF 공고문" if x is f else "첨부", "name": x["name"], "url": x["url"]} for x in files],
        "notice_pdf": f["url"] if f else None, "notice_text": len(text) if text else None,
        "office": {"place": None, "tel": None},
    }


def main() -> int:
    now = datetime.now(KST)
    since = (now - timedelta(days=LOOKBACK_DAYS)).date().isoformat()
    log = [f"GH 임대 수집 {now:%Y-%m-%d %H:%M}"]
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    prev = {}
    try:
        prev = {n["id"]: n for n in json.loads(OUT.read_text(encoding="utf-8")).get("notices", [])}
    except Exception:
        pass
    rows: list[dict] = []
    notices: list[dict] = []
    with httpx.Client(timeout=40, follow_redirects=True, headers=UA) as c:
        for page in range(MAX_PAGES):
            try:
                r = c.get(BOARD, params={"mode": "list", "srCategoryId": "12", "articleLimit": "10", "article.offset": str(page * 10)})
                rr = rows_from(r.text)
                log.append(f"[목록] {page + 1}쪽 HTTP {r.status_code} · {len(rr)}줄" + (f" · {rr[-1]['date']}" if rr else ""))
            except Exception as e:
                log.append(f"[목록] {page + 1}쪽 실패 {e.__class__.__name__}")
                break
            new = [x for x in rr if x["no"] not in {y["no"] for y in rows}]
            if not new:
                break
            rows += new
            if all((x["date"] or "9999") < since for x in new):
                break
            time.sleep(0.5)
        want = [x for x in rows if (x["date"] or "") >= since and WANT.search(x["title"]) and not SKIP.search(x["title"]) and not SALE.search(x["title"])]
        log.append(f"[목록] 전체 {len(rows)}줄 · {since} 이후 임대 입주자 모집공고 {len(want)}건 (분양·발표·결과 글 뺌)")
        for x in want:
            nid = "GH-" + x["no"]
            tp = TEXT_DIR / f"{x['no']}.txt"
            try:
                files = x["files"]
                if not files:   # 목록에 첨부가 없으면 상세에서
                    v = c.get(BOARD, params={"mode": "view", "articleNo": x["no"]})
                    files = files_in(v.text)
                    if not files:
                        (ROOT / "evidence/qa/gh").mkdir(parents=True, exist_ok=True)
                        (ROOT / "evidence/qa/gh" / f"view-{x['no']}.html").write_text(v.text[:300_000], encoding="utf-8")   # 원인 확인용
                center = None
                if not files and feature_on("gh_apply") and not tp.exists():   # 기능 gh_apply: 게시글에 첨부가 없으면 GH주택청약센터에서 같은 공고의 공고문을 찾는다
                    files, cmsg, center = apply_center(c, x)
                    log.append(f"[공고문] {nid} {cmsg}")
                elif not files and feature_on("gh_apply") and (prev.get(nid) or {}).get("apply_center"):
                    center, files = prev[nid]["apply_center"], [{"name": f["name"], "url": f["url"]} for f in prev[nid].get("files") or []]
                text, msg = None, "공고문 PDF 없음"
                many = notice_pdfs(files) if feature_on("gh_rents") else []
                if tp.exists() and len(many) > 1 and tp.read_text(encoding="utf-8").count("\n═══ ") + 1 < len(many) and not tp.read_text(encoding="utf-8").startswith("═══ "):
                    # 공고문 PDF 가 여럿인데 예전에 하나만 읽어 둔 글(GH-65477): 모두 다시 읽어 바꾼다. 쪽 경계 파일은 글이 달라져 지운다
                    t2, m2 = read_all_pdfs(c, many)
                    if t2:
                        tp.write_text(t2, encoding="utf-8")
                        from app.notice_pdf import pages_path
                        pages_path(tp).unlink(missing_ok=True)
                        log.append(f"[공고문] {nid} {m2} — 하나만 읽어 둔 글을 바꿈")
                    else:
                        log.append(f"[공고문] {nid} 다시 읽기 실패: {m2}")
                if tp.exists():
                    text, msg = tp.read_text(encoding="utf-8"), "이전 글"
                    from app.notice_pdf import pages_path, save_pages
                    if not pages_path(tp).exists() and (f := pick_pdf(files)):   # 쪽 경계가 없는 예전 공고: PDF 를 한 번 더 받아 쪽 경계만 만든다 (2026-12-02)
                        try:
                            p = c.get(f["url"])
                            if p.status_code == 200 and p.content[:4] == b"%PDF":
                                from app.lh_rental import pdf_to_text
                                save_pages(tp, pdf_to_text(p.content)[0])
                        except Exception:
                            pass
                elif len(many) > 1:
                    text, msg = read_all_pdfs(c, many)
                    if text:
                        tp.write_text(text, encoding="utf-8")
                elif (f := pick_pdf(files)):
                    p = c.get(f["url"])
                    if p.status_code == 200 and p.content[:4] == b"%PDF":
                        from app.lh_rental import pdf_to_text
                        text, msg = pdf_to_text(p.content)
                        if text:
                            tp.write_text(text, encoding="utf-8")
                            from app.notice_pdf import save_pages
                            save_pages(tp, text)
                    else:
                        msg = f"PDF 아님(HTTP {p.status_code}, {len(p.content)}바이트)"
                ocr_n, body = None, None
                if not text and feature_on("notice_alt"):   # 기능 notice_alt (2026-12-22): HWPX → 옛 .hwp → 그림 PDF 글자 인식(참고용) → 첨부가 없으면 게시글 본문
                    text, msg, ocr_n, body = alt_text(c, files, x["no"], msg, tp)
                rec = notice_record(x, files, text)
                if text and feature_on("gh_rents"):   # 기능 gh_rents: 공고문 임대조건 표(검산 통과한 줄만). 공고문 PDF 가 여럿인데 다 못 읽은 글이면 싣지 않는다
                    from app.gh_terms import parse_gh_rents
                    whole = len(many) <= 1 or text.startswith("═══ ")
                    rows, bad = parse_gh_rents(text, x["title"]) if whole else ([], f"공고문 {len(many)}개 중 하나만 읽은 글")
                    rec["rents"] = rows
                    if bad:
                        rec["rents_note"] = bad
                        log.append(f"[임대조건] {nid} 못 읽음: {bad}")
                    elif rows:
                        log.append(f"[임대조건] {nid} {len(rows)}줄 (검산: 계약금 + 잔금 = 보증금)")
                if center:
                    rec["apply_center"] = {k: center.get(k) for k in ("pbancNo", "title", "posted", "close", "kind", "type", "previewYn")}   # 공고문 출처: GH주택청약센터
                if not text and feature_on("notice_alt"):
                    rec["notice_miss"] = msg      # 화면 '공고문 미수집' 사유
                    if ocr_n:
                        rec["notice_ocr"] = ocr_n
                        if feature_on("ocr_period"):   # 글자 인식본의 신청기간 — 화면에 '글자 인식 · 확인 필요'로만 (요일 검산을 통과한 한 가지일 때만)
                            from app.notice_alt import ocr_period
                            op_ = TEXT_DIR / "ocr" / f"{x["no"]}.txt"
                            if op_.exists() and (pr_ := ocr_period(op_.read_text(encoding="utf-8"))):
                                rec["ocr_period"] = pr_
                    if body:
                        rec["body"] = body        # 게시글 본문(첨부 없는 글) — 원문 그대로, 앞 600자
                    log.append(f"[공고문] {nid} 본문 미수집: {msg}")
                if feature_on("gh_extra"):   # 세션이 공고문을 읽어 써 둔 보강 데이터(검사 통과분만) — app/gh_extra.py
                    from app import gh_extra
                    log.extend(gh_extra.apply(rec, text))
                notices.append(rec)
                log.append(f"[공고] {nid} {x['title'][:40]} · {rec['type']} · 첨부 {len(files)} · {msg} · 접수 "
                           + (f"{rec['schedule'][0]['apply_start']}~{rec['schedule'][0]['apply_end']}" if rec["schedule"] else "못 읽음"))
                time.sleep(0.5)
            except Exception as e:
                log.append(f"[공고] {nid} 실패 {e.__class__.__name__}: {str(e)[:120]}")
    if not notices and prev:
        log.append("[경고] GH 공고를 0건 읽음 — 지난 결과를 그대로 둠")
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
        print("\n".join(log))
        return 0
    out = {"updated": now.strftime("%Y-%m-%d %H:%M"), "source": "GH 누리집 청약정보 > 분양/임대 공고 > 주택 (경기주택도시공사)", "count": len(notices), "notices": notices}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
