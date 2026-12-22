"""SH(서울주택도시개발공사) 임대 모집공고 수집 — 1단계: 목록·접수 기간·공고문 연결만, 자격 판정은 하지 않음 (기능 sh_rental).
2026-10-06 사용자 '임대 범위 넓히기(SH 공고 추가) — 너가 추천하는 방향으로 진행'.

LH 수집(app/lh_rental.py)·청약 수집과 완전히 따로 돈다 — 결과는 docs/sh-rental.json, 공고문 글은 evidence/sh/<글번호>.txt(한 번 저장하면 다시 쓰지 않음).
공공데이터 API 가 없어 SH 인터넷청약시스템 '공고 및 공지 > 주택임대' 게시판을 읽는다(구조는 tools/qa/sh_probe.py 로 2026-10-06 확인, evidence/qa/sh-probe.txt):
 - 목록  /app/lay2/program/S48T1581C563/www/brd/m_247/list.do?multi_itm_seq=2  — <a onclick="getDetailView('310653')">제목</a> … 등록일
 - 상세  같은 경로 view.do?multi_itm_seq=2&seq=<글번호>  — 첨부 목록 initParam.downList = [{brdId, seq, fileSeq, oriFileNm, fileTp}]
 - 첨부  /com/file/existFile.do (POST) → /com/file/innoFD.do?brdId&seq&fileSeq&fileTp (GET, PDF)
읽는 것: 글번호·제목·등록일, 공고 종류(제목 낱말), 청년 대상 여부(제목), 접수 기간(공고문 글에서 '접수' 근처 날짜 범위 — 등록일 뒤 120일 안일 때만).
모르면 비워 두고 화면은 '공고문 확인'. 자격 판정은 2단계(종류별 정답 데이터 뒤)에서.
실행: python -m app.sh_rental (Actions 'SH 임대 수집' sh-rental.yml)"""
from __future__ import annotations

import html
import json
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

from app.sh_terms import jeonse_schedule, parse_sh_terms
from app.lh_rental import feature_on

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "sh-rental.json"
TEXT_DIR = ROOT / "evidence" / "sh"
LOG = ROOT / "evidence" / "qa" / "sh-rental-log.txt"
KST = timezone(timedelta(hours=9))
BASE = "https://www.i-sh.co.kr"
BRD = BASE + "/app/lay2/program/S48T1581C563/www/brd/m_247/"
VIEW_PUBLIC = BASE + "/main/lay2/program/S1T294C297/www/brd/m_247/view.do?multi_itm_seq=2&seq={seq}"   # 사용자에게 여는 주소(PC·모바일 공용)
LOOKBACK_DAYS = 60
MAX_PAGES = 6
UA = {"User-Agent": "Mozilla/5.0 (cheongyak-bot; +https://github.com/cheongyak/cheongyak.github.io)", "Accept-Language": "ko-KR,ko;q=0.9"}

# 입주자 모집공고만 (당첨자·예비자 발표, 계약 안내, 심사 결과, 재계약 등은 뺀다)
WANT = re.compile(r"모집")
SKIP = re.compile(r"발표|결과|당첨|계약\s?안내|심사|재계약|설명회|서류\s?제출|안내문|연기|취소|경쟁률|게시")
# 공고 종류 (제목 낱말, 앞에서부터 처음 맞는 것)
KINDS = [
    (r"청년\s?안심\s?주택|역세권\s?청년", "청년안심주택"),
    (r"장기\s?전세|미리\s?내\s?집", "장기전세"),
    (r"사회\s?주택|토지지원", "사회주택"),
    (r"신혼|신생아", "신혼·신생아 매입임대"),
    (r"청년.{0,10}매입|매입.{0,20}청년|청년형", "청년 매입임대"),
    (r"매입\s?임대", "매입임대"),
    (r"행복\s?주택", "행복주택"),
    (r"국민\s?임대", "국민임대"),
    (r"영구\s?임대", "영구임대"),
    (r"장기\s?안심", "장기안심주택"),
    (r"공공\s?임대|공공\s?지원", "공공임대"),
]
strip = lambda s: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def kind_of(title: str) -> str:
    return next((k for p, k in KINDS if re.search(p, title)), "기타 임대")


def rows_from(page: str) -> list[dict]:
    """목록 HTML → [{seq, title, date}] (sh_probe 와 같은 규칙)"""
    out, seen = [], set()
    for m in re.finditer(r"[A-Za-z_]*[Vv]iew\(\s*'?(\d{5,})'?[^)]*\)[^>]*>(.*?)</a>", page, re.S):
        seq, title = m.group(1), strip(m.group(2))
        if seq in seen or not title:
            continue
        seen.add(seq)
        d = re.search(r"(20\d\d-\d\d-\d\d)", page[m.end(): m.end() + 1500])
        out.append({"seq": seq, "title": title, "date": d.group(1) if d else None})
    return out


def downlist(page: str) -> list[dict]:
    m = re.search(r"downList\s*=\s*(\[.*?\]);", page, re.S)
    try:
        return json.loads(m.group(1)) if m else []
    except Exception:
        return []


def pick_pdf(files: list[dict]) -> Optional[dict]:
    """공고문 PDF 하나: 이름에 '공고' 가 있는 PDF 먼저, 없으면 첫 PDF (주택목록·서식 등은 뒤로)"""
    pdfs = [f for f in files if str(f.get("oriFileNm", "")).lower().endswith(".pdf")]
    pdfs.sort(key=lambda f: (0 if re.search(r"공고", f.get("oriFileNm", "")) else 1, 1 if re.search(r"목록|서식|신청서|안내", f.get("oriFileNm", "")) else 0))
    return pdfs[0] if pdfs else None


def pick_hwpx(files: list[dict]) -> Optional[dict]:
    """PDF 가 없을 때 공고문 HWPX 하나 (2026-10-22 SH-311349 은빛주택 — 공고문이 .hwpx 로만 올라옴). 이름에 '공고'가 있는 것 먼저"""
    hs = [f for f in files if str(f.get("oriFileNm", "")).lower().endswith(".hwpx")]
    hs.sort(key=lambda f: (0 if re.search(r"공고", f.get("oriFileNm", "")) else 1, 1 if re.search(r"목록|서식|신청서|안내", f.get("oriFileNm", "")) else 0))
    return hs[0] if hs else None


def pick_hwp(files: list[dict]) -> Optional[dict]:
    """옛 한글 .hwp 공고문 하나 (app/notice_alt.hwp_to_text). 이름에 '공고'가 있는 것 먼저, 서식·신청서는 뒤로"""
    hs = [f for f in files if str(f.get("oriFileNm", "")).lower().endswith(".hwp")]
    hs.sort(key=lambda f: (0 if re.search(r"공고", f.get("oriFileNm", "")) else 1, 1 if re.search(r"목록|서식|양식|신청서|안내", f.get("oriFileNm", "")) else 0))
    return hs[0] if hs and re.search(r"공고", hs[0].get("oriFileNm", "")) else None


def alt_text(c, files: list[dict], pdf: Optional[dict], seq: str, msg: str) -> tuple[Optional[str], str, Optional[int]]:
    """PDF·HWPX 로 글을 못 얻었을 때 (2026-12-22): ① 옛 .hwp 공고문 → 글(읽기 규칙에 씀) ② 그림 PDF → 글자 인식본을 evidence/sh/ocr/<번호>.txt 에 따로 저장
    (틀릴 수 있어 읽기 규칙·판정에 넣지 않는다). (글 또는 None, 기록용 문장, 글자 인식본 글자 수)"""
    from app.notice_alt import hwp_to_text, ocr_pdf

    def get(f: dict):
        c.post(BASE + "/com/file/existFile.do", data={"brdId": f["brdId"], "seq": f["seq"], "fileSeq": f["fileSeq"], "fileTp": f.get("fileTp") or "A"}, headers={"X-Requested-With": "XMLHttpRequest"})
        return c.get(file_url(f))
    if (h := pick_hwp(files)):
        try:
            p = get(h)
            t, m = hwp_to_text(p.content, feature_on("hwp_dist")) if p.status_code == 200 else (None, f"HWP 받기 HTTP {p.status_code}")
        except Exception as e:
            t, m = None, f"HWP 받기 실패 {e.__class__.__name__}"
        if t:
            return t, m, None
        msg = f"{msg} · {m}"
    if pdf and "글자를 못 읽는 PDF" in msg:
        op = TEXT_DIR / "ocr" / f"{seq}.txt"
        if op.exists():
            return None, f"{msg} · 글자 인식본 있음(참고용, 판정에 안 씀)", len(op.read_text(encoding="utf-8"))
        try:
            p = get(pdf)
            t, m = ocr_pdf(p.content) if p.status_code == 200 else (None, f"PDF 받기 HTTP {p.status_code}")
        except Exception as e:
            t, m = None, f"글자 인식 실패 {e.__class__.__name__}"
        if t:
            op.parent.mkdir(parents=True, exist_ok=True)
            op.write_text(t, encoding="utf-8")
            return None, f"{msg} · {m}", len(t)
        msg = f"{msg} · {m}"
    return None, msg, None


def file_url(f: dict) -> str:
    return BASE + "/com/file/innoFD.do?" + urlencode({"brdId": f.get("brdId"), "seq": f.get("seq"), "fileSeq": f.get("fileSeq"), "fileTp": f.get("fileTp") or "A"})


# 연도는 4자리 또는 '26. 처럼 2자리(SH 공고문 일정표: '26.10.1. (목) 10:00 ~ 10.2. (금))
_D = r"[‘'’]?(20\d\d|\d\d)\s?[.\-년]\s?(\d{1,2})\s?[.\-월]\s?(\d{1,2})\s?\.?\s?일?"
_D2 = r"(?:[‘'’]?(20\d\d|\d\d)\s?[.\-년]\s?)?(\d{1,2})\s?[.\-월]\s?(\d{1,2})\s?\.?\s?일?"
_Y = lambda y: int(y) + 2000 if len(y) == 2 else int(y)


def apply_period(text: str, posted: Optional[str]) -> Optional[dict]:
    """공고문 글에서 접수 기간: '접수' 낱말 뒤 120자 안의 '2026. 10. 13.(월) ~ 10. 15.(수)' 같은 범위.
    두 날짜가 등록일 이후 120일 안이고 시작 ≤ 끝일 때만 (아니면 None — 화면 '공고문 확인')."""
    if not text:
        return None
    t = re.sub(r"\s+", " ", text.replace("\x00", " "))   # pypdf 가 낱말 사이에 \x00 을 넣는 공고문(310258) — 공백으로
    p0 = date.fromisoformat(posted) if posted else None
    r = _plain_period(t, p0)
    if r is None and feature_on("sh_schedule_table"):
        r = _arrow_table_period(t, p0)
    if r is None:
        r = _rank_rows_period(t, p0)
    return r


def _posted_ok(a: date, b: date, p0: Optional[date]) -> bool:
    """접수 기간이 등록일과 맞는지: 시작이 등록일 3일 전 ~ 120일 뒤. 게시판에 늦게 올린 공고(310976 접수 10.2~10.11, 등록 10.7)는 등록일 30일 전 시작이라도 등록일에 아직 접수 중이면 인정"""
    if not p0:
        return True
    if p0 - timedelta(days=3) <= a <= p0 + timedelta(days=120):
        return True
    return feature_on("sh_schedule_table") and p0 - timedelta(days=30) <= a and b >= p0


_STAGE_SEP = r"[▶⇨➤→►]"
_GROUP = re.compile(r"(" + _D + r"|(?:\d{1,2})\s?월\s?(?:\d{1,2})\s?일)(?:\s?\([^)]{1,3}\))?(?:\s?\d{1,2}:\d{2})?(\s?[~∼～]\s?(?:" + _D2 + r"|\d{1,2}\s?월\s?\d{1,2}\s?일)(?:\s?\([^)]{1,3}\))?(?:\s?\d{1,2}:\d{2})?)?")


def _arrow_table_period(t: str, p0: Optional[date]) -> Optional[dict]:
    """일정 표: '모집공고 ▶ 사전 주택공개 ▶ 인터넷 청약접수 ▶ …' 단계 이름 줄 뒤에 날짜가 같은 차례로 줄지어 나오는 표 (기능 sh_schedule_table, 2026-10-08 사용자 'Abc 순차로' B).
    접수 단계(청약접수·신청접수·입주신청기간 — 우편·방문·서류제출 아님)의 차례 번호와 같은 차례의 날짜 묶음을 접수 기간으로 쓴다.
    날짜 묶음 = 날짜 하나 또는 '날짜 ~ 날짜'. 그 앞 묶음들이 날짜 순서대로이고 단계 수 이상 묶음이 있을 때만 (아니면 None)."""
    for m in re.finditer(r"((?:[^▶⇨➤→►]{1,30}" + _STAGE_SEP + r"){2,}[^▶⇨➤→►\d‘'’`]{1,30})", t):
        stages = [x.strip() for x in re.split(_STAGE_SEP, m.group(1))]
        idx = next((i for i, x in enumerate(stages) if re.search(r"청약\s?접수|신청\s?접수|신청\s?기간|접수\s?기간", x) and not re.search(r"우편|방문|서류\s?제출|등기", x)), None)
        if idx is None:
            continue
        rest = t[m.end(): m.end() + 600]
        groups, pos = [], 0
        for g in _GROUP.finditer(rest):
            if g.start() - pos > 40 and groups:   # 표 밖으로 나감
                break
            groups.append(g)
            pos = g.end()
            if len(groups) > idx:
                break
        if len(groups) <= idx:
            continue
        def first_date(g):
            d = re.match(_D, g.group(1))
            if d:
                return date(_Y(d.group(1)), int(d.group(2)), int(d.group(3)))
            mm = re.match(r"(\d{1,2})\s?월\s?(\d{1,2})", g.group(1))
            return date(p0.year if p0 else date.today().year, int(mm.group(1)), int(mm.group(2)))
        try:
            starts = [first_date(g) for g in groups[: idx + 1]]
        except (ValueError, AttributeError):
            continue
        if any(b < a for a, b in zip(starts, starts[1:])):   # 차례가 날짜 순서가 아니면 표를 잘못 짝지은 것
            continue
        g = groups[idx]
        a = starts[-1]
        b = a
        if g.group(5) is not None or g.group(0).count("~") or re.search(r"[~∼～]", g.group(0)):
            tail = re.split(r"[~∼～]", g.group(0), 1)[1]
            r2 = re.search(_D, tail)
            if r2:
                b = date(_Y(r2.group(1)), int(r2.group(2)), int(r2.group(3)))
            else:
                r3 = re.search(r"(\d{1,2})\s?[.\-월]\s?(\d{1,2})", tail)
                if not r3:
                    continue
                try:
                    b = date(a.year, int(r3.group(1)), int(r3.group(2)))
                except ValueError:
                    continue
                if b < a:
                    b = date(a.year + 1, b.month, b.day)
        if a > b or (b - a).days > 60 or not _posted_ok(a, b, p0):
            continue
        q = (stages[idx] + " … " + g.group(0)).strip()
        return {"apply_start": a.isoformat(), "apply_end": b.isoformat(), "rank1": False, "quote": q[-160:], "from_table": True}
    return None


# 순위별 접수 줄: '[1순위] 26.12.09(수) 10:00~17:00 [2, 3순위] 26.12.10(목) 10:00 ~ 26.12.11(금) 17:00'(GH-65397),
# 표가 흩어져 뽑힌 '순위 1 월 ‘26.11.16.( ) (10:00~16:00) … 순위 2 화 ‘26.11.17.( ) … 1~3 순위 목 ‘26.11.19.( )'(GH-65322)
_RANK = r"(?:\[?\s?\d(?:\s?[,~∼～·]\s?\d)*\s?순위\s?\]?|순위\s?\d(?:\s?[,~∼～·]\s?\d)*)"
_TM = r"(?:\(?\d{1,2}:\d{2}(?:\s?[~∼～]\s?\d{1,2}:\d{2})?\)?)"
_RANK_ROW = re.compile(_RANK + r"\s?(?:[월화수목금토일]\s)?\s?" + _D + r"\s?(?:\([^)]{0,3}\))?\s?" + _TM + r"?"
                       r"(?:\s?[~∼～]\s?(?:" + _D2 + r")\s?(?:\([^)]{0,3}\))?\s?" + _TM + r"?)?")


def _rank_rows_period(t: str, p0: Optional[date]) -> Optional[dict]:
    """접수 낱말(청약신청·신청접수·청약접수) 뒤 900자 안에 순위 이름이 붙은 날짜 줄이 2개 이상이면, 첫 줄(1순위)부터 마지막 줄 끝 날짜까지를 접수 기간으로.
    순위 번호(마지막 숫자)가 앞 줄보다 작아지면 다음 단계 표로 보고 거기까지만.
    줄 날짜가 차례대로(앞 줄 ≤ 뒤 줄)이고 전체가 14일 안, 첫 줄 순위에 1 이 있을 때만 (아니면 None). 우편·서류 접수 낱말은 쓰지 않는다."""
    for m in re.finditer(r"청약\s?신청|신청\s?접수|청약\s?접수", t):
        if re.search(r"(?:우편|방문|서류|추가)\s?$", t[max(0, m.start() - 6): m.start()]):
            continue
        rows, last = [], 0
        for r in _RANK_ROW.finditer(t, m.end(), m.end() + 900):
            n = int(re.findall(r"\d", re.match(_RANK, r.group(0)).group(0))[-1])
            if n < last:   # 순위가 다시 1로 돌아가면 다음 단계(서류제출·발표)의 순위별 날짜 — 거기서 멈춤 (다른 눈 검토)
                break
            rows.append(r)
            last = n
        if len(rows) < 2 or "1" not in re.match(_RANK, rows[0].group(0)).group(0):
            continue
        try:
            starts = [date(_Y(r.group(1)), int(r.group(2)), int(r.group(3))) for r in rows]
            ends = []
            for r, a in zip(rows, starts):
                if r.group(6):
                    ends.append(date(_Y(r.group(4)) if r.group(4) else a.year, int(r.group(5)), int(r.group(6))))
                else:
                    ends.append(a)
        except ValueError:
            continue
        if any(b < a for a, b in zip(starts, starts[1:])) or any(e < a for a, e in zip(starts, ends)):
            continue
        a, b = starts[0], max(ends)
        if (b - a).days > 14 or not _posted_ok(a, b, p0):
            continue
        q = " … ".join(re.sub(r"\s+", " ", r.group(0)).strip() for r in rows)
        return {"apply_start": a.isoformat(), "apply_end": b.isoformat(), "rank1": False, "quote": q[-160:], "by_rank": True}
    return None


def _plain_period(t: str, p0: Optional[date]) -> Optional[dict]:
    # 접수를 뜻하는 분명한 낱말만 (맨 '접수'·'신청기간'은 일정표·동시접수·서류 접수 안내와 섞여 틀린 날짜를 잡았음 — 2026-10-06 310258·310672·310673 원문 대조)
    for m in re.finditer(r"(?:청약\s?신청\s?접수|청약\s?접수|신청\s?접수|서류\s?접수|신청서\s?접수|인터넷\s?접수|접수\s?기간)", t):
        if re.search(r"우편\s?접수|방문\s?접수", t[max(0, m.start() - 300): m.start()]) or re.search(r"(?:동시|우편|방문|이메일|추가)\s?$", t[max(0, m.start() - 6): m.start()]):
            continue   # 우편·방문 접수 안내(인터넷 청약과 기간이 다름)는 쓰지 않는다
        seg = t[m.end(): m.end() + 160]
        # 접수 낱말 바로 뒤(40자 안)에 나오는 범위만. 범위 기호(~) 바로 앞의 날짜가 시작일 — 일정표는 '공고일 접수시작 ~ 접수끝'처럼 날짜가 줄지어 있어 그 앞 날짜(공고일)를 시작으로 잡지 않게 (2026-10-06 310258·310673)
        for tl in re.finditer(r"[~∼～]", seg):
            before = list(re.finditer(_D, seg[max(0, tl.start() - 40): tl.start()]))
            r2 = re.match(r"\s?" + _D2, seg[tl.end():])
            if not before or not r2:
                continue
            r1 = before[-1]
            s1 = max(0, tl.start() - 40) + r1.start()   # 시작 날짜의 seg 안 위치
            # 표 머리(단계 이름 ▶ ⇨ ➤ 로 이어진 줄) 뒤에 날짜가 줄지어 있으면 어느 날짜가 접수인지 모른다 (310673: 공고 ▶ 사전 주택공개 ▶ 청약접수 → 9.29~9.30 은 주택공개) → 읽지 않음
            if s1 > 40 or re.search(r"[▶⇨➤→►]", seg[:s1]):
                break
            gap = seg[max(0, tl.start() - 40) + r1.end(): tl.start()]
            if re.search(r"\d{1,2}\s?[.\-월]\s?\d{1,2}", gap) or len(gap) > 25:   # 사이에 다른 날짜가 끼었거나 너무 멀면 아님
                continue
            y1, m1, d1 = _Y(r1.group(1)), int(r1.group(2)), int(r1.group(3))
            y2 = _Y(r2.group(1)) if r2.group(1) else y1
            m2, d2 = int(r2.group(2)), int(r2.group(3))
            try:
                a, b = date(y1, m1, d1), date(y2, m2, d2)
            except ValueError:
                continue
            if b < a and not r2.group(1):
                try:
                    b = date(y1 + 1, m2, d2)
                except ValueError:
                    continue
            if a > b or (b - a).days > 60:
                continue
            if not _posted_ok(a, b, p0):
                continue
            q = (t[m.start(): m.end()] + seg[: tl.end() + r2.end()]).strip()
            return {"apply_start": a.isoformat(), "apply_end": b.isoformat(), "rank1": bool(re.search(r"1\s?순위", q)), "quote": q[-160:]}
    return None


def terms_note(rec: dict) -> str:
    T = rec.get("terms")
    if not T:
        return ""
    return f" · 자격 {'·'.join(g['key'] for g in T['groups'])}" + (f" · [검증] 자격 읽기 문제: {'; '.join(T['issues'])}" if T.get("issues") else "")


def golden_check(notices: list[dict]) -> list[str]:
    """정답 데이터(tests/golden/sh_rental.json terms)와 이번에 읽은 자격이 다르면 [검증·정답 불일치]"""
    gp = ROOT / "tests" / "golden" / "sh_rental.json"
    if not gp.exists():
        return []
    strip = lambda T: {**{k: v for k, v in T.items() if k not in ("quote", "issues")}, "groups": [{k: v for k, v in g.items() if k != "name"} for g in T["groups"]]}
    by = {n["id"]: n for n in notices}
    out = []
    for g in json.loads(gp.read_text(encoding="utf-8"))["notices"]:
        N = by.get("SH-" + g["seq"])
        if N is None or "terms" not in g:
            continue
        if not N.get("terms") or strip(N["terms"]) != strip(g["terms"]):
            out.append(f"[검증·정답 불일치] SH-{g['seq']} 신청자격이 정답 데이터와 다름")
    return out


def notice_record(row: dict, files: list[dict], text: Optional[str]) -> dict:
    title = row["title"]
    f = pick_pdf(files)
    per = apply_period(text or "", row.get("date"))
    kind = kind_of(title)
    terms = parse_sh_terms(text or "", kind)   # 2단계(기능 sh_judge): 신혼·신생아 매입임대·청년 매입임대만 신청자격을 읽는다
    return {
        "id": "SH-" + row["seq"],
        "org": "SH",
        "name": title,
        "type": kind,
        "youth": bool(re.search(r"청년|대학생", title)),
        "judge_type": terms is not None,   # 자격을 읽은 종류만 판정 (화면은 스위치 sh_judge 가 꺼져 있으면 모두 '판정 미지원')
        "region": "서울특별시",
        "posted": row.get("date"),
        "close": per["apply_end"] if per else ((jeonse_schedule(text or "", row.get("date")) or [{}])[-1].get("apply_end") if kind == "장기전세" else None),
        "status": None,
        "url": VIEW_PUBLIC.format(seq=row["seq"]),
        "url_mobile": BRD + f"view.do?multi_itm_seq=2&seq={row['seq']}",
        "schedule": [{"complex": None, "apply_start": per["apply_start"], "apply_end": per["apply_end"], "docs_target": None, "winner": None, "rank1": per.get("rank1", False), "quote": per["quote"]}] if per
        else [{"complex": None, "apply_start": r["apply_start"], "apply_end": r["apply_end"], "docs_target": None, "winner": None, "rank1": r["rank"] == "1순위", "quote": r["rank"] + " 접수기간"}
              for r in (jeonse_schedule(text or "", row.get("date")) if kind == "장기전세" else [])],   # 기능 sh_jeonse: 장기전세 순위별 일정표
        "complexes": [], "units": [], "rents": [], "terms": terms,
        "files": [{"kind": "PDF 공고문" if f2 is f else "첨부", "name": f2.get("oriFileNm"), "url": file_url(f2)} for f2 in files],
        "notice_pdf": file_url(f) if f else None,
        "notice_text": len(text) if text else None,
        "office": {"place": None, "tel": None},
    }


def ai_note(rec: dict, text: Optional[str], log: list) -> None:
    """기능 ai_read_sh: 규칙이 자격을 못 읽은 공고에 세션이 읽어 둔 답(검사 통과한 값만)을 참고 내용으로 붙인다 — 판정(terms)은 건드리지 않는다. 수집은 AI 를 부르지 않는다."""
    if not feature_on("ai_read_sh") or (rec.get("close") and rec["close"] < datetime.now(KST).date().isoformat()):   # 접수가 끝난 공고는 읽지 않는다
        return
    try:
        from app import ai_read
        hints, lines = ai_read.sh_fill(rec["id"][3:], rec.get("terms"), rec["type"], text, rec.get("name") or "")
        log += lines
        if hints:
            rec["notice_ai"] = hints
    except Exception as e:   # 참고 내용 때문에 수집이 멈추지 않게
        log.append(f"[공고문·AI 읽기] {rec.get('id')} 실패 {e.__class__.__name__}: {str(e)[:100]}")


def main() -> int:
    now = datetime.now(KST)
    since = (now - timedelta(days=LOOKBACK_DAYS)).date().isoformat()
    log = [f"SH 임대 수집 {now:%Y-%m-%d %H:%M}"]
    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    prev = {}
    try:
        prev = {n["id"]: n for n in json.loads(OUT.read_text(encoding="utf-8")).get("notices", [])}
    except Exception:
        pass
    rows: list[dict] = []
    with httpx.Client(timeout=40, follow_redirects=True, headers=UA) as c:
        for page in range(1, MAX_PAGES + 1):
            try:
                r = c.post(BRD + "list.do", data={"multi_itm_seq": "2", "page": str(page)}) if page > 1 else c.get(BRD + "list.do?multi_itm_seq=2")
                rr = rows_from(r.text)
                log.append(f"[목록] {page}쪽 HTTP {r.status_code} · {len(rr)}줄" + (f" · {rr[-1]['date']}" if rr else ""))
            except Exception as e:
                log.append(f"[목록] {page}쪽 실패 {e.__class__.__name__}")
                break
            new = [x for x in rr if x["seq"] not in {y["seq"] for y in rows}]
            if not new:
                break
            rows += new
            if all((x["date"] or "9999") < since for x in new):
                break
            time.sleep(0.5)
        want = [x for x in rows if (x["date"] or "") >= since and WANT.search(x["title"]) and not SKIP.search(x["title"])]
        log.append(f"[목록] 전체 {len(rows)}줄 · {since} 이후 입주자 모집공고 {len(want)}건")
        notices = []
        for x in want:
            nid = "SH-" + x["seq"]
            tp = TEXT_DIR / f"{x['seq']}.txt"
            try:
                from app.notice_pdf import pages_path, save_pages
                if nid in prev and tp.exists():   # 예전에 읽은 공고: 글은 다시 받지 않음(첨부 목록만 그대로)
                    files = [{"oriFileNm": f["name"], **dict(re.findall(r"(brdId|seq|fileSeq|fileTp)=([^&]+)", f["url"]))} for f in prev[nid].get("files", [])]
                    if not pages_path(tp).exists() and (pf := pick_pdf(files)):   # 쪽 경계가 없는 예전 공고: PDF 를 한 번 더 받아 쪽 경계만 만든다. 실패해도 공고는 그대로 (2026-12-02)
                        try:
                            c.post(BASE + "/com/file/existFile.do", data={"brdId": pf["brdId"], "seq": pf["seq"], "fileSeq": pf["fileSeq"], "fileTp": pf.get("fileTp") or "A"}, headers={"X-Requested-With": "XMLHttpRequest"})
                            pp = c.get(file_url(pf))
                            if pp.status_code == 200 and pp.content[:4] == b"%PDF":
                                from app.lh_rental import pdf_to_text
                                log.append(f"[쪽 경계] {nid} {'만듦' if save_pages(tp, pdf_to_text(pp.content)[0]) else '저장된 글과 달라 비워 둠'}")
                        except Exception as e:
                            log.append(f"[쪽 경계] {nid} 받기 실패 {e.__class__.__name__}")
                    rec = notice_record(x, files, tp.read_text(encoding="utf-8"))
                    rec["files"], rec["notice_pdf"] = prev[nid].get("files", []), prev[nid].get("notice_pdf")
                    ai_note(rec, tp.read_text(encoding="utf-8"), log)
                    notices.append(rec)
                    log.append(f"[공고] {nid} {x['title'][:40]} · 이전 글 · 접수 {rec['schedule'][0]['apply_start'] + '~' + rec['schedule'][0]['apply_end'] if rec['schedule'] else '못 읽음'}{terms_note(rec)}")
                    continue
                v = c.get(BRD + f"view.do?multi_itm_seq=2&seq={x['seq']}")
                files = downlist(v.text)
                f = pick_pdf(files)
                text, msg = None, "공고문 PDF 없음"
                if f:
                    try:
                        c.post(BASE + "/com/file/existFile.do", data={"brdId": f["brdId"], "seq": f["seq"], "fileSeq": f["fileSeq"], "fileTp": f.get("fileTp") or "A"}, headers={"X-Requested-With": "XMLHttpRequest"})
                        p = c.get(file_url(f))
                        if p.status_code == 200 and p.content[:4] == b"%PDF":
                            from app.lh_rental import pdf_to_text
                            text, msg = pdf_to_text(p.content)
                        else:
                            msg = f"PDF 아님(HTTP {p.status_code}, {len(p.content)}바이트)"
                    except Exception as e:
                        msg = f"받기 실패 {e.__class__.__name__}"
                elif (h := pick_hwpx(files)):   # PDF 없이 한글 HWPX 공고문만 있는 공고 (app/hwpx_text.py)
                    try:
                        c.post(BASE + "/com/file/existFile.do", data={"brdId": h["brdId"], "seq": h["seq"], "fileSeq": h["fileSeq"], "fileTp": h.get("fileTp") or "A"}, headers={"X-Requested-With": "XMLHttpRequest"})
                        p = c.get(file_url(h))
                        from app.hwpx_text import hwpx_to_text
                        text, msg = hwpx_to_text(p.content) if p.status_code == 200 else (None, f"HWPX 받기 HTTP {p.status_code}")
                    except Exception as e:
                        msg = f"HWPX 받기 실패 {e.__class__.__name__}"
                ocr_n = None
                if not text and feature_on("notice_alt"):   # 기능 notice_alt (2026-12-22): PDF 글이 없으면 옛 .hwp → 그림 PDF 글자 인식(참고용) 순서로
                    text, msg, ocr_n = alt_text(c, files, f, x["seq"], msg)
                if text and not tp.exists():
                    tp.write_text(text, encoding="utf-8")
                if f and text and tp.exists():
                    save_pages(tp, text)   # 쪽 경계 — 저장된 글과 같을 때만 적는다 (2026-12-02)
                rec = notice_record(x, files, text)
                if not text and feature_on("notice_alt"):
                    rec["notice_miss"] = msg      # 화면 '공고문 미수집' 사유
                    if ocr_n:
                        rec["notice_ocr"] = ocr_n
                        if feature_on("ocr_period"):   # 글자 인식본의 신청기간 — 화면에 '글자 인식 · 확인 필요'로만 (요일 검산을 통과한 한 가지일 때만)
                            from app.notice_alt import ocr_period
                            op_ = TEXT_DIR / "ocr" / f"{x["seq"]}.txt"
                            if op_.exists() and (pr_ := ocr_period(op_.read_text(encoding="utf-8"))):
                                rec["ocr_period"] = pr_   # 글자 인식본 글자 수 (evidence/sh/ocr/<번호>.txt — 판정에 안 씀)
                    log.append(f"[공고문] {nid} 본문 미수집: {msg}")
                ai_note(rec, text, log)
                notices.append(rec)
                log.append(f"[공고] {nid} {x['title'][:40]} · {rec['type']} · 첨부 {len(files)} · {msg} · 접수 {rec['schedule'][0]['apply_start'] + '~' + rec['schedule'][0]['apply_end'] if rec['schedule'] else '못 읽음'}{terms_note(rec)}")
                time.sleep(0.5)
            except Exception as e:   # 한 공고가 실패해도 계속
                log.append(f"[공고] {nid} 실패 {e.__class__.__name__}: {str(e)[:120]}")
    if not notices and prev:
        log.append("[경고] SH 공고를 0건 읽음 — 지난 결과를 그대로 둠")
        LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
        print("\n".join(log))
        return 0
    gm = golden_check(notices)
    log += gm or [f"[검증] 신청자격 정답 데이터 대조 일치 (자격 읽은 공고 {sum(1 for n in notices if n.get('terms'))}건)"]
    out = {"updated": now.strftime("%Y-%m-%d %H:%M"), "source": "SH 인터넷청약시스템 공고 및 공지 > 주택임대 (서울주택도시개발공사)", "count": len(notices), "notices": notices}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
