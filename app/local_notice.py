"""지방 공사 임대 공고문 받기·읽기 — 2단계 (기능 local_rental_read, 2026-12-02 운영자 '안양시 청년 행복주택 예비입주자(삼신6차·비산초교) 왜 PDF 못 읽어?' → '진행해').

1단계(app/local_rental.py)는 마이홈포털 목록 API 만 받아 공고문이 없었다. API 의 접수 기간도 공고문과 다를 수 있다
(LOC-21629: API 2026-11-30~2027-03-31, 공고문 '인터넷 청약 신청기간 : 2026.12.14.(월) 10:00 ~ 12.18.(금) 17:00').
기관마다 누리집이 달라 기관별로 받는다 — 받는 길은 tools/qa/local_notice_probe.py 조사(evidence/qa/local-probe/)로 확인한 것만:
  안양도시공사 auchome.auc.or.kr: POST /jsp/guser/notice_list.jsp(pagenum, Noticecategory=01 공고) → notice_view('번호') →
    POST /jsp/guser/notice_view.jsp(Noticeid) → file_download('파일','상세') → POST /jsp/admin/fileDownload.jsp(file_id, detail_file_id) = PDF
읽는 것: 접수 기간(인터넷 청약 신청기간), 임대조건 표(지구 · 형 · 계층 · 보증금 · 월 임대료). 자격 판정은 아직 하지 않는다.
임대조건 줄은 '보증금 = 계약금 + 잔금, 계약금 = 보증금의 10%'가 맞을 때만 받는다(글 순서가 섞여 숫자를 잘못 짝지으면 버림).
"""
from __future__ import annotations

import html
import re
from typing import Optional

import httpx

AUC = "https://auchome.auc.or.kr"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def _toks(s: str) -> set[str]:
    """공고 이름 비교용 낱말 — 한글·숫자 2자 이상 (괄호·쉼표로 나뉜 지구 이름 '삼신6차', '비산초교' 등)"""
    return {t for t in re.findall(r"[가-힣0-9A-Za-z]{2,}", s or "") if t not in {"모집공고", "모집", "공고", "입주자", "예비입주자"}}


def pick(items: list[tuple[str, str]], name: str) -> Optional[str]:
    """목록 [(번호, 제목)] 에서 공고 이름과 낱말이 가장 많이 겹치는 글 번호 — 이름 낱말의 60% 이상 겹쳐야"""
    want = _toks(name)
    best, score = None, 0.0
    for nid, title in items:
        s = len(want & _toks(title)) / max(1, len(want))
        if s > score:
            best, score = nid, s
    return best if score >= 0.6 else None


def auc_list(page: str) -> list[tuple[str, str]]:
    return [(m.group(1), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip())
            for m in re.finditer(r"notice_view\('(\d+)'\);?\"?>(.*?)</a>", page, re.S)]


def auc_pdf(view: str) -> Optional[tuple[str, str, str]]:
    """상세 화면 → (file_id, detail_file_id, 파일 이름) — 이름에 '공고'가 있는 PDF 를 먼저"""
    files = [(m.group(1), m.group(2), html.unescape(re.sub(r"<[^>]+>", "", m.group(3))).strip())
             for m in re.finditer(r"file_download\('(\d+)'\s*,\s*'(\d+)'\).*?class=\"file-name\">(.*?)<small", view, re.S)]
    files = [f for f in files if f[2].lower().endswith(".pdf")]
    files.sort(key=lambda f: "공고" not in f[2])
    return files[0] if files else None


def fetch_auc(name: str, client: httpx.Client, log: list[str]) -> Optional[dict]:
    """안양도시공사: 공고 이름으로 글을 찾아 공고문 PDF 를 받는다 → {'pdf': bytes, 'file': 이름, 'post': 글 번호}"""
    h = {"X-Requested-With": "XMLHttpRequest", "Referer": AUC + "/"}
    for page in (1, 2):
        lst = client.post(f"{AUC}/jsp/guser/notice_list.jsp", data={"pagenum": str(page), "Noticecategory": "", "Noticename": "", "Noticeuseyn": ""}, headers=h)
        post = pick(auc_list(lst.text), name)
        if post:
            break
    else:
        log.append(f"[지방 공고문] 안양도시공사 '{name[:40]}' — 공지사항 1~2쪽에서 같은 이름 글을 못 찾음")
        return None
    view = client.post(f"{AUC}/jsp/guser/notice_view.jsp", data={"Noticeid": post}, headers=h)
    f = auc_pdf(view.text)
    if not f:
        log.append(f"[지방 공고문] 안양도시공사 글 {post} — PDF 첨부 없음")
        return None
    r = client.post(f"{AUC}/jsp/admin/fileDownload.jsp", data={"file_id": f[0], "detail_file_id": f[1]}, headers={"Referer": AUC + "/"})
    if r.content[:4] != b"%PDF":
        log.append(f"[지방 공고문] 안양도시공사 글 {post} '{f[2]}' — 받은 파일이 PDF 가 아님({r.headers.get('content-type')})")
        return None
    return {"pdf": r.content, "file": f[2], "post": post}


HOSTS = {"auchome.auc.or.kr": fetch_auc}


def host_of(url: Optional[str]) -> Optional[str]:
    m = re.match(r"https?://([^/]+)", url or "")
    return m.group(1).lower() if m else None


# ---------- 읽기 ----------
DAY = r"(\d{4})\.\s?(\d{1,2})\.\s?(\d{1,2})\.?\s?\([월화수목금토일]\)\s?(\d{1,2}:\d{2})"
DAY2 = r"(?:(\d{4})\.\s?)?(\d{1,2})\.\s?(\d{1,2})\.?\s?\([월화수목금토일]\)\s?(\d{1,2}:\d{2})"


def read_apply(text: str) -> Optional[dict]:
    """'인터넷 청약 (PC) ◾ 신청기간 : 2026.12.14.(월) 10:00 ~ 12.18.(금) 17:00' → 접수 기간 (인터넷 청약을 먼저, 없으면 첫 '신청기간')"""
    t = re.sub(r"\s+", " ", text)
    m = re.search(r"인터넷\s?청약[^◆]{0,60}?신청\s?기간\s?:\s?" + DAY + r"\s?~\s?" + DAY2, t) or re.search(r"신청\s?기간\s?:\s?" + DAY + r"\s?~\s?" + DAY2, t)
    if not m:
        return None
    y, mo, d, t1, y2, mo2, d2, t2 = m.groups()
    y2 = y2 or y
    start, end = f"{y}-{int(mo):02d}-{int(d):02d}", f"{y2}-{int(mo2):02d}-{int(d2):02d}"
    if end < start:
        return None
    return {"apply_start": start, "apply_end": end, "apply_time": f"{y}.{int(mo):02d}.{int(d):02d} {t1} ~ {y2}.{int(mo2):02d}.{int(d2):02d} {t2}",
            "quote": m.group(0)[:160]}


GROUP = r"(소득\s?없는\s?청년|소득\s?있는\s?청년|청년|대학생|고령자|주거급여\s?수급자|\(예비\)\s?신혼부부\s?,?\s?한부모가족\s?,?\s?다자녀가구|\(예비\)\s?신혼부부\s?,?\s?한부모가족|\(예비\)\s?신혼부부|신혼부부|한부모가족|다자녀가구)"
ROW = re.compile(GROUP + r"\s+([\d,]{7,})\s+([\d,]{6,})\s+([\d,]{7,})\s+([\d,]{5,})")


def _n(s: str) -> int:
    return int(s.replace(",", ""))


def read_rents(text: str) -> list[dict]:
    """임대조건 표 '◆ 임대조건 … 삼신6차 아파트 59 소득 없는 청년 115,260,000 11,526,000 103,734,000 470,640 …'
    → [{complex: 지구, type: 형, group, deposit, rent}]. 지구·형은 그 줄 앞의 가장 가까운 지구 이름·숫자 형."""
    i = text.find("임대조건")
    if i < 0:
        return []
    seg = text[i:i + 4000]
    flat = re.sub(r"\s+", " ", seg)
    rows = []
    zones = [(m.start(), m.group(0)) for m in re.finditer(r"(?:[가-힣][가-힣0-9]*\s){0,2}[가-힣][가-힣0-9]*\s?(?:아파트|주변|지구|단지)", flat)]   # PDF 줄바꿈 '비산 초교 주변' — 한글로 시작하는 낱말 3개까지
    types = [(m.start(), m.group(1)) for m in re.finditer(r"(?:^|\s)(\d{2})(?:\s?[A-Z])?\s(?=소득|청년|\(예비\)|신혼|고령|대학)", flat)]
    for m in ROW.finditer(flat):
        dep, con, bal, rent = (_n(x) for x in m.groups()[1:])
        if dep != con + bal or abs(con * 10 - dep) > 10:
            continue   # 보증금 = 계약금 + 잔금, 계약금 = 10% 가 아니면 숫자 짝이 틀린 것
        zp, zone = next(((p, z) for p, z in reversed(zones) if p < m.start()), (-1, None))
        typ = next((t for p, t in reversed(types) if zp < p < m.start()), None)   # 형 숫자는 같은 지구 안의 것만 (비산초교 줄엔 형이 없음 — 앞 지구의 59 를 빌리지 않음)
        rows.append({"complex": re.sub(r"\s+", "", zone) if zone else None, "type": typ or "", "group": re.sub(r"\s+", " ", m.group(1)),
                     "deposit": dep, "rent": rent})
    return rows
