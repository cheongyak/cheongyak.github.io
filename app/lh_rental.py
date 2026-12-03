"""LH 임대 공고 수집 (2026-10-05 사용자 'LH 임대 목록 + 자격 판정, 지금 청약 판정에는 영향 없게').

기존 청약 수집(pipeline)과 완전히 따로 돈다 — 결과는 docs/lh-rental.json 한 파일, 공고문 글은 evidence/lh/<공고ID>.txt.
이 파일이 실패해도 docs/listings.json·판정에는 아무 영향이 없다. 화면은 스위치 `lh_rental` 이 켜질 때만 이 파일을 읽는다.

원천 (공공데이터포털, 인증키 DATA_GO_KR_KEY — 코드·기록에 적지 않음):
 - 목록  B552555/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1          (UPP_AIS_TP_CD=06 임대주택)
 - 상세  B552555/lhLeaseNoticeDtlInfo1/getLeaseNoticeDtlInfo1   (단지별 일정·주소·세대수·첨부 공고문)
 - 공급  B552555/lhLeaseNoticeSplInfo1/getLeaseNoticeSplInfo1   (주택형·전용면적·세대수·보증금·월임대료)
필드 이름은 evidence/qa/lh/ 의 실제 응답(2026-10-05 lh-probe)에서 확인한 것만 쓴다.
실행: python -m app.lh_rental (Actions 'LH 임대 수집' lh-rental.yml)"""
from __future__ import annotations

import json
from urllib.parse import quote
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "lh-rental.json"
TEXT_DIR = ROOT / "evidence" / "lh"
LOG = ROOT / "evidence" / "qa" / "lh-rental-log.txt"
KST = timezone(timedelta(hours=9))
API = "https://apis.data.go.kr/B552555"
LIST = f"{API}/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1"
DTL = f"{API}/lhLeaseNoticeDtlInfo1/getLeaseNoticeDtlInfo1"
SPL = f"{API}/lhLeaseNoticeSplInfo1/getLeaseNoticeSplInfo1"
# 자격 판정을 만들 유형 (공공주택 특별법 시행규칙 별표 3·4·5·5의2). 그 밖의 임대(공공임대 분양전환·전세임대 등)는 목록만.
JUDGE_TYPES = ("행복주택", "국민임대", "영구임대", "통합공공임대", "공공임대")   # 공공임대(50년·10년 분양전환 예비입주자)는 2026-10-05 추가
SKIP_TYPES = ("가정어린이집", "상가", "토지", "주거복지동")
# 개인이 신청하는 공고가 아닌 것 — 기관·기업을 모집하는 공고(2026-10-22 '기장군 중소기업 근로자 공공임대주택 기관공급 사업 대상기업 모집계획').
# 근로자 개인은 선정된 기업을 통해 따로 신청하므로 목록에 싣지 않고 기록([목록·제외])만 남긴다.
# 2026-11-05 '파주시 중소기업체 기관공급(행복주택)' — 공고문(evidence/lh/2015122300021004.txt 6~24줄): 신청자격·접수·선정은 모두 파주시 기준, 기업체가 파주시 기업지원과에 이메일로 신청.
ORG_TARGET = re.compile(r"기관\s?공급[^()]{0,30}?(?:대상\s?기업|참여\s?기업|기업\s?모집|기관\s?모집)|대상\s?기업\s?모집|기업체?\s?기관\s?공급")


def org_target(name: str) -> bool:
    """기관·기업 대상 모집 공고인지 (제목으로). 개인 대상 '기관추천'·'기업 근로자' 공고는 제외하지 않는다."""
    return bool(ORG_TARGET.search(name or ""))
LOOKBACK_DAYS = 90
UA = {"User-Agent": "Mozilla/5.0 (cheongyak-bot; +https://github.com/cheongyak/cheongyak.github.io)"}


def _ds(j, name: str) -> list[dict]:
    """응답은 [{dsSch:[...]}, {dsList:[...]}, ...] 또는 dict. 이름이 name 인 목록을 모아 돌려준다."""
    out: list[dict] = []
    for part in (j if isinstance(j, list) else [j]):
        if isinstance(part, dict) and isinstance(part.get(name), list):
            out += [x for x in part[name] if isinstance(x, dict)]
    return out


def _d(s: Optional[str]) -> Optional[str]:
    """'2026.10.13' · '20261013' → '2026-10-13'"""
    if not s:
        return None
    m = re.match(r"(\d{4})\.?(\d{2})\.?(\d{2})", str(s).strip())
    return f"{m[1]}-{m[2]}-{m[3]}" if m else None


def _num(s) -> Optional[float]:
    try:
        return float(str(s).replace(",", ""))
    except Exception:
        return None


def _int(s) -> Optional[int]:
    v = _num(s)
    return int(v) if v is not None else None


SUMMARY_NAME = re.compile(r"요약|팸플릿|리플릿|안내문")


def pick_notice_pdf(files: list) -> Optional[str]:
    """'공고문(PDF)' 첨부 중 본 공고문을 고른다. 요약본이 같이 붙은 공고는 요약본을 건너뛴다
    (2026-12-04 고흥도양 고령자복지주택 2015122300021116 — 첫 첨부 '…_공고문요약_최종.pdf' 를 받아 소득·자산 기준이 없는 안내문만 읽음,
    본 공고문 '…_최초_입주자_모집공고(안)(2026.12.03.공고)_최종.pdf' 는 두 번째 첨부). 본문 후보가 없으면 예전처럼 첫 번째."""
    c = [f for f in files if f.get("kind") and "PDF" in f["kind"].upper() and "공고" in f["kind"]]
    full = [f for f in c if not SUMMARY_NAME.search(f.get("name") or "")]
    f = (full or c or [None])[0]
    return f["url"] if f else None


def notice_record(row: dict, dtl, spl) -> dict:
    """목록 한 줄 + 상세 + 공급 응답 → 화면용 공고 한 건. API 에 없는 값은 만들지 않는다(None)."""
    sched = []
    for s in _ds(dtl, "dsSplScdl"):
        st_, en_ = _d(s.get("SBSC_ACP_ST_DT")), _d(s.get("SBSC_ACP_CLSG_DT"))
        if not st_ and not en_:   # 접수일 칸이 비고 접수 일시만 글로 온 공고(2026-10-22 대구 10년 공공임대 '2026.10.27 10:00 ~ 2026.10.29 17:00')
            mt = re.fullmatch(r"\s*(\d{4}\.\d{2}\.\d{2})[^~]{0,12}~\s*(\d{4}\.\d{2}\.\d{2})[^~]{0,12}", s.get("ACP_DTTM") or "")
            if mt:
                st_, en_ = _d(mt.group(1)), _d(mt.group(2))
        sched.append({
            "complex": s.get("SBD_LGO_NM") or None,
            "apply_start": st_, "apply_end": en_,
            "apply_time": s.get("ACP_DTTM") or None,
            "docs_target": _d(s.get("PPR_SBM_OPE_ANC_DT")),
            "docs_start": _d(s.get("PPR_ACP_ST_DT")), "docs_end": _d(s.get("PPR_ACP_CLSG_DT")),
            "winner": _d(s.get("PZWR_ANC_DT")),
            "contract_start": _d(s.get("CTRT_ST_DT")), "contract_end": _d(s.get("CTRT_ED_DT")),
        })
    complexes = [{
        "name": c.get("LCC_NT_NM") or None,
        "address": " ".join(x for x in (c.get("LGDN_ADR"), c.get("LGDN_DTL_ADR")) if x) or None,
        "households": _int(c.get("HSH_CNT")),
        "area": c.get("DDO_AR") or None,
        "move_in": c.get("MVIN_XPC_YM") or None,
        "heating": c.get("HTN_FMLA_DESC") or None,
    } for c in _ds(dtl, "dsSbd")]
    units = []
    for u in _ds(spl, "dsList01"):
        dep, rent = u.get("LS_GMY"), u.get("RFE")
        units.append({
            "complex": u.get("SBD_LGO_NM") or None,
            "type": u.get("HTY_NNA") or None,
            "area": _num(u.get("DDO_AR")), "supply_area": _num(u.get("SPL_AR")),
            "households": _int(u.get("HSH_CNT")), "now_households": _int(u.get("NOW_HSH_CNT")),
            "deposit": _int(dep), "rent": _int(rent),            # 원. '공고문 참조'면 None
            "money_note": None if _int(dep) is not None and _int(rent) is not None else (dep if _int(dep) is None else rent),
        })
    files = [{"kind": f.get("SL_PAN_AHFL_DS_CD_NM") or None, "name": f.get("CMN_AHFL_NM") or None, "url": f.get("AHFL_URL") or None}
             for f in _ds(dtl, "dsAhflInfo") if f.get("AHFL_URL", "").startswith("http")]
    etc = next((e.get("ETC_CTS") for e in _ds(dtl, "dsEtcInfo") if e.get("ETC_CTS")), None)
    office = next(({"place": " ".join(x for x in (o.get("CTRT_PLC_ADR"), o.get("CTRT_PLC_DTL_ADR")) if x) or None,
                    "tel": o.get("SIL_OFC_TLNO") or None} for o in _ds(dtl, "dsCtrtPlc")), None)
    return {
        "id": row.get("PAN_ID"),
        "name": row.get("PAN_NM"),
        "type": row.get("AIS_TP_CD_NM"),
        "type_code": row.get("AIS_TP_CD"),
        "judge_type": row.get("AIS_TP_CD_NM") in JUDGE_TYPES,
        "region": row.get("CNP_CD_NM"),
        "posted": _d(row.get("PAN_NT_ST_DT")),
        "close": _d(row.get("CLSG_DT")),
        "status": row.get("PAN_SS"),
        "url": row.get("DTL_URL"),
        "url_mobile": row.get("DTL_URL_MOB"),
        "schedule": sched,
        "complexes": complexes,
        "units": units,
        "files": files,
        "etc": (etc or "")[:4000] or None,
        "office": office,
        "notice_pdf": pick_notice_pdf(files),
        "notice_text": None,      # evidence/lh/<id>.txt 를 읽었으면 글자 수
        "rents": [],              # app/lh_terms.parse_lh_rents — 공고문 임대조건 표 (보증금 계 = 계약금 + 잔금 검사 통과한 줄만)
        "terms": None,            # app/lh_terms.parse_lh_terms — 계층별 무주택·소득·자산·자동차 기준
        "api": {k: row.get(k) for k in ("CCR_CNNT_SYS_DS_CD", "SPL_INF_TP_CD", "UPP_AIS_TP_CD", "AIS_TP_CD")},
    }


def feature_on(name: str) -> bool:
    """기능 스위치 (docs/config.json features, 적혀 있지 않으면 켜짐). pipeline 을 불러오지 않으려고 따로 읽는다."""
    try:
        return bool(json.loads((ROOT / "docs" / "config.json").read_text(encoding="utf-8")).get("features", {}).get(name, True))
    except Exception:
        return True


# 여러 도구로 읽은 공고문 글 (기능 lh_pdf_multi). 첫 도구(pypdf) 글은 evidence/lh/<id>.txt 그대로, 나머지는 도구별 폴더.
#  pdfium/<id>.txt  — pypdfium2 (일반분양 pdf_dual_read 와 같은 두 번째 도구)
#  plumber/<id>.txt · plumber/<id>.tables.json — pdfplumber 글과 칸 단위 표
# 한 번 저장하면 다시 쓰지 않는다. 그 도구가 못 읽었으면 빈 파일(다음 실행에 다시 받지 않게) — 길이 500자 미만은 '못 읽음'으로 본다.
ALT_DIRS = {"pdfium": TEXT_DIR / "pdfium", "plumber": TEXT_DIR / "plumber"}


def alt_paths(nid: str) -> dict:
    return {"pdfium": ALT_DIRS["pdfium"] / f"{nid}.txt", "plumber": ALT_DIRS["plumber"] / f"{nid}.txt", "tables": ALT_DIRS["plumber"] / f"{nid}.tables.json"}


def save_alt_texts(nid: str, data: bytes) -> str:
    """두 번째·세 번째 도구로 읽어 저장 → 기록용 문장"""
    from app.notice_pdf import pdf_text_alt, pdf_text_plumber
    P = alt_paths(nid)
    for d in ALT_DIRS.values():
        d.mkdir(parents=True, exist_ok=True)
    out = []
    if not P["pdfium"].exists():
        t = pdf_text_alt(data) or ""
        P["pdfium"].write_text(t if len(t) >= 500 else "", encoding="utf-8")
        out.append(f"pdfium {len(t)}자" if len(t) >= 500 else "pdfium 못 읽음")
    if not P["plumber"].exists():
        r = pdf_text_plumber(data) or {}
        t = r.get("text") or ""
        P["plumber"].write_text(t if len(t) >= 500 else "", encoding="utf-8")
        P["tables"].write_text(json.dumps(r.get("tables") or [], ensure_ascii=False) + "\n", encoding="utf-8")
        out.append(f"pdfplumber {len(t)}자·표 {len(r.get('tables') or [])}개" if len(t) >= 500 else "pdfplumber 못 읽음")
    return ", ".join(out)


def _body_hint(b: bytes) -> str:
    """파일 대신 짧은 HTML 이 오면 그 글(안내 문구)을 기록에 남긴다 (11-07 정정공고 0000061206 '263바이트 text/html')."""
    if not b or len(b) > 2000 or b[:4] in (b"%PDF", b"PK\x03\x04"):
        return ""
    t = re.sub(r"\s+", " ", b.decode("utf-8", "replace")).strip()
    return f" 내용: {t[:200]}" if t else ""


def fetch_pdf(http: httpx.Client, url: str, referer: Optional[str]) -> tuple[Optional[bytes], str]:
    try:
        r = http.get(url, headers={**UA, **({"Referer": referer} if referer else {})})
    except Exception as e:
        return None, f"받기 실패 {e.__class__.__name__}"
    if r.status_code != 200 or r.content[:4] != b"%PDF":
        return None, f"PDF 아님(HTTP {r.status_code}, {len(r.content)}바이트, {r.headers.get('content-type', '')}){_body_hint(r.content)}"
    return r.content, "받음"


def fetch_pdf_text(http: httpx.Client, url: str, referer: Optional[str]) -> tuple[Optional[str], str]:
    """LH 첨부 PDF → 글 (첫 도구 pypdf). 실패해도 예외를 밖으로 내지 않는다."""
    data, m = fetch_pdf(http, url, referer)
    return pdf_to_text(data) if data is not None else (None, m)


def pdf_to_text(data: bytes) -> tuple[Optional[str], str]:
    """기존 notice_pdf 의 읽기 도구(pypdf)를 그대로 쓴다."""
    from app.notice_pdf import pdf_text
    try:
        t = pdf_text(data)
    except Exception as e:
        return None, f"PDF 해석 실패 {e.__class__.__name__}"
    if len(t) < 500:
        return None, f"글자를 못 읽는 PDF({len(t)}자)"
    return t, f"PDF 읽음 {len(t)}자"


def hwpx_notice_text(http: httpx.Client, rec: dict) -> tuple[Optional[str], str]:
    """공고문 PDF 를 못 읽을 때(글자 없는 그림 PDF·PDF 없음) 같은 공고의 공고문 .hwpx 로 읽는다 (2026-10-29 광주두암4 2015122300020967 —
    PDF 가 그림(33자)이라 신청자격을 못 읽음, 같은 공고에 '공고문(hwp)' .hwpx 첨부가 있음). LH 주거복지(app/lh_welfare.read_notice)와 같은 방식"""
    h = next((f for f in rec.get("files") or [] if (f.get("name") or "").lower().endswith(".hwpx") and "공고문" in (f.get("kind") or "")), None)
    if not h or not h.get("url"):
        return None, "공고문 HWPX 첨부 없음"
    try:
        r = http.get(h["url"], headers={**UA, **({"Referer": rec["url"]} if rec.get("url") else {})})
    except Exception as e:
        return None, f"HWPX 받기 실패 {e.__class__.__name__}"
    if r.status_code != 200 or r.content[:2] != b"PK":
        return None, f"HWPX 아님(HTTP {r.status_code}, {len(r.content)}바이트){_body_hint(r.content)}"
    from app.hwpx_text import hwpx_to_text
    t, m = hwpx_to_text(r.content)
    return (t, m) if t else (None, m)


def main() -> int:
    key = os.environ.get("DATA_GO_KR_KEY", "").strip()
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    log = [f"LH 임대 수집 {now:%Y-%m-%d %H:%M}"]
    if not key:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text("\n".join(log + ["DATA_GO_KR_KEY 없음 — 건너뜀"]) + "\n", encoding="utf-8")
        return 0
    scrub = lambda s: s.replace(key, "***").replace(quote(key, safe=""), "***")   # 인코딩된 키도 가림
    http = httpx.Client(timeout=httpx.Timeout(40, connect=10), follow_redirects=True, headers=UA)

    def api(url, **params):
        last = ""
        for attempt in range(3):
            try:
                r = http.get(url, params={"serviceKey": key, **params})
                return r.status_code, json.loads(r.text)
            except Exception as e:
                last = scrub(f"{e.__class__.__name__}")
                time.sleep(2 + attempt * 3)
        return 0, {"error": last}

    rows: list[dict] = []
    for page in range(1, 11):
        st, j = api(LIST, PG_SZ=100, PAGE=page, UPP_AIS_TP_CD="06",
                    PAN_ST_DT=(now - timedelta(days=LOOKBACK_DAYS)).strftime("%Y%m%d"), PAN_ED_DT=now.strftime("%Y%m%d"))
        got = [x for part in (j if isinstance(j, list) else [j]) if isinstance(part, dict)
               for k, v in part.items() if isinstance(v, list) and k != "dsSch" and not k.endswith("Nm") for x in v if isinstance(x, dict) and x.get("PAN_ID")]
        log.append(f"[목록] {page}쪽 HTTP {st} · {len(got)}건")
        if not got and page == 1:   # 0건일 때 응답 앞부분(인증키 가림) — 'LH 목록 API 0건' 원인을 Actions 기록에서 보려고 (2026-11-07 아침 5번 실패)
            log.append("[목록] 응답 앞부분: " + scrub(json.dumps(j, ensure_ascii=False))[:400])
        rows += got
        if len(got) < 100:
            break
    if not rows:
        log.append("[경고] 목록이 비어 있음 — 이전 파일을 그대로 둠")
        LOG.parent.mkdir(parents=True, exist_ok=True)
        LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
        print("\n".join(log))   # 실패하면 기록 파일이 올라가지 않아 Actions 화면에 남긴다
        return 1

    # 지금 신청할 수 있거나 곧 열리는 공고만 (마감일이 오늘 이후). 같은 공고가 정정되면 PAN_ID 가 같다.
    seen, open_rows = set(), []
    for r in rows:
        if not r.get("PAN_ID") or r["PAN_ID"] in seen:
            continue
        if any(s in (r.get("AIS_TP_CD_NM") or "") for s in SKIP_TYPES):
            continue
        if org_target(r.get("PAN_NM") or ""):
            log.append(f"[목록·제외] 기관·기업 대상 공고(개인 신청 아님) {r['PAN_ID']} {(r.get('PAN_NM') or '')[:60]}")
            continue
        close = _d(r.get("CLSG_DT"))
        if r.get("PAN_SS") == "접수마감" or (close and close < today):
            continue
        seen.add(r["PAN_ID"])
        open_rows.append(r)
    log.append(f"[목록] 전체 {len(rows)}건 · 지금 공고 {len(open_rows)}건")

    TEXT_DIR.mkdir(parents=True, exist_ok=True)
    notices = []
    ai_budget = None
    if feature_on("ai_read"):
        from app import ai_read as _ai
        ai_budget = _ai.Budget()
    for r in open_rows:
        p = {k: r.get(k) for k in ("PAN_ID", "CCR_CNNT_SYS_DS_CD", "SPL_INF_TP_CD", "UPP_AIS_TP_CD", "AIS_TP_CD")}
        st1, dtl = api(DTL, **p)
        st2, spl = api(SPL, **p)
        rec = notice_record(r, dtl, spl)
        msg = f"상세 {st1}/공급 {st2}"
        txt_path = TEXT_DIR / f"{rec['id']}.txt"
        multi = feature_on("lh_pdf_multi")
        need_alt = multi and rec["notice_pdf"] and not all(p.exists() for k, p in alt_paths(rec["id"]).items() if k != "tables")
        if txt_path.exists():
            rec["notice_text"] = len(txt_path.read_text(encoding="utf-8"))
            msg += " · 공고문 저장본"
            if need_alt:   # 예전에 첫 도구로만 읽은 공고문 — 한 번 더 받아 다른 도구 글을 만든다
                data, m = fetch_pdf(http, rec["notice_pdf"], rec["url"])
                msg += " · 다른 읽기 도구 " + (save_alt_texts(rec["id"], data) if data else m)
        elif rec["notice_pdf"]:
            data, m = fetch_pdf(http, rec["notice_pdf"], rec["url"])
            t, m = pdf_to_text(data) if data else (None, m)
            msg += f" · 공고문 {m}"
            if t:
                txt_path.write_text(t, encoding="utf-8")
                from app.notice_pdf import save_pages
                save_pages(txt_path, t)   # 쪽 경계 (2026-12-02)
                rec["notice_text"] = len(t)
                if need_alt:
                    msg += " · 다른 읽기 도구 " + save_alt_texts(rec["id"], data)
            else:   # 그림 PDF 등 → 같은 공고문의 .hwpx (2026-10-29)
                t, m = hwpx_notice_text(http, rec)
                msg += f" · {m}"
                if t:
                    txt_path.write_text(t, encoding="utf-8")
                    rec["notice_text"] = len(t)
        else:
            t, m = hwpx_notice_text(http, rec)
            msg += " · 공고문 PDF 첨부 없음(" + ", ".join(f["kind"] or "?" for f in rec["files"][:4]) + ") · " + m
            if t:
                txt_path.write_text(t, encoding="utf-8")
                rec["notice_text"] = len(t)
        merged = None
        if multi and txt_path.exists():   # 세 도구 글을 같은 규칙으로 읽고 합친다 (app/lh_pdf_merge, 기능 lh_pdf_multi)
            try:
                from app.lh_pdf_merge import read_all
                P = alt_paths(rec["id"])
                texts = {"pypdf": txt_path.read_text(encoding="utf-8")}
                for k in ("pdfium", "plumber"):
                    if P[k].exists():
                        texts[k] = P[k].read_text(encoding="utf-8")
                tables = json.loads(P["tables"].read_text(encoding="utf-8")) if P["tables"].exists() else []
                merged = read_all(texts, rec["type"], rec["name"] or "", rec["region"], [u["type"] for u in rec["units"]], bool(rec["judge_type"]), tables,
                                  loose=feature_on("loose_read"))
                rec["read"] = {"tools": merged["tools"], "conflicts": merged["conflicts"]}
                if merged.get("loose"):   # 기능 loose_read: 띄어쓰기만 다른 문장으로 채운 칸 — 아침 자동 고치기가 원문과 맞춰 보고 규칙·정답 데이터에 넣는다
                    rec["read"]["loose"] = merged["loose"]
                    log.append(f"[공고문·느슨 읽기] {rec['id']} 띄어쓰기를 무시하고 읽어 채운 칸: {', '.join(merged['loose'])}")
                for n_ in merged["notes"]:
                    log.append(f"[공고문·보완] {rec['id']} {n_}")
                for c_ in merged["conflicts"]:
                    log.append(f"[공고문·불일치] {rec['id']} {c_} — 원문을 사람이 확인해야 해요(화면은 공고문 확인)")
            except Exception as e:
                merged = None
                msg += f" · 여러 도구 합치기 실패 {e.__class__.__name__}"
        if rec["judge_type"] and txt_path.exists():
            try:
                from app.lh_terms import parse_lh_terms
                rec["terms"] = merged["terms"] if merged and merged["terms"] else parse_lh_terms(txt_path.read_text(encoding="utf-8"), rec["type"], rec["name"] or "", rec["region"])
                g = rec["terms"]["groups"]
                from app.lh_terms import URBAN_2025
                tb = rec["terms"].get("income_table_100") or {}
                if rec["terms"].get("income_basis") == "도시근로자 월평균소득":
                    diff = [f"{k}인 공고문 {v:,} ≠ 앱 {URBAN_2025.get(int(k), 0):,}" for k, v in tb.items() if URBAN_2025.get(int(k)) != v]
                    if diff:
                        log.append(f"[검증·공고문 불일치] {rec['id']} 소득 100% 금액: " + ", ".join(diff))
                if rec["terms"].get("income_basis") == "기준 중위소득":   # 2026 기준 중위소득 고시와 같은지 (숫자가 붙어 칸이 밀리면 여기서 걸린다)
                    from app.lh_terms import MEDIAN_2026, MEDIAN_ADD_2026
                    diff = [f"{k}인 읽은 값 {v:,} ≠ 2026 기준 중위소득 {MEDIAN_2026.get(int(k), 0):,}" for k, v in tb.items() if MEDIAN_2026.get(int(k)) != v]
                    if not tb:
                        diff.append("기준 중위소득 표를 읽지 못함")
                    ap = rec["terms"].get("income_add_per")
                    if ap is not None and ap != MEDIAN_ADD_2026:
                        diff.append(f"8인 초과 1인당 {ap:,} ≠ {MEDIAN_ADD_2026:,}")
                    if diff:
                        log.append(f"[검증·공고문 불일치] {rec['id']} 기준 중위소득 100%: " + ", ".join(diff))
                msg += f" · 자격 계층 {len(g)}" + ("" if g else " (계층을 읽지 못함 — 화면은 공고문 확인)")
            except Exception as e:   # 읽기 실패는 기록만 하고 수집은 계속
                rec["terms"] = None
                msg += f" · 자격 읽기 실패 {e.__class__.__name__}"
        if rec["judge_type"] and txt_path.exists() and feature_on("ai_read"):
            # 기능 ai_read: 규칙(엄격 → 띄어쓰기 무시)으로 못 읽은 칸이 남았으면 AI 가 읽고, 근거 문장 검사를 통과한 값만 채운다 (app/ai_read.py).
            # 채우기 전 값은 terms_pre_ai 에 둔다 — 화면 스위치를 끄면 그 값으로 돌아간다
            try:
                from app import ai_read
                P = alt_paths(rec["id"])
                atx = {"pypdf": txt_path.read_text(encoding="utf-8")}
                for k in ("pdfium", "plumber"):
                    if P[k].exists():
                        atx[k] = P[k].read_text(encoding="utf-8")
                new, lines = ai_read.fill(rec["id"], rec["terms"], atx, rec["type"], rec["name"] or "", rec["region"], ai_budget)
                log += lines
                if new is not rec["terms"]:
                    rec["terms_pre_ai"], rec["terms"] = rec["terms"], new
                    msg += f" · AI 가 읽은 칸 {len(new['ai']['fields'])}"
            except Exception as e:
                msg += f" · AI 읽기 실패 {e.__class__.__name__}"
        if txt_path.exists():
            try:
                from app.lh_terms import parse_lh_rents, tidy_rents
                rec["rents"] = merged["rents"] if merged else parse_lh_rents(txt_path.read_text(encoding="utf-8"), [u["type"] for u in rec["units"]])
                rec["rents"] = tidy_rents(rec["rents"], rec["units"])   # 주택형·단지 이름을 공급 API 에 비춰 다듬음 (2026-12-02)
                msg += f" · 임대조건 {len(rec['rents'])}줄"
            except Exception as e:
                rec["rents"] = []
                msg += f" · 임대조건 읽기 실패 {e.__class__.__name__}"
        log.append(f"[공고] {rec['type']} {rec['id']} {rec['name'][:50]} · 단지 {len(rec['complexes'])} · 주택형 {len(rec['units'])} · {msg}")
        notices.append(rec)
        time.sleep(0.3)

    notices.sort(key=lambda n: (n["close"] or "9999", n["id"]))
    data = {"updated": now.strftime("%Y-%m-%d %H:%M"), "source": "LH 청약플러스 임대 공고 (공공데이터포털 한국토지주택공사 분양임대공고 조회)",
            "count": len(notices), "notices": notices}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    from collections import Counter
    log.append("[요약] 유형별 " + ", ".join(f"{k} {v}" for k, v in Counter(n["type"] for n in notices).most_common())
               + f" · 공고문 읽음 {sum(1 for n in notices if n['notice_text'])}/{len(notices)}")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text("\n".join(log) + "\n", encoding="utf-8")
    print("\n".join(log))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
