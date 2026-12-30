"""매일 한 번 돌리는 수집 작업.

    python -m app.pipeline            # 실제 API 호출 → data/listings.json 저장
    python -m app.pipeline --dry-run  # 저장하지 않고 요약만 출력

접수 중이거나 예정인 공고를 주택형 단위로 펼치고, 시세·전세를 붙이고, 등급을 매겨 저장한다.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import httpx

from . import region as RG
from . import rules as R
from .engine import grade
from .market import dong_of, estimate_jeonse, estimate_market, months_back, market_diag, scope_word
from .models import Listing
from .sources.applyhome import RAW_KEYS, ApplyhomeClient, iter_open_listings, probe_fields
from .sources.rtms import RtmsClient
from .sources import cmpet
from . import geo, lawd as LC, notice_pdf, notify, validate

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "listings.json"
RUN_LOG = ROOT / "docs" / "run-log.txt"
FRESH = ROOT / "docs" / "data-updated.txt"   # 공고를 실제로 받은 마지막 시각 (한국 시각). 0건·실패 실행에서는 바꾸지 않는다 (updated.txt 는 실행 시각)
RTMS_ERRORS: set[str] = set()
MARKET_DIAG: list[tuple] = []   # 시세 부족 주택형의 원인 건수 (실행 기록 [시세 부족·원인])
MARKET_BUDGET_SEC = 600      # 실거래 조회에 쓰는 최대 시간 (공공데이터포털이 느려도 수집이 끝나게)
NOTICE_BUDGET_SEC = 300      # 공고문 PDF 읽기에 쓰는 최대 시간


def feature_on(name: str) -> bool:
    """기능 스위치 (docs/config.json 의 features). 적혀 있지 않으면 켜진 것으로 본다. 목록은 FEATURES.md"""
    return bool(notify.load_config().get("features", {}).get(name, True))


def kind_label(raw: dict) -> str:
    k = raw.get("kind") or ""
    if raw["category"] == "general":
        return "일반분양 (특별공급·1순위)" if k in ("", "APT", "민영", "국민") else f"일반분양 · {k}"
    return k or "무순위·잔여세대"


# 무순위 개요에는 RENT_SECD_NM 이 없어 이름으로만 본다. 임대 유형 이름을 모두 둔다(2026-10-02 사용자 QA: 행복주택·국민임대·통합공공임대 등). '분양전환'은 넣지 않는다 —
# '우선분양전환 후 잔여세대'(2026000274 등)는 분양이다. 지금·지난 공고 이름 2,284개로 확인: 새로 걸리는 분양 공고 없음
RENTAL_NAME = re.compile(r"공공임대|건설임대|임대주택|임차인\s*모집|행복주택|국민임대|영구임대|통합공공임대|장기전세|민간임대|매입임대|전세임대|임대아파트")


def is_rental(raw: dict) -> bool:
    """공공임대 공고인지 (기능: rental_rules, 2026-10-02 MASTER QA QA-02). 청약홈 RENT_SECD_NM('분양주택' / '분양전환 가능임대' 등)이 있으면 그것으로,
    없으면(무순위 등) 공고 이름으로. 토지임대부·'우선분양전환 후 잔여세대'는 분양이라 임대가 아니다 (2026000041·274 원문)."""
    rs = raw.get("rent_secd") or ""
    if rs:
        return "임대" in rs
    name = raw.get("name") or ""
    return bool(RENTAL_NAME.search(name)) and "토지임대부" not in name


def target_of(name: str) -> Optional[str]:
    if "신혼희망타운" in name:
        return "신혼부부"
    if "청년" in name and "주택" in name:
        return "청년"
    return None


MARKET_CACHE = ROOT / "docs" / "market-cache.json"
RETRY_WAITS = (60, 120, 180)   # 기능 collect_retry: 청약홈 0건·실거래 연결 실패 때 다시 해 보기 전 기다리는 초 (모두 6분)
MARKET_FAIL_NOTE = "실거래가 조회에 실패해 시세를 계산하지 못했어요."
MARKET_KEYS = ("mkt_low", "mkt_base", "mkt_note", "mkt_basis", "mkt_count", "mkt_direct_excluded", "mkt_comps",
               "jeonse", "jeonse_note", "jeonse_comps", "jeonse_weak")


def market_fallback(out: list, today: date, log: list[str], path: Optional[Path] = None) -> None:
    """실거래가 조회가 실패한 주택형은 마지막으로 조회에 성공한 날의 시세를 쓰고 '○월 ○일 조회값'이라고 적는다.
    조회에 성공한 주택형(거래 부족 포함)은 그 값을 기록해 둔다 (docs/market-cache.json)."""
    path = path or MARKET_CACHE
    if not out:   # 청약홈이 0건을 준 날은 공고 목록을 그대로 두므로 시세 기록도 지우지 않는다 (2026-10-01 00시 실행에서 기록이 비워진 문제)
        return
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        cache = {}
    used = failed = 0
    for L in out:
        if L.mkt_note == MARKET_FAIL_NOTE:
            failed += 1
            c = cache.get(L.id)
            if c:
                for k in MARKET_KEYS:
                    if k in c:
                        setattr(L, k, c[k])
                d = c.get("date", "")
                L.mkt_note = (c.get("mkt_note") or "") + f" · 오늘 실거래가 조회가 실패해 {d[5:7]}월 {d[8:10]}일 조회값을 보여줘요."
                used += 1
        elif not L.mkt_note.startswith("시군구 코드를"):
            cache[L.id] = {k: getattr(L, k) for k in MARKET_KEYS} | {"date": today.isoformat()}
    keep = {L.id for L in out}
    cache = {k: v for k, v in cache.items() if k in keep}
    path.write_text(json.dumps(cache, ensure_ascii=False, indent=0, default=str), encoding="utf-8")
    if failed:
        log.append(f"[경고·시세] 실거래가 조회 실패 {failed}건 → 지난 조회값 사용 {used}건, 시세 없음 {failed - used}건")


MARKET_DROP_MIN = 10        # 시세 급감 경고: 지난 실행에 시세가 있던 주택형 중 조용히 사라진 수가 이 이상이고
MARKET_DROP_RATIO = 0.1     # 그 비율이 이 이상일 때만 (11-03~12-02 수집 60번 비교 되짚기: 평소 0~4건, 11-28 07:30 사고 241건)


def _mv(x, k):
    return x.get(k) if isinstance(x, dict) else getattr(x, k, None)


def market_drop_check(out: list, prev_rows: list, log: list[str],
                      min_lost: int = MARKET_DROP_MIN, min_ratio: float = MARKET_DROP_RATIO) -> int:
    """지난 실행에 시세가 있던 주택형이 이번에 '조회는 성공했는데' 시세가 없어진 수를 센다 (기능 market_drop_check, 2026-12-02).
    2026-11-28 07:30 실거래가 API 가 전 지역 0건을 '성공'으로 답해 시세 241건이 조용히 사라진 사고를 아무 검사도 잡지 못했다(HANDOFF -147).
    전부 0건은 이제 rt.all_empty() 가 막지만, 일부 지역만 0건으로 답하는 꼴은 여전히 조용히 지나간다.
    조회 실패(MARKET_FAIL_NOTE)로 시세가 없는 것은 이미 [경고·시세] 줄이 세므로 빼고, 보관 시세를 쓴 것은 시세가 있으니 세지 않는다.
    시세를 바꾸지 않는다 — 기록 줄([경고·시세 급감], 수집 알림 이슈로 감)만 남긴다. 돌려주는 값은 사라진 수."""
    prev = {_mv(r, "id"): r for r in prev_rows or []}
    had = lost = 0
    names: list[str] = []
    for L in out:
        p = prev.get(_mv(L, "id"))
        if p is None or _mv(p, "mkt_low") is None:
            continue
        had += 1
        if _mv(L, "mkt_low") is None and _mv(L, "mkt_note") != MARKET_FAIL_NOTE:
            lost += 1
            n = f"{_mv(L, 'name') or ''} {_mv(L, 'unit') or ''}".strip()
            if len(names) < 5:
                names.append(n)
    if had and lost >= min_lost and lost >= had * min_ratio:
        log.append(f"[경고·시세 급감] 지난 실행에 시세가 있던 주택형 {had}건 중 {lost}건이 이번엔 조회는 됐는데 시세가 없어요"
                   f" (예: {', '.join(names)}) — 실거래가 응답이 일부 지역만 0건일 수 있어요. [시세 부족·원인] 줄의 '6개월 매매' 건수를 확인")
    return lost


def reg_kind(raw: dict) -> Optional[str]:
    """청약홈 투기과열지구·조정대상지역 값 → '투기과열'·'조정'·'비규제'. 둘 다 모르면 None (주소로 짐작하지 않음 — 법령 비율 대조에만 쓴다)"""
    sp, ad = raw.get("speculative"), raw.get("adjusted")
    if sp:
        return "투기과열"
    if ad:
        return "조정"
    return "비규제" if sp is False and ad is False else None


def law_score_ratio(area: Optional[float], kind: Optional[str], capital: bool) -> Optional[tuple]:
    """주택공급에 관한 규칙 제28조②·④ 민영 1순위 가점제 비율 (docs/chat-law.json 제28조-2·3 원문):
      60㎡ 이하 — 투기과열·청약과열 40%, 그 밖 40% 이하(시장·군수·구청장 공고)
      60~85㎡ — 투기과열·청약과열 70%, 그 밖 40% 이하 / 수도권 공공주택지구(개발제한구역 해제 50% 이상) 70%
      85㎡ 초과 — 투기과열 80%, 청약과열 50%, 수도권 공공주택지구 80% 이하 공고, 그 밖 추첨(가점제 0)
    반환 ('exact', %) 또는 ('max', %) — 공공주택지구 여부는 모르므로 수도권 비규제는 상한만. 면적·구분을 모르면 None.
    '청약과열지역'은 조정대상지역(주택법 제63조의2제1항제1호)이라 청약홈 조정대상지역 값을 쓴다"""
    if area is None or kind is None:
        return None
    band = 0 if area <= 60 else 1 if area <= 85 else 2
    if kind == "투기과열":
        return ("exact", (40, 70, 80)[band])
    if kind == "조정":
        return ("exact", (40, 70, 50)[band])
    if band == 2:
        return ("max", 80) if capital else ("exact", 0)
    return ("max", 70 if capital and band == 1 else 40)


def score_ratio_law(L, log: list) -> Optional[str]:
    """공고문 가점제 비율을 법령과 대조하고(다르면 notice_conflicts), 표를 못 읽었는데 법령 값이 하나로 정해지면 '법령 기준'으로 채운다 (기능 score_ratio_law, 2026-10-22).
    2026-10-22 확인: 지금 민영 144개·이력 246개 주택형 모두 공고문 비율이 법령과 맞음(위반 0). 반환: '대조 일치'·'대조 불일치'·'법령으로 채움'·None"""
    if L.house_dtl != "민영" or L.category != "general" or not L.need_account:
        return None
    lw = law_score_ratio(L.area, L.reg_kind, L.capital)
    if not lw:
        return None
    sr = L.score_ratio or {}
    row = next((r for r in sr.get("rows") or [] if L.area > r["over"] and (r["upto"] is None or L.area <= r["upto"])), None)
    if row and not sr.get("law"):
        ok = row["score"] == lw[1] if lw[0] == "exact" else row["score"] <= lw[1]
        if ok:
            return "대조 일치"
        msg = f"가점제 비율: 공고문 {row['score']}% ↔ 법령({L.reg_kind}·전용 {L.area:g}㎡) {'' if lw[0] == 'exact' else '최대 '}{lw[1]}% (주택공급에 관한 규칙 제28조) — 공고문 확인"
        if msg not in L.notice_conflicts:
            L.notice_conflicts.append(msg)
            log.append(f"[공고문·법령 불일치] {L.name} {L.unit}: {msg}")
        return "대조 불일치"
    if (not sr.get("rows") or sr.get("unknown")) and lw[0] == "exact":
        band = (0, 60) if L.area <= 60 else (60, 85) if L.area <= 85 else (85, None)
        L.score_ratio = {"rows": [{"over": band[0], "upto": band[1], "score": lw[1], "lottery": 100 - lw[1]}], "law": True}
        return "법령으로 채움"
    return None


def build_listing(raw: dict, rtms: Optional[RtmsClient], today: date, lawd_cache: Optional[dict] = None) -> Optional[Listing]:
    if not raw.get("price"):
        return None
    addr = raw["address"]
    reg = RG.region_of(addr)
    sg = RG.sigungu_of(addr)
    lawd = LC.lawd_for(addr, lawd_cache if lawd_cache is not None else {}, raw.get("area_code_nm"))
    regulated = raw["speculative"] if raw.get("speculative") is not None else RG.is_regulated(addr)
    capital = RG.is_capital(addr)
    price_cap = bool(raw.get("price_cap"))

    mk = {"mkt_low": None, "mkt_base": None, "mkt_note": "시군구 코드를 아직 확인하지 못해 시세를 조회하지 못했어요 (지도 좌표로 확인되면 다음 수집부터 조회)."}
    js = {"jeonse": None, "jeonse_note": "", "jeonse_weak": False}
    rental = feature_on("rental_rules") and is_rental(raw)
    if rental:   # 청약홈 공급금액이 분양가가 아니라 임대보증금이라(2026000307 원문 '임대보증금 85,614,000') 시세 차익을 계산하지 않는다
        mk["mkt_note"] = "임대주택이라 금액은 임대보증금이에요. 분양가와 시세 차이를 계산하지 않아요."
    # 토지임대부 분양주택(2026000373 고덕강일 3단지): '토지의 소유권은 SH가 가지고 … 토지임대료를 납부' — 분양가는 건물값뿐이라 땅값이 든 주변 시세와 비교하면
    # 마진이 크게 부풀려진다(3.08억 ↔ 시세 9억, '로또 +6억'). 차이를 계산하지 않는다 (기능 land_lease, 2026-10-20)
    land_lease = feature_on("land_lease") and "토지임대부" in (raw.get("name") or "")
    if land_lease and not feature_on("land_lease_value"):
        mk["mkt_note"] = "토지임대부 분양주택이라 분양가에 땅값이 빠져 있어요(땅은 빌려 쓰고 매달 토지임대료를 내요). 땅값이 든 주변 아파트 시세와 차이를 계산하지 않아요."
    # 기능 land_lease_value(2026-10-20): 주변 시세는 그대로 조회하고, 화면·등급이 '분양가 + 토지임대료를 보증금으로 환산한 땅 몫'과 비교한다 (engine.grade)
    if rtms and lawd and not rental and not (land_lease and not feature_on("land_lease_value")):
        months = months_back(today, R.MARKET_MONTHS)
        # 실거래 조회 범위를 부르는 말 — 구가 없는 시·군(거제시 등)·세종은 '같은 시·군' (2026-12-03)
        scope = scope_word(LC.area_name(addr, lawd_cache if lawd_cache is not None else {}, raw.get("area_code_nm")))

        def safe(kind):
            try:
                return rtms.recent(kind, lawd, months)
            except Exception as e:
                RTMS_ERRORS.add(str(e)[:160])
                return None
        trades, presales, rents = safe("trade"), safe("presale"), safe("rent")
        if trades is not None or presales is not None:
            mk = estimate_market(raw["name"], raw["area"], trades or [], presales or [], today.year, area_fallback=feature_on("mkt_area_fallback"),
                                 large_fallback=feature_on("mkt_large_fallback"), unit=raw["unit"], dong=dong_of(addr), scope=scope)
            if mk.get("mkt_low") is None:
                MARKET_DIAG.append((raw["name"], raw["unit"], raw["area"], lawd, market_diag(raw["name"], raw["area"], trades or [], presales or [], today.year, dong_of(addr))))
        else:
            mk["mkt_note"] = MARKET_FAIL_NOTE
        if rents is not None:
            js = estimate_jeonse(raw["name"], raw["area"], rents, today.year, dong_of(addr), scope=scope)

    remainder = raw["category"] == "remainder"
    # 준공 임박(입주 6개월 이내) 단지는 중도금 없이 잔금, 그 외엔 중도금 60% 가정
    soon = (today + timedelta(days=183)).isoformat()[:7]
    built = bool(raw.get("move_in")) and raw["move_in"][:7] <= soon
    # 공고문에서 못 읽을 때의 기본값 (주택공급에 관한 규칙 제54조 기준 추정):
    # 규제지역(투기과열·조정대상) 10년, 비규제지역이면서 분양가상한제가 아니면 재당첨 제한 대상이 아님
    limits = [("재당첨 제한", "10년" if regulated else ("공고문 확인" if price_cap else "없음"))]
    if price_cap:
        limits.append(("실거주 의무", "공고문 확인"))

    return Listing(
        id=f"{raw['notice_no']}-{raw.get('house_ty') or raw['unit']}",
        name=raw["name"], address=addr, region=reg, sigungu=sg,
        sido=RG.sido_of(addr) or raw.get("area_code_nm"), district=RG.sigungu_any(RG.main_address(addr)),
        supply_type=raw.get("supply_type"), house_secd=raw.get("house_secd"), house_dtl=raw.get("house_dtl"),
        rent_secd=raw.get("rent_secd"), rental=rental, land_lease=land_lease, special_apply=raw.get("special_apply"),
        special_apply_end=raw.get("special_apply_end"),
        kind=kind_label(raw).replace("일반분양", "공공임대") if rental else kind_label(raw), category=raw["category"], target=target_of(raw["name"]), unit=raw["unit"], area=raw["area"],
        households=raw.get("households"),
        special_units=raw.get("special_units") if feature_on("special_counts") else None,
        notice=raw["notice"], apply=raw["apply"], apply_end=raw["apply_end"], winner=raw["winner"],
        contract=raw["contract"], move_in=raw["move_in"],
        price=raw["price"], ext=0.0, contract_rate=0.10, mid_rate=0.0 if built else 0.6,
        **mk, **js,
        capital=capital, regulated=bool(regulated), reg_kind=reg_kind(raw),
        land_permit=bool(regulated) and capital and today.isoformat() <= R.LAND_PERMIT_UNTIL,
        price_cap=price_cap, residence_duty=None if price_cap else 0,
        unregistered=True,
        # 세대주 요건을 공고문에서 못 읽으면 규제지역은 세대주로 추정한다. 신혼희망타운은 신청자격에 세대주 요건이 없다 (2026820008~011 신청자격 ①~④, 2026-10-01 감사)
        need_head=bool(regulated) and "신혼희망타운" not in raw["name"], need_account=not remainder,
        limits=limits, url=raw.get("url"),
    )


CODE_PENDING = "시군구 코드를 아직"


def refill_market(out: list, rt, today: date, lawd_cache: dict, log: list[str]) -> None:
    """같은 실행의 지도 좌표(역지오코딩)로 시군구 코드를 새로 찾은 주택형은 다음 수집을 기다리지 않고 바로 시세를 조회한다
    (2026-10-15: 화성시 병점구처럼 새로 생긴 구는 코드 표에 없어, 찾은 날은 '다음 수집부터'로 하루 늦었음)"""
    n = 0
    for L in out:
        if not (L.mkt_note or "").startswith(CODE_PENDING) or L.rental or (L.land_lease and not feature_on("land_lease_value")):
            continue
        lawd = LC.lawd_for(L.address, lawd_cache, L.sido)
        if not lawd:
            continue
        months = months_back(today, R.MARKET_MONTHS)
        scope = scope_word(LC.area_name(L.address, lawd_cache, L.sido))
        try:
            trades, presales = rt.recent("trade", lawd, months), rt.recent("presale", lawd, months)
        except Exception as e:
            RTMS_ERRORS.add(str(e)[:160])
            continue
        mk = estimate_market(L.name, L.area, trades, presales, today.year, area_fallback=feature_on("mkt_area_fallback"),
                             large_fallback=feature_on("mkt_large_fallback"), unit=L.unit, dong=dong_of(L.address),
                             scope=scope)
        for k, v in mk.items():
            setattr(L, k, v)
        if mk.get("mkt_low") is None:
            MARKET_DIAG.append((L.name, L.unit, L.area, lawd, market_diag(L.name, L.area, trades, presales, today.year, dong_of(L.address))))
        try:
            js = estimate_jeonse(L.name, L.area, rt.recent("rent", lawd, months), today.year, dong_of(L.address), scope=scope)
            for k, v in js.items():
                setattr(L, k, v)
        except Exception:
            pass
        n += 1
    if n:
        log.append(f"[시세·지역코드] 이번 실행에서 시군구 코드를 찾은 주택형 {n}개 시세를 바로 조회")


def market_diag_lines() -> list[str]:
    """시세 부족 원인: ① 구 전체 거래가 적음 ② 신축(10년 이내) 거래가 적음 ③ 신축은 있는데 이 면적대가 없음(큰 평형) ④ 같은 평형은 있는데 오래된 단지뿐"""
    out = []
    for name, unit, area, lawd, d in MARKET_DIAG:
        if d["trades"] < 10:
            why = "구 전체 매매가 적음"
        elif d["newbuild"] < 5:
            why = "준공 10년 이내 매매가 적음"
        elif d["wide_new"] < R.AREA_FALLBACK_MIN and d["max_area_new"] and area and area > d["max_area_new"] + R.AREA_BAND_WIDE:
            why = f"신축 매매 중 이 면적대가 없음(신축 최대 {d['max_area_new']:.0f}㎡)"
        elif d["band_any"] >= 3 and d["band_new"] < 3:
            why = "같은 평형 매매는 오래된 단지뿐"
        else:
            why = "같은 평형·비슷한 면적 신축 매매가 기준(3건·5건) 미만"
        out.append(f"[시세 부족·원인] {name} {unit} (전용 {area:.1f}㎡, 지역코드 {lawd}): {why} — 6개월 매매 {d['trades']} · 신축 {d['newbuild']} · "
                   f"같은 평형 {d['band_any']}(신축 {d['band_new']}) · ±10㎡ {d['wide_any']}(신축 {d['wide_new']}) · 같은 단지 {d['own_any']}")
    MARKET_DIAG.clear()
    return out


def _from_previous(prev: dict) -> tuple[dict, Optional[str]]:
    """지난 실행에서 공고문으로 읽었던 값을 되살린다 (공고문은 한 번 나오면 바뀌지 않는다)."""
    got = prev.get("from_notice") or []
    found: dict = {}
    if "세대주 요건" in got:
        found["need_head"] = prev.get("need_head")
    if "분양가상한제" in got:
        found["price_cap"] = prev.get("price_cap")
    if "실거주 의무" in got and prev.get("residence_duty") is not None:
        found["residence_duty"] = prev["residence_duty"]
    if "잔금일" in got and prev.get("balance"):
        found["balance"] = prev["balance"]
    if "발코니 확장비" in got and prev.get("ext"):
        found["ext"] = prev["ext"]
    if "재당첨 제한" in got:
        v = next((l[1] for l in prev.get("limits", []) if l[0] == "재당첨 제한"), None)
        if v and v.endswith("년"):
            found["rewin_years"] = int(v[:-1])
        elif v == "없음":
            found["rewin_years"] = 0
    if prev.get("pay_ratio"):   # 데이터로 남긴 분양대금 비율(스위치와 무관하게 저장)
        found["pay_ratio"], found["contract_split"] = prev["pay_ratio"], prev.get("contract_split")
    if "납입 인정 횟수" in got and prev.get("deposit_count"):
        found["deposit_count"] = prev["deposit_count"]
    if "1순위 가입기간" in got and prev.get("account_months"):
        found["account_months"] = prev["account_months"]
    if "거주 지역 요건" in got and prev.get("residence"):
        found["residence"] = prev["residence"]
    if "다자녀 지역 배정" in got and prev.get("mc_quota"):
        found["mc_quota"] = prev["mc_quota"]
    if "접수 일정" in got and prev.get("schedule"):
        found["schedule"] = prev["schedule"]
    if "공공 일반공급 소득·자산" in got and prev.get("pub_limits"):
        found["pub_limits"] = prev["pub_limits"]
    if "청년 특별공급 기준" in got and prev.get("youth"):
        found["youth"] = prev["youth"]
    if "전매 제한" in got and prev.get("resale"):
        found["resale"] = prev["resale"]
    if "가점제·추첨제 비율" in got and prev.get("score_ratio"):
        found["score_ratio"] = prev["score_ratio"]
    lab = {v: k for k, v in QUOTE_LABELS.items()}
    qs = {lab[k]: v for k, v in (prev.get("notice_quotes") or {}).items() if k in lab and lab[k] in found}
    if qs:
        found["quotes"] = qs
    return found, prev.get("notice_pdf")


# 근거 원문 문장을 화면에 붙이는 이름 (from_notice 이름과 같게, 기능 notice_quotes)
QUOTE_LABELS = {"need_head": "세대주 요건", "price_cap": "분양가상한제", "residence_duty": "실거주 의무", "duty_from": "실거주 의무 기준일",
                "rewin_years": "재당첨 제한", "account_months": "1순위 가입기간", "deposit_count": "납입 인정 횟수", "balance": "잔금일",
                "resale": "전매 제한", "pay_ratio": "계약금 비율", "residence": "거주 지역 요건",
                "score_ratio": "가점제·추첨제 비율", "mc_quota": "다자녀 지역 배정", "pub_limits": "공공 일반공급 소득·자산", "land_rent": "토지임대료"}


NOTICE_CACHE = ROOT / "docs" / "notice-cache.json"
_AI_BUDGET = None


def _ai_budget():
    """한 번 수집에서 AI 를 새로 부르는 횟수(기능 ai_read_sale) — 공고마다 같은 것을 쓴다"""
    global _AI_BUDGET
    if _AI_BUDGET is None:
        from . import ai_read
        _AI_BUDGET = ai_read.Budget()
    return _AI_BUDGET


def _ai_sale_hints(nid: str, found: dict, text: Optional[str], L, log: list) -> dict:
    """규칙(엄격 → 느슨)이 못 읽어 화면이 '확인 필요'로 보이는 거주 지역 요건·실거주 의무를 AI 가 읽은 '참고 내용' (기능 ai_read_sale, app/ai_read.sale_fill).
    판정에는 쓰지 않는다. 실거주 의무는 이 주택형 값이 정해지지 않았을 때만(수도권 분양가상한제인데 공고문에서 못 읽음) 묻는다."""
    if not feature_on("ai_read_sale"):
        return {}
    try:
        from . import ai_read, notice_chunks
        need = (["residence"] if not found.get("residence") else []) + (["residence_duty"] if L.residence_duty is None and not L.duty_silent else [])
        if not need:
            return {}
        hints, lines = ai_read.sale_fill(nid, found, text or notice_chunks.text_of(nid), L.name, _ai_budget(), need=need)
        log += lines
        return hints
    except Exception as e:
        log.append(f"[공고문·AI 읽기] {L.name} ({nid}): 실패 {e.__class__.__name__}")
        return {}


PARSER_VERSION = 84   # 84: 거주 요건 요약 표 머리 '기타 지역' 띄어 쓴 꼴 '주택유형 해당지역 기타경기 기타 지역 규제지역여부' — 파주 1년 이상 계속 거주자(2025.10.23. 이전부터)·경기 6개월(2026.04.23.)·30:20:50 을 거주기간 없음으로 읽던 것 (2026000517·518 GTX운정중앙역 시티프라디움 3·4단지, PR #232 다른 눈 검토, 2026-12-24 밤 자동 개선) · 83: LH 지분적립형 <표5> 일반공급 소득 순위 칸 '우선공급(1순위자)(30%)'·맞벌이 괄호 '140%(본인 및 배우자가 모두 소득이 있는 경우)' 제자리 꼴, <표2> '차감한 금액이 362,000천원 이하 (청년 계층은 …'·<표3> '397,000천원 이하 ※ 청년 특별공급의 경우' 천원 꼴 · 공고문 대조 소득 표 머리 '구 분 1인(청년) 3인 이하 … 8인' 7칸 표는 첫 칸을 빼고 대조 (2026000655 고양창릉 S-2 지분적립형, 2026-12-31 아침 자동 고치기) · 82: 가점제·추첨제 비율 표 제목 '적용비율' 뒤에 다음 항목 '③ 청약통장 가입기간 … ④ 추첨' 이 끼고 머리 '구분 디에이치 반포124 가점제 추첨제'(단지명 칸)·줄마다 '59㎡A, 59㎡B' 주택형 나열 · 거주 요건 표 두 자리 연도 '(’24.12.24. 이전부터 계속 거주)' (2026000608 디에이치 반포124) · 가점제·추첨제 비율 표 제목과 머리 사이 쪽 번호 '적용비율 - 25 - 구분 가점제 추첨제' (2026000652 서대문포레스트힐 중앙하이츠) (2026-12-25 아침 자동 고치기) · 81: 다자녀 특별공급 지역별 배정 — 괄호 없는 공급세대수 표 '다자녀가구 특별공급 인천광역시 거주자 50% … 서울특별시 경기도 거주자 , 50%'(2026000616 검단 서해그랑블 라비에)·다자녀 선정방법 칸 '①지역 : 양주시 거주자 및 경기도 거주자 50% → 서울특별시 및 인천광역시 거주자 50%'(+ '경쟁 발생 시 양주시 거주자를 우선', 2026000642 지웰 엘리움 양주 덕계역·628 영종에테르자이르네)·LH '해당주택건설지역(수원시)' 붙여 쓴 꼴의 그 안 우선(2026000648·531·644) (12-21 주간 원문 대조 P1·P2, 2026-12-22 밤 자동 개선) · 80: 1쪽 요약 표를 읽은 공고도 본문의 지역별 배정 비율(해당 30%·경기 20%·기타 50%, 50:50 등)과 '경기도 6개월 이상 계속 거주자' 기준일을 읽음 (2026000640·645·646 힐스테이트 고덕엘리스트, 628 영종에테르자이르네, 2026-12-21 밤 자동 개선) · 79: 공공분양 신청자격 요약 표 소득 줄 다음 머리 '자 산(부 동 산, 자 동 차)' — 글자마다 띄어 쓴 꼴. 78 로 모든 공고문을 다시 읽으며 보관값이 사라져 '못 읽음'이 된 것을 같은 값으로 되살림 (2026000575 왕숙 한신더휴 센텀 남양주 왕숙 A-17BL 공공분양, 2026-12-19 아침 자동 고치기) · 78: 가점제·추첨제 비율 표 머리 '구 분'(띄어 씀, 2026000620 괴정역 푸르지오 더 센트럴)·'구분 에르노 클래식 청주 (약식표기) 가점제 추첨제'(단지명 (약식표기) 칸, 2026000569 에르노 클래식 청주) (2026-12-19 아침 자동 고치기) · 77: 분양대금 표 머리에 % 가 없고 금액만 있는 꼴 '분양가격 계약금 중도금 잔금 / … 계약금 1차 계약금 2차 1차 2차 3차 4차 입주지정일' — 금액 줄(1차 + 2차 + 중도금 + 잔금 = 총분양가)이 모두 같은 정수 % 일 때만 읽음, 계약금 '10% 추정' → 5% (2026910320·2026000515 평택 고덕 우미 린 더 프리미어, 12-14 주간 원문 대조 P2, 2026-12-15 밤 자동 개선) · 76: 거주 요건 요약 표 머리 '해당 지역' 띄어 쓴 꼴 — 부산 1년 이상 계속 거주자(2025.12.11. 이전부터)를 거주기간 없음으로 읽던 것 (2026000606 양정엘리온, 12-14 주간 원문 대조 P1, 2026-12-14 밤 자동 개선) · 75: 사전청약 당첨자 분양대금 표 제목이 '대상' 없이 '▪ 사전청약당첨자 분양가격 및 납부조건'·'■ 사전청약당첨자 주택가격 납부조건' — 이 표(계약금 5%)를 새로 신청하는 사람 표로 읽던 것 · 신규신청자 표 머리 '계약금 (10%) 중도금 잔금 융자금 (주택도시기금)1회차(10%) 2회차(10%)' 읽기 (2026820015 시흥 거모 아테라·2026820013 안산신길2 A-6 신혼희망타운, 2026-12-13 밤 자동 개선) · 74: 분양대금 표 머리 중도금 칸에 % 가 없고 아래 회차 칸에만 % 가 있는 꼴 '계약금 (5%) 중도금 잔금(35%) / 1회 2회 1차(10%) … 6차(10%)' — 회차 % 합이 100 − 계약금 − 잔금일 때만 (2026000495·2026910316 연산 센텀 월드메르디앙, 2026-12-11 밤 자동 개선) · 73: 공공분양 신청자격 요약 표 소득 줄 '(맞벌이 200%) * 전용면적 60㎡ 이하에 적용' — '이하만' 대신 '이하에' (2026000644 시흥거모지구 A-10블록 공공분양 본청약, 2026-12-12 아침 자동 고치기) · 72: 가점제·추첨제 비율 표 제목과 머리 사이에 끼어든 '- 가점 산정기준(「주택공급에 관한 규칙」 별표1 제2호나목)' — '별표1의2 나목' 대신 '별표1 제2호나목' (2026000609 대신 해모로 클래시움·2026000624 e편한세상 센텀 리버루체, 2026-12-12 아침 자동 고치기) · 71: 거주 요건 요약 표 같은 구절이 두 번 찍힌 꼴 '기존 광주광역시 1년 이상 계속 거주자 1년 이상 계속 거주자 (2025.12.11. 이전부터 계속 거주)' — 이전부터 날짜를 놓쳐 기간·날짜가 어긋나던 것 (2026000447 더루나스535, 2026-12-12 아침 자동 고치기) · 70: 분양대금 표 금액 칸이 띄어쓰기 없이 붙어 나온 꼴 '501,000,00010,000,00015,050,000' — 칸마다 띄워 계약금 비율·나눔 검산 (2026910308·2026000502 화성 향남 롯데캐슬 시그니처, 12-07 주간 원문 대조 P2, 2026-12-08 밤 자동 개선) · 69: 무순위 전매제한 '로부터 개월간 적용됩니다(2026.11.10.) 6 .' — 날짜·숫자가 문장 끝 (2026910308 화성 향남 롯데캐슬 시그니처, 2026-12-07) · 68: 가점제·추첨제 비율 표 제목 없이 당첨자 선정 순서 '■ ②가점' 아래 바로 머리 '구분 가점제 추첨제 / 전용면적 …' 가 오는 꼴 (2026000563 더샵 트리센트·2026000566 호반써밋 초량, 11-23 주간 원문 대조 P2, 2026-11-23 밤 자동 개선) · 67: 가점제·추첨제 비율 표 제목에서 '적용비율'이 빠지고 띄어 쓴 '가 점 산 정 기 준' 제목이 끼어든 꼴 '전용면적별 순위 가점제 추첨제 - 1 / 가 점 산 정 기 준 … 구분 가점제 추첨제' (2026000521 더샵 천안라크원, 2026-11-22 아침 자동 고치기) · 66: 가점제·추첨제 비율 표 머리 '구분 타입(약식표기) 가점제 추첨제'(2026000591 소사 휴먼빌)·추첨제 칸 하나 표 '구분 추첨제 전용면적 85㎡ 초과 100%'(2026000596 고창 데시앙 2블록 민영, 2026-11-21 아침 자동 고치기) · 65: 무순위 전매제한 '당첨자발표일 로부터 (2026.10.26.) 개월간 적용됩니다6' — 날짜가 '로부터' 뒤로 밀린 꼴, 1쪽 표 '로부터 개월(날짜) 6' 과 맞을 때만 (2026910298 한양립스 에듀포레, 2026-11-21 아침 자동 고치기) · 64: 공고문 대조 자동차 기준 금액 앞자리 경계 — 요약 표 '(세대) 부동산 215,500천원 이하 자동차 45,420천원 이하'의 '15,500'을 자동차로 읽던 것 (2026000597·598 고창 데시앙 공공분양, 2026-11-21 아침 자동 고치기) · 63: 재당첨 제한을 본문 '재당첨제한은 N년 적용'·제한사항 표 '재당첨제한 당첨자 발표일 N년' 에서 먼저 — 1쪽 표 거주요건 칸 '(경쟁시 시흥시 1년 이상 거주자 우선)' 의 1년을 잡던 것 (2026820015 시흥 거모 아테라, 11-16 주간 원문 대조 P1, 2026-11-18 밤 자동 개선) · 62: 거주 요건 요약 표 '입주자모집공고일 현재 (2026.11.18.) 전북특별자치도 익산시 거주자' — '현재' 뒤 공고일 날짜 괄호 (2026000559 두산위브 트레지움 익산, 11-19 아침 자동 고치기) · 61: 재공급·무순위 전매제한 문장 숫자(·날짜)가 뒤로 밀린 꼴 '당첨자발표일 (2026.10.27.)로부터 개월간6 적용됩니다'·'로부터 개월간 적용되어 현재 … 도과하였습니다(2022.12.20.) 6' — 1쪽 표와 날짜·숫자가 맞을 때만 (2026910295 연제갤러리자이·2026930046 광주 송정 중흥S-클래스 파크뷰, 11-19 아침 자동 고치기) · 60: 본문 '본 주택은 … 시행령 제60조의2에 따라 거주의무기간이 적용되지 않습니다' — 거주의무 없음(0) (2026000530·532 계양신도시 카이브 유보라, 2026-11-13 밤 자동 개선) (PR #131, 11-18 합침) · 59: LH 제한사항 표 '거주의무 최초 입주가능일 5년 「주택법」…'·뒤섞인 꼴 '… 년 5 주택법 제 조의 …' (2026000528 광교 자연앤 센트레빌 공공분양, 2026-11-11 밤 자동 개선 — 토지임대부·지분적립형은 전세 판단을 고치기 전까지 읽지 않음) · 58: 공공분양 신청자격 요약 표 소득 줄 '(맞벌이 200%) ※ 전용면적 60㎡ 이하만 적용' — '*' 대신 '※' (2026000457 부천대장 하우스토리 디센트, 11-13 아침 자동 고치기) · 57: 낱말 사이 띄어쓰기가 NUL 글자(\x00)로 나온 PDF 글을 띄어쓰기로 보고 읽음 (2026910287 더샵 청주그리니티 무순위 2차 — 거주 요건·세대주·분양대금 비율, 11-13 아침 자동 고치기) · 56: 거주 요건 요약 표 '입주자모집공고일 기준 경기도 안산시 거주자' — '현재' 대신 '기준' (2026000576 아르뮤제자이, 11-13 아침 자동 고치기) · 55: 느슨한 읽기(기능 loose_read) — 엄격하게 읽고 비어 있는 항목만 띄어쓰기를 무시하고 다시 읽어 채움 (2026-11-11) · 54: 거주 요건 요약 표 머리 '주택유형 해당지역 기타지역 규제지역여부 공공 …'('공공' 한 낱말) — 제주 1년 이상 계속 거주자 우선을 거주기간 없음으로 읽던 것 (2026000434·435 제주 삼도이동 토지임대부, 11-02 주간 원문 대조 P1) (PR #100, 11-07 합침) · 53: 요약 표 '입주자 모집공고일 현재 …' 띄어 쓴 꼴의 해당지역 (2026000553 의정부역 펠리스타워, 11-07 입력 버튼 검사) · 52: 대규모 택지 3단 배정 문장이 뒤섞인 꼴 '수원시 년 이상 계속 거주자 (공고일) 2 (날짜 이전부터 … 우선공급 ) 30% …' — N년·이전부터 날짜·공고일, 세 몫 합 100 을 맞춰 본 뒤에만 읽음 (2026000527·528 광교 자연앤 센트레빌, 11-05 주간 원문 대조 P1) · 51: LH 공급신청 자격자 뒤섞인 꼴 '성년자인무주택세대구성원:…중•인만1가능'(세대주 요건)·LH 지분적립형 <표5> 일반공급 소득('원' 없이 붙은 금액)·<표2>·<표3> 총자산 (2026000527·528 광교 자연앤 센트레빌, 11-04 아침 자동 고치기) · 50: 분양대금 표 머리 뒤섞임 '계약금 중도금(60%) 잔금 30% 10% 차1(10%)…' 읽기·표시 없는 옵션 표 '계약금(20%) 잔금(80%)' 머리를 본 표 두 칸 나눔으로 세지 않음 (2026000528 광교 자연앤 센트레빌, 10-31) · 49: 공고문 대조 예치금 표 머리글을 '구 분'부터 읽음(머리글 안 '구미시'·'대구광역시'의 '구'에서 잘려 순서 추정·뒤집힘, 2026000523 형곡 센트럴 아테라 10-31) · 48: 가점제·추첨제 비율 표 제목과 머리 사이 '- 가점 산정기준(…)' 줄·머리 '단지명 해당 주택형(약식표기)' 칸 (2026000499 한화포레나 지제역, 10-30 아침 자동 고치기) · 47: 전매제한 1쪽 표 뒤섞인 꼴 '로부터년간(날짜)3적용되어현재…도과' (2026910271, 수집 시험 실패로 10-24 아침 수집 멈춤) · 46: 재공급 공급규모 문장 세대수(supply_scale) — 표 대조·표 못 읽을 때 대안(기능 resupply_scale_check) · 45: 가점제·추첨제 비율 표 머리에 단지명·약식표기 낀 꼴·전매제한 '로부터개월(날짜)6' (2026000502, 이슈 #25) · 44: 재공급 '특별공급 공급세대수' 따로 표(열 약식표기·행 특공 유형, 2026930044 영흥숲) · 39~43: 이전 기록 · 38: 공공 자산 기준 — 천원이하 띄어쓰기 없음·출산가구 완화 줄 첫 칸을 기본 기준으로 읽지 않음(2026000402 자동차 49,960 오독) · 37: 근거 문장 — 가점제·추첨제 비율·다자녀 배정·공공 소득·자산(quotes) · 거주 요건 문장은 일반공급 칸 먼저(section_at) · 36: 공공분양식 공공임대 (표3) 특별공급 칸(pub_limits.sp·sp_unread)·<표3> 출산가구 자산 완화(relax) — 2026000402 · 35: 거주 지역 요건 근거 문장(quotes.residence) · 34: 세대주 요건을 일반공급 문장·민영 신청자격 표·LH 공급신청자격에서(특별공급 문장 연결 막음) · 거주기간 숫자 밀림·숫자 없는 'N년 이상'은 못 읽음 · 분양가상한제 법 설명 문장 제외·무순위 1쪽 표 · 전매제한 '현재 도과' (2026-10-09 블라인드 대조) · 33: 공공분양식 기준 분양전환공공임대 (표3) 가구원수별 금액·부동산·자동차(pub_limits kind pub_table, 2026000402) · 32: 공고문 대조 자산 기준 — 줄바꿈된 부동산(건물+토지)·출산가구 완화 표 모든 칸(2026000402) · 31: 재공급 공급대상 표 계·일반공급 칸 없음(특공 한 유형만, 2026930039 탕정) · 30: 재공급 공급대상 표 머리글 띄어쓰기(기관 추천·다자녀 가구·노부모 부양 — 2026930041·033·034) · 29: 계약금 비율 — 단위 표시가 먼 LH 천원 표(주택가격 열·3줄 이상)·사전청약 당첨자 외 표 짝(추가선택품목 안내 일정) · 28: 계약금 비율 금액 줄 확인 · 27: 분양대금 비율·계약금 나눔(pay_ratio·contract_split, 기능 contract_from_notice) · 26: 특공 계 칸 없는 재공급 공급대상 표(장항 2026930038 노부모부양) · 25: 소득·자산 기준 없는 5·10년 공공건설임대(pub_limits kind none, 기능 rent_noincome) · 24: 청년 특별공급 소득·자산 기준(youth, 기능 youth_special) · 23: 전매제한(resale, 기능 resale_limit) · 22: 가점제·추첨제 비율 표 변형(주택형 쉼표·뒤섞인 줄·낱말 공백)·두 도구 합칠 때 못 읽음 표시 무시 · 21: 거주 요건 표 변형(년 이상 계속 거주자N·국민·규제 지역 여부·국민주택(임대)·SH 표2·국내 거주) · 20: 값마다 근거 원문 문장(quotes, 기능 notice_quotes) · 19: 두 도구로 읽기(pdf_dual_read)·쪽수 상한 300 · 18: 공고문 두 곳 값 대조(conflicts) · 17: 거주의무기간은 …(날짜)… N년간 적용 · 거주의무 언급 없음(duty_silent) · 16: 단지 주요정보 표의 거주의무기간·분양가상한제(_summary_table) · 15: 공공임대 특별공급 유형별 소득표(pub_limits.sp) · 14: 재공급 주택형별 특별공급 세대수(sp_table) · 13: 거주 기준일 괄호 안 설명 허용(2026000018 제주) · 12: 총자산형 일반공급 소득·총자산(pub_limits kind=total, 공공임대 2026000307) · 11: 세대주 문장에서 노부모부양 칸 제외·신혼희망타운 자격 소득 상한(eligible) · 10: 민영 1순위 가점제·추첨제 비율(score_ratio) · 9: 공고문 대조용 원문 숫자(facts) · 8: 신혼희망타운 소득·총자산(pub_limits kind=town) · 7: 공공분양 일반공급 소득·자산(pub_limits) · 6: 공급유형별 접수 일정(schedule) · 5: 다자녀 지역 배정(mc_quota) · 4: 거주 지역 요건(residence) 추가 · parse_notice 규칙을 바꾸면 올린다 → 모든 공고문을 다시 읽는다   # 공고문에서 읽은 값 보관 (공고문은 한 번 나오면 바뀌지 않는다)


def _load_cache(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _fetch_text(url: str, L0: Listing, client=None):
    """청약홈 공고 화면에서 공고문 PDF 를 받고, 없으면(LH 공공분양) LH청약플러스에서 받는다 (기능: public_deposit)."""
    text, msg, pdf = notice_pdf.fetch_notice_text(url, client)
    if text or "PDF 링크 못 찾음" not in msg or L0.house_dtl != "국민" or not feature_on("public_deposit"):
        return text, msg, pdf
    from . import lh
    try:
        http = client or httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=True, headers=notice_pdf.UA)
        data, m2, url2 = lh.fetch_lh_notice(L0.name, http)
        if not data:
            return None, msg + " → " + m2, None
        t2 = notice_pdf.pdf_text(data)
        alt = notice_pdf.pdf_text_alt(data)
        if alt and url2:
            notice_pdf.ALT_TEXT[url2] = alt
        return (t2, f"PDF 읽음 ({len(t2)}자, {m2}): {url2}", url2) if len(t2) > 500 else (None, msg + " → LH 공고문 글자 없음", None)
    except Exception as e:
        return None, msg + f" → LH 실패 {e.__class__.__name__}", None


NOTICE_FACTS: dict = {}   # 공고번호 → 공고문 대조용 원문 숫자 (이번 실행)


def _att_key(url: Optional[str]) -> Optional[tuple]:
    """청약홈 첨부 주소에서 파일을 가리키는 값만 (주택관리번호·첨부 번호·순번). 주소 모양(미러·쿼리 순서)이 달라도 같은 파일이면 같다"""
    if not url:
        return None
    q = dict(re.findall(r"(houseManageNo|atchmnflSeqNo|atchmnflSn)=([^&]+)", url))
    return (q.get("houseManageNo"), q.get("atchmnflSeqNo"), q.get("atchmnflSn")) if q.get("atchmnflSeqNo") else None


def recheck_attachments(cached: dict, client=None, budget: float = 60) -> dict:
    """보관 기록으로 다시 읽지 않던 공고(cached: 공고 화면 주소 → 지난번에 읽은 PDF 주소)의 청약홈 공고 화면 첨부를 다시 보고,
    지난번 파일이 첨부 목록에 없으면(정정 공고문으로 바뀜·다시 올림) {화면 주소: (옛 PDF, 새 첫 PDF)}.
    배경 (2026-10-22): 공고문은 PARSER_VERSION 이 같으면 다시 받지 않아, 첨부가 바뀐 공고 4건(2026000463·498·507·2026930033)은
    읽기 규칙 버전이 우연히 올라갈 때만 새 파일로 읽혔다. 청약홈 첨부가 아닌 것(LH 등)·화면을 못 받은 것은 건드리지 않는다(지난 값 유지)."""
    from concurrent.futures import ThreadPoolExecutor, wait
    http = client or httpx.Client(timeout=httpx.Timeout(15, connect=8), follow_redirects=True, headers=notice_pdf.UA)
    todo = {u: p for u, p in cached.items() if _att_key(p)}

    def latest(u):
        try:
            r = http.get(u)
            return notice_pdf.find_pdf_links(r.text, str(r.url)) if r.status_code == 200 else None
        except Exception:
            return None
    ex = ThreadPoolExecutor(max_workers=6)
    futs = {u: ex.submit(latest, u) for u in todo}
    wait(list(futs.values()), timeout=budget)
    ex.shutdown(wait=False, cancel_futures=True)
    out = {}
    for u, f in futs.items():
        links = f.result() if f.done() and not f.cancelled() else None
        keys = [_att_key(x) for x in links or [] if _att_key(x)]
        if keys and _att_key(todo[u]) not in keys:
            out[u] = (todo[u], next(x for x in links if _att_key(x)))
    return out


def apply_notice(listings: list[Listing], log: list[str], client=None, previous: Optional[dict] = None,
                 cache: Optional[dict] = None) -> None:
    """공고별로 공고문 PDF 를 한 번 읽어 같은 공고의 주택형 전체에 반영한다.
    이번에 못 읽으면 (1) 공고문 보관 기록(cache: 공고번호 → 읽은 값) (2) 지난 실행 결과(previous) 순으로 지난 값을 쓴다.
    직전 실행에서 공고가 잠깐 빠졌다 돌아와도 보관 기록으로 되살린다 (2026-09-30 강변역 사례)."""
    previous = previous or {}
    cache = {} if cache is None else cache
    groups: dict[str, list[Listing]] = {}
    for L in listings:
        if L.url:
            groups.setdefault(L.url, []).append(L)
    import time
    from concurrent.futures import ThreadPoolExecutor, wait
    start = time.monotonic()
    # 이미 같은 읽기 규칙(PARSER_VERSION)으로 읽은 공고문은 다시 받지 않는다 (공고문은 바뀌지 않고, 받기·읽기가 가장 오래 걸린다)
    fresh = {url for url, Ls in groups.items() if cache.get(Ls[0].id.split("-")[0], {}).get("v") == PARSER_VERSION}
    if feature_on("chatbot_notice"):   # 청약봇 공고문 조각이 없는 공고는 한 번 다시 읽는다 (기능: chatbot_notice)
        from . import notice_chunks
        fresh = {u for u in fresh if notice_chunks.has(groups[u][0].id.split("-")[0])}
    if fresh and feature_on("notice_recheck"):   # 보관 기록이 있어도 청약홈 첨부가 바뀌었으면(정정 공고·다시 올림) 다시 읽는다
        _chk = {u: cache[groups[u][0].id.split("-")[0]].get("notice_pdf") for u in fresh}
        changed = recheck_attachments(_chk, client)
        log.append(f"[공고문·정정 확인] 보관 기록 공고 {len(_chk)}건 중 청약홈 첨부 {sum(1 for p in _chk.values() if _att_key(p))}건 확인 · 바뀜 {len(changed)}건")
        for u, (old, new) in changed.items():
            fresh.discard(u)
            log.append(f"[공고문·정정] {groups[u][0].name}: 청약홈 첨부가 바뀌어 다시 읽어요 ({_att_key(old)} → {_att_key(new)})")
    else:
        changed = {}
    ex = ThreadPoolExecutor(max_workers=6)
    futs = {url: ex.submit(_fetch_text, url, Ls[0], client) for url, Ls in groups.items() if url not in fresh}
    before = {groups[u][0].id.split("-")[0]: dict((cache.get(groups[u][0].id.split("-")[0]) or {}).get("found") or {}) for u in changed}
    wait(list(futs.values()), timeout=NOTICE_BUDGET_SEC)
    ex.shutdown(wait=False, cancel_futures=True)
    log.append(f"[시간] 공고문 {len(groups)}건 중 새로 읽기 {len(futs)}건 {time.monotonic() - start:.0f}초 (보관 기록 사용 {len(fresh)}건)")
    for url, Ls in groups.items():
        nid = Ls[0].id.split("-")[0]
        if url in fresh:
            text, msg, pdf = None, "보관 기록", cache[nid].get("notice_pdf")
            found = dict(cache[nid]["found"])
        else:
            f = futs[url]
            if not f.done() or f.cancelled():
                text, msg, pdf = None, "시간 제한으로 이번 실행에서는 읽지 못했어요", None
            else:
                try:
                    text, msg, pdf = f.result()
                except Exception as e:
                    text, msg, pdf = None, f"읽기 실패: {e.__class__.__name__}", None
            if not text:   # 받기 실패(청약홈 첨부 주소가 바뀌는 등)면 저장해 둔 원문 사본으로 읽는다 — 같은 공고문을 앞서 받아 옮긴 글 (2026-10-02 2026000438 'URL was not found')
                arch = next((d / f"{nid}.txt" for d in (ROOT / "evidence" / "notices", ROOT / "evidence" / "qa" / "notices") if (d / f"{nid}.txt").exists()), None)
                if arch:
                    text, msg = arch.read_text(encoding="utf-8"), f"{msg[:120]} → 저장해 둔 원문 사본({arch.relative_to(ROOT)})으로 읽음"
                    pdf = pdf or (cache.get(nid) or {}).get("notice_pdf") or Ls[0].notice_pdf
            found = notice_pdf.parse_notice(text) if text else {}
            alt_text = notice_pdf.ALT_TEXT.get(pdf or "") if text else None
            if alt_text and feature_on("pdf_dual_read"):   # 두 번째 도구로 놓친 값 채우기·다른 값 대조 (기능: pdf_dual_read)
                for n_ in notice_pdf.merge_alt(found, notice_pdf.parse_notice(alt_text)):
                    log.append(f"[공고문·보완] {Ls[0].name}: 두 번째 읽기 도구로 {n_}")
            if text and feature_on("loose_read"):   # 엄격하게(두 도구) 읽고도 비어 있는 항목만, 띄어쓰기를 무시하고 다시 읽어 채운다 (기능: loose_read, app/loose_read)
                from . import loose_read
                for src in (text, alt_text if feature_on("pdf_dual_read") else None):
                    if not src:
                        continue
                    try:
                        lo = loose_read.parse_notice(src)
                    except Exception:
                        continue
                    got = loose_read.fill_notice(found, {k: lo[k] for k in lo.get("loose") or []} | {"quotes": lo.get("quotes") or {}})
                    if got:
                        if "residence_duty" in got:
                            found.pop("duty_silent", None)   # merge_alt 와 같게: 거주의무를 읽었으면 '공고문에 말이 없음' 표시는 뺀다
                        found["loose"] = sorted(set(found.get("loose") or []) | set(got))
                        log.append(f"[공고문·느슨 읽기] {Ls[0].name} ({nid}): 띄어쓰기를 무시하고 읽어 채운 항목 " + ", ".join(f"{k}={found[k]!r}" for k in got))
            if text and feature_on("complex_size"):
                cx = notice_pdf.parse_complex(text)
                if cx:
                    found["complex"] = cx
            log.append(f"[공고문] {Ls[0].name}: {msg} → {found or '추출 없음'}")
            for c in found.get("conflicts") or []:
                log.append(f"[공고문·불일치] {Ls[0].name}: {c} — 원문을 사람이 확인해야 해요")
            if text:   # 공고문 대조용 원문 숫자 (기능: notice_crosscheck) — 판정에는 쓰지 않는다
                found["facts"] = notice_pdf.notice_facts(text, {L.id.split("-", 1)[1].strip(): round((L.price or 0) * 10000) for L in Ls})
            if text and feature_on("chatbot_notice"):
                from . import notice_chunks
                try:
                    notice_chunks.write(nid, Ls[0].name, pdf, text)
                except Exception as e:
                    log.append(f"[청약봇] 공고문 조각 저장 실패 {nid}: {e.__class__.__name__}")
            if text and found:
                cache[nid] = {"name": Ls[0].name, "found": found, "notice_pdf": pdf, "v": PARSER_VERSION}
                if nid in before:   # 정정 공고: 바뀐 값을 남긴다 (근거 문장·대조용 숫자 칸은 빼고)
                    diff = [k for k in sorted(set(before[nid]) | set(found)) if k not in ("quotes", "facts", "conflicts") and before[nid].get(k) != found.get(k)]
                    log.append(f"[공고문·정정] {Ls[0].name}: 다시 읽은 값 " + (f"바뀜 {', '.join(diff)}" if diff else "변화 없음"))
        if not text and url not in fresh:
            prev = previous.get(Ls[0].id)
            if cache.get(nid, {}).get("found"):
                found, pdf = dict(cache[nid]["found"]), cache[nid].get("notice_pdf")
                log.append(f"[공고문] {Ls[0].name}: 이번엔 못 읽어 보관해 둔 공고문 값을 써요 → { {k: v for k, v in found.items() if k != 'facts'} }")
            elif prev and prev.get("from_notice"):
                found, pdf = _from_previous(prev)
                log.append(f"[공고문] {Ls[0].name}: 이번엔 못 읽어 지난 실행에서 공고문으로 읽은 값을 유지해요 → {found}")
            elif "시간 제한" not in msg:   # 한 번도 못 읽은 공고문은 운영자 알림(이슈)으로 — 2026-10-02 여의재 1단지처럼 조용히 놓치지 않게
                log.append(f"[경고] 공고문을 읽지 못한 공고: {Ls[0].name} ({nid}) — {msg[:160]}")
        if text:   # 못 읽은 항목은 원문 문장을 남겨 규칙을 근거 있게 고친다
            for key, word in (("rewin_years", "재당첨"), ("need_head", "무주택세대"), ("balance", "입주지정기간")):
                if key not in found:
                    for sn in notice_pdf.snippets(text, word):
                        log.append(f"[공고문·원문] {Ls[0].name} ({word}): …{sn}…")
        if feature_on("complex_size") and "complex" not in found:   # 보관 기록으로 읽은 공고(새로 받지 않음)는 청약봇 공고문 조각 글에서 읽는다
            from . import notice_chunks
            cx = notice_pdf.parse_complex(text or notice_chunks.text_of(nid))
            if cx:
                found["complex"] = cx
                if nid in cache:
                    cache[nid].setdefault("found", {})["complex"] = cx
        NOTICE_FACTS[nid] = found.get("facts")
        ai_hints = None   # 기능 ai_read_sale — 아래 주택형 반복에서 한 번만 구한다(거주의무는 주택형에 값을 넣은 뒤에야 못 읽었는지 안다)
        labels = {"need_head": "세대주 요건", "price_cap": "분양가상한제", "residence_duty": "실거주 의무",
                  "balance": "잔금일", "ext": "발코니 확장비", "rewin_years": "재당첨 제한",
                  "account_months": "1순위 가입기간", "deposit_count": "납입 인정 횟수", "residence": "거주 지역 요건", "mc_quota": "다자녀 지역 배정", "schedule": "접수 일정", "pub_limits": "공공 일반공급 소득·자산", "score_ratio": "가점제·추첨제 비율", "resale": "전매 제한", "youth": "청년 특별공급 기준", "pay_ratio": "계약금 비율"}
        for L in Ls:
            L.notice_pdf = pdf
            L.from_notice = [labels[k] for k in found if k in labels and not (k == "ext" and len(Ls) != 1)
                             and not (k == "residence" and not feature_on("residence_v2"))
                             and not (k == "mc_quota" and not feature_on("mc_quota"))
                             and not (k == "schedule" and not feature_on("notice_schedule"))
                             and not (k == "pub_limits" and not feature_on("pub_general_limits"))
                             and not (k == "score_ratio" and not feature_on("region_first_score"))
                             and not (k == "resale" and not feature_on("resale_limit"))
                             and not (k == "youth" and not (feature_on("youth_special") and not (found["youth"] or {}).get("partial")))
                             and not (k == "pay_ratio" and not feature_on("contract_from_notice"))]
            if "need_head" in found:
                L.need_head = found["need_head"]
            if "price_cap" in found:
                L.price_cap = found["price_cap"]
            if (found.get("residence_duty") or 0) > 0 and "토지임대부" in (L.name or ""):
                # 토지임대부 분양주택은 수도권이 아니어도 거주의무가 붙는다(「주택법」제57조의2) — 공고문이 적은 기간을 그대로 쓴다
                # (2026000434·435 제주 삼도이동 토지임대부: 공고문 '거주의무 최초 입주가능일 5년 「주택법」제57조의2' 를 0 으로 덮던 것, 2026-11-02 주간 원문 대조)
                # 토지임대부가 아니면 예전처럼 지역 규칙이 먼저 — 공고문 읽기가 '1년 거주의무 없음'·다른 지역 규칙 인용을 기간으로 잘못 읽어도 막는다(다른 눈 검토 11-05)
                L.residence_duty = found["residence_duty"]
            elif not (L.capital and L.price_cap):
                L.residence_duty = 0            # 공고문에 기간이 없으면: 거주의무는 수도권 분양가상한제 주택에만 있다
            elif "residence_duty" in found:
                L.residence_duty = found["residence_duty"]
            elif L.residence_duty == 0:
                L.residence_duty = None
            L.duty_silent = bool(found.get("duty_silent")) and L.residence_duty is None   # 모름의 이유: 공고문에 거주의무가 아예 없음
            L.notice_conflicts = list(found.get("conflicts") or [])
            if ai_hints is None:
                ai_hints = _ai_sale_hints(nid, found, text, L, log)
            L.notice_ai = {k: v for k, v in ai_hints.items() if not (k == "residence_duty" and L.residence_duty is not None)} or None
            L.duty_from = found.get("duty_from") if (L.residence_duty or 0) > 0 else None
            if feature_on("notice_quotes"):   # 값마다 근거 원문 문장 — 화면에 실제로 쓴 값(from_notice)만
                L.notice_quotes = {QUOTE_LABELS[k]: v for k, v in (found.get("quotes") or {}).items()
                                   if k in QUOTE_LABELS and (QUOTE_LABELS[k] in L.from_notice or (k == "duty_from" and L.duty_from))
                                   and not (k == "residence_duty" and L.residence_duty != found.get("residence_duty"))} or None
            if "balance" in found:
                L.balance = found["balance"]
            if "pay_ratio" in found:   # 공고문 분양대금 비율 — 데이터로는 늘 남기고, 계산(contract_rate·mid_rate)에는 스위치가 켜졌을 때만 (기능 contract_from_notice)
                L.pay_ratio, L.contract_split = found["pay_ratio"], found.get("contract_split")
                if feature_on("contract_from_notice"):
                    L.contract_rate, L.mid_rate = found["pay_ratio"]["contract"], found["pay_ratio"]["mid"]
            if "ext" in found and len(Ls) == 1:
                L.ext = found["ext"]
            if "account_months" in found and feature_on("account_rules"):
                L.account_months = found["account_months"]
            if "deposit_count" in found and feature_on("public_deposit"):
                L.deposit_count = found["deposit_count"]
            if "residence" in found and feature_on("residence_v2"):
                L.residence = found["residence"]
            if "mc_quota" in found and feature_on("mc_quota"):
                L.mc_quota = found["mc_quota"]
            if "pub_limits" in found and feature_on("pub_general_limits"):
                L.pub_limits = found["pub_limits"]
            lr = found.get("land_rent")
            if lr and L.land_lease and feature_on("land_lease_value") and L.area:   # 이 주택형 전용면적(정수) 칸의 월 토지임대료
                L.land_rent, L.land_rent_rate = lr["by_area"].get(str(int(L.area))), lr["rate"]
                if L.land_rent:
                    L.from_notice.append("토지임대료")
                    q = (found.get("quotes") or {}).get("land_rent")
                    if q and feature_on("notice_quotes"):
                        L.notice_quotes = {**(L.notice_quotes or {}), "토지임대료": q}
            st = found.get("sp_table") or {}
            ty = L.id.split("-", 1)[1].strip()
            if L.category == "remainder" and ty in st and feature_on("resupply_special"):   # 청약홈이 주지 않는 재공급 특별공급 세대수 (2026930036 등 공고문 공급대상 표)
                L.special_units = {**{k: 0 for k in ("newborn", "newlywed", "first", "multichild", "elder", "agency", "relocated", "youth", "etc")}, **st[ty]}
                L.from_notice.append("특별공급 세대수 (재공급)")
            if L.category == "remainder" and feature_on("resupply_special") and feature_on("resupply_scale_check"):
                resupply_scale(L, found, [x for x in Ls if x.category == "remainder"])
            if feature_on("complex_size"):   # 단지 총세대·동 수·나홀로 3상태 (청약봇 V2 STEP 0-2). 못 읽으면 '확인 불가'로 남긴다
                c = found.get("complex")
                L.complex = ({**{k: c[k] for k in ("households", "buildings")}, "single": notice_pdf.single_status(c), "status": "확인", "src": "모집공고문 공급규모", "quote": c.get("quote")}
                             if c else {"households": None, "buildings": None, "single": "unknown", "status": "확인 불가", "src": None})
            if "score_ratio" in found and feature_on("region_first_score"):
                L.score_ratio = found["score_ratio"]
            if feature_on("region_first_score") and feature_on("score_ratio_law"):
                score_ratio_law(L, log)
            if "schedule" in found and feature_on("notice_schedule"):
                L.schedule = found["schedule"]
                sp = found["schedule"].get("special")
                if sp and not L.special_apply:      # 청약홈 API 가 특별공급 날짜를 안 준 공고만 공고문 날짜로 채운다
                    L.special_apply, L.special_apply_end = sp
            if "rewin_years" in found:
                n = found["rewin_years"]
                L.limits = [x for x in L.limits if x[0] != "재당첨 제한"]
                L.limits.insert(0, ("재당첨 제한", f"{n}년" if n else "없음"))
            L.limits = [x for x in L.limits if x[0] != "실거주 의무"]
            duty = L.residence_duty
            L.limits.append(("실거주 의무", "공고문 확인" if duty is None else (f"{duty}년" if duty else "없음")))
            if "youth" in found and feature_on("youth_special") and not found["youth"].get("partial"):   # 소득·자산 둘 다 읽은 것만
                L.youth = found["youth"]
            if "resale" in found and feature_on("resale_limit"):   # 전매제한 (2026-10-05 사용자 '6 진행') — 꺼지면 이전처럼 줄 없음
                L.resale = found["resale"]
                L.limits = [x for x in L.limits if x[0] != "전매 제한"]
                L.limits.append(("전매 제한", resale_text(found["resale"], L.winner, date.today())))


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    import calendar
    return date(d.year + y, m + 1, min(d.day, calendar.monthrange(d.year + y, m + 1)[1]))


def resale_text(rs: dict, winner: Optional[str], today: date) -> str:
    """전매제한 한 줄 (화면 '당첨되면 걸리는 제약' 값 칸이라 짧게 — 자세한 문장은 '공고문 문장'). 끝나는 날은 기준일(최초 당첨자 발표일,
    없으면 이번 당첨자 발표일)에 기간을 더한 날로 계산한 것이라 '~'로 적는다"""
    if rs.get("forbidden"):
        return "전매 불가(환매만)"
    if rs.get("none"):
        return "없음"
    if rs.get("passed"):   # '등기일까지 적용됐으나 현재 도과'(2026910262)처럼 지난 것을 먼저
        return "이미 지남"
    if rs.get("until_reg"):
        return "등기 때까지"
    n = rs.get("months")
    span = None if n is None else (f"{n // 12}년" if n % 12 == 0 else f"{n}개월")
    base = rs.get("base")
    start = base if base and re.match(r"\d{4}-\d\d-\d\d$", base) else winner
    end = _add_months(date.fromisoformat(start), n) if (start and n) else None
    if rs.get("passed") or (end and end <= today):
        return "이미 지남"
    if span is None:
        return "공고문 확인"
    if rs.get("registration"):
        return f"{span}(등기 시 풀림)"
    return f"{span} (~{end.strftime('%y.%m.%d')})" if end else span


def _still_listed(x: dict, today: date) -> bool:
    """지난 결과의 주택형이 오늘도 목록에 남아 있어야 하는지 (iter_open_listings 와 같은 기준: 발표 후 KEEP_AFTER_WINNER_DAYS 일까지)."""
    from .sources.applyhome import KEEP_AFTER_WINNER_DAYS
    winner, end = x.get("winner"), x.get("apply_end") or x.get("apply")
    keep = (date.fromisoformat(winner) + timedelta(days=KEEP_AFTER_WINNER_DAYS)).isoformat() if winner else end
    return bool(keep) and keep >= today.isoformat()


SP_KEYS = ("newborn", "newlywed", "first", "multichild", "elder", "agency", "relocated", "youth", "etc")


def resupply_scale(L, found: dict, group: list) -> Optional[str]:
    """재공급 공급규모 문장(notice_pdf.parse_resupply_scale)으로 공급대상 표 값을 대조하고, 표를 못 읽었으면 문장으로 채운다 (기능 resupply_scale_check).
    대조: 이 공고 주택형들의 표 값 유형별 합 = 문장 유형별 세대 — 다르면 notice_conflicts(화면 '데이터 확인 필요').
    채우기(표 없음): ① 문장에 일반공급만 있고 그게 전부(특공 0) → 모든 주택형 특공 0 ② 주택형이 하나뿐 → 문장 유형별 세대 그대로.
    주택형이 여럿인데 표가 없으면 어느 주택형 몫인지 모르므로 채우지 않는다. 반환: 한 일('대조 일치'·'대조 불일치'·'문장으로 채움') 또는 None"""
    sc = found.get("supply_scale")
    if not sc or sc.get("special_total") is None:
        return None
    st = found.get("sp_table") or {}
    tys = [x.id.split("-", 1)[1].strip() for x in group]
    if st and all(t in st for t in tys):
        sums = {}
        for t in tys:
            for k, v in st[t].items():
                if k != "total" and v:
                    sums[k] = sums.get(k, 0) + v
        want = {k: v for k, v in sc["special"].items() if v}
        if (want and sums != want) or sum(sums.values()) != sc["special_total"]:
            msg = f"재공급 특별공급 세대수: 공급규모 문장 {sc['special_total']}세대{want or ''} ↔ 공급대상 표 합 {sum(sums.values())}세대{sums or ''} — 공고문 확인"
            if msg not in L.notice_conflicts:
                L.notice_conflicts.append(msg)
            return "대조 불일치"
        return "대조 일치"
    ty = L.id.split("-", 1)[1].strip()
    if ty in st:
        return None
    if sc["special_total"] == 0:
        L.special_units = {**{k: 0 for k in SP_KEYS}, "total": 0}
    elif len(tys) == 1 and sc["special"] and sum(sc["special"].values()) == sc["special_total"]:
        L.special_units = {**{k: 0 for k in SP_KEYS}, **sc["special"], "total": sc["special_total"]}
    else:
        return None
    L.from_notice.append("특별공급 세대수 (재공급·공급규모 문장)")
    if feature_on("notice_quotes"):
        L.notice_quotes = {**(L.notice_quotes or {}), "특별공급 세대수": "…" + sc["quote"] + "…"}
    return "문장으로 채움"


def keep_previous(prev_rows: list, today: date) -> list:
    """공고를 0건 받아 지난 결과를 유지할 때도 보관 기간이 지난 주택형은 뺀다 (restore_missing_category 와 같은 기준).
    2026-10-06 00:03·10-08 00:27 자정 수집이 0건을 받아 지난 결과를 통째로 다시 써서, 발표 후 14일이 지난 공고 1·13개가 화면에 남음
    → 불변식 '보관 기간 지난 공고가 목록에 남음' → 전체 '베타 참고용' (경고 이력 evidence/qa/warn-history.json)."""
    dated = lambda x: x.get("winner") or x.get("apply_end") or x.get("apply")
    return [x for x in prev_rows if not dated(x) or _still_listed(x, today)]   # 날짜가 없어 보관 기간을 모르는 줄은 지우지 않는다 (추측으로 빼지 않음)


def restore_missing_category(out: list, prev_rows: list, today: date, log: list[str]) -> int:
    """한 유형(일반분양·무순위)만 0건으로 오면 수집 실패로 보고 그 유형의 지난 결과를 유지한다.
    2026-10-01 00:59 실행에서 청약홈이 무순위를 0건 줘 접수 중인 무순위 공고(강변역 등)가 목록에서 사라진 문제.
    실제로 0건일 수 있는 경우(지난 결과의 그 유형 공고가 모두 발표 후 보관 기간을 지남)는 되살리지 않는다."""
    got = {L.category for L in out}
    restored = 0
    for cat in ("general", "remainder"):
        if cat in got:
            continue
        keep = [x for x in prev_rows if x.get("category") == cat and _still_listed(x, today)]
        if not keep:
            continue
        ok = []
        for x in keep:
            try:
                ok.append(Listing(**x))
            except Exception as e:
                log.append(f"[경고] 지난 {cat} 결과 복원 실패 {x.get('name')} {x.get('unit')}: {e.__class__.__name__}")
        out.extend(ok)
        restored += len(ok)
        name = {"general": "일반분양", "remainder": "무순위·잔여세대"}[cat]
        log.append(f"[경고] 청약홈에서 {name} 공고를 0건 받았어요. 아직 접수·발표 중인 지난 결과 {len(ok)}건이 있어 수집 실패로 보고 그대로 유지해요")
    return restored


def no_supply(raw: dict) -> bool:
    """이번 공고에서 공급하는 세대가 0인 주택형 (기능: gen_none, 2026-10-02). 청약홈 일반공급 세대수 0 이고 특별공급 합계도 0 이면 신청할 세대가 없다
    (예: 2026000414 인천계양 A6 59C·77C — 공고문 공급표상 전 세대가 사전청약 당첨자 몫). 특별공급 세대수를 모르는 공고(무순위·재공급)는 빼지 않는다."""
    if not feature_on("gen_none") or raw.get("category") != "general":
        return False
    sp = raw.get("special_units") or {}
    return raw.get("households") == 0 and sp.get("total") == 0


# 청약홈 공고 목록을 공고일 기준 며칠 전까지 받을지. 화면에 남기는 기간(접수 중이거나 당첨자 발표 뒤 14일, applyhome.KEEP_AFTER_WINNER_DAYS)보다 길어야 한다.
# 2026-10-31: 60일이던 때 2026000414 인천계양 A6 공공분양(공고 08-31, 당첨자 발표 뒤 14일이 아직 안 지남)이 공고일 61일째에 목록에서 빠져
# 공고 누락 점검(tools/qa/coverage, 200일)이 '화면에 없는 공고 1'로 검증 현황을 실패시킴. LH 공공분양은 공고 → 발표가 길어 넉넉히 120일
NOTICE_LOOKBACK_DAYS = 120


def run(dry_run: bool = False, today: Optional[date] = None, read_notices: bool = True) -> list[Listing]:
    today = today or date.today()
    since = (today - timedelta(days=NOTICE_LOOKBACK_DAYS)).isoformat()
    from . import market as MK
    MK.BALANCE = feature_on("market_complex_balance")   # 한 단지 몫 상한 (2026-10-31, app/market.mid_low) — 꺼져 있으면 지금 계산 그대로
    ah = ApplyhomeClient()
    rt = RtmsClient()
    log: list[str] = []
    out: list[Listing] = []
    import time
    t0 = time.monotonic()
    raws = list(iter_open_listings(ah, today.isoformat(), since))
    state = {"applyhome_zero": False, "rtms_all_failed": False}   # 기능 collect_retry — 예비 예약 실행이 다시 돌지 정하는 값 (data/collect-state.json)
    if not raws and feature_on("collect_retry") and not dry_run:
        # 2026-12-22 (운영자 '12/21·12/22 아침 청약홈 0건 — 원인을 찾아 고쳐 줘'): 청약홈 API 가 HTTP 200 에 totalCount=0 으로 답한 것 — 잠깐이면 넘어가게 기다렸다 다시 받는다
        for i, wait_s in enumerate(RETRY_WAITS, 1):
            time.sleep(wait_s)
            try:
                raws = list(iter_open_listings(ah, today.isoformat(), since))
            except Exception as e:
                log.append(f"[재시도] 청약홈 {i}번째 다시 받기 실패 {e.__class__.__name__}")
                continue
            log.append(f"[재시도] 청약홈 0건 → {wait_s}초 뒤 {i}번째 다시 받기: {len(raws)}건")
            if raws:
                break
    state["applyhome_zero"] = not raws
    t1 = time.monotonic()
    months = months_back(today, R.MARKET_MONTHS)
    lawd_cache = LC.load()
    lawds = {LC.lawd_for(r["address"], lawd_cache, r.get("area_code_nm")) for r in raws if r.get("price")}
    keys = [(k, l, ym) for l in sorted(x for x in lawds if x) for k in ("trade", "presale", "rent") for ym in months]
    if keys and hasattr(rt, "probe"):
        k0 = sorted(keys)[0]
        pr = rt.probe(k0[1], max(k[2] for k in keys))
        if len(pr) > 1 or "실패" in pr[0]:
            log.extend(f"[실거래 오류·진단] {x}" for x in pr)
        if all("실패" in x for x in pr) and feature_on("collect_retry") and not dry_run:
            # 2026-12-22 (12/18·12/21 아침 '성공 0건'): 세 크기 모두 연결 시간 초과(ConnectTimeout) — 국토부 API 가 잠깐 안 받은 것. 기다렸다 다시 찔러 본다
            for i, wait_s in enumerate(RETRY_WAITS, 1):
                time.sleep(wait_s)
                pr = rt.probe(k0[1], max(k[2] for k in keys))
                log.append(f"[재시도] 실거래 {wait_s}초 뒤 {i}번째 다시 확인: {pr[-1]}")
                if not all("실패" in x for x in pr):
                    break
    pf = rt.prefetch(keys, budget_sec=MARKET_BUDGET_SEC)
    log.append(f"[시간] 공고 {len(raws)}건 {t1 - t0:.0f}초 · 실거래 요청 {pf['total']}건 {pf['seconds']:.0f}초 "
               f"(성공 {pf['done']}, 실패 {pf['failed']}, 시간 초과로 생략 {pf['skipped']})")
    for msg, n in pf.get("errors", []):
        log.append(f"[실거래 오류] {n}건: {msg}")
    state["rtms_all_failed"] = bool(pf["total"]) and pf["done"] == 0
    if not dry_run and feature_on("collect_retry"):
        try:
            DATA.parent.mkdir(parents=True, exist_ok=True)
            (DATA.parent / "collect-state.json").write_text(json.dumps(state), encoding="utf-8")
        except Exception:
            pass
    if getattr(rt, "err_sample", None):
        log.append(f"[실거래 오류·응답] {rt.err_sample}")
    if rt.all_empty():   # 2026-11-28: 응답은 왔는데 전 지역 매매·분양권·전월세가 모두 0건 — 조회 실패로 보고 보관 시세를 쓴다 (market_fallback)
        rt.mark_failed("실거래가 API 가 전 지역 거래 0건으로 답해 조회 실패로 처리했어요")
        log.append(f"[경고·시세] 실거래 응답 {pf['done']}건이 모두 거래 0건 — 조회 실패로 처리 (지난 조회값 사용)")
    for raw in raws:
        if no_supply(raw):
            log.append(f"[제외] {raw.get('name')} {raw.get('house_ty') or raw.get('unit')}: 이번 공고 공급 세대 0 (일반 0·특별 0) — 목록에서 뺌")
            continue
        try:
            L = build_listing(raw, rt, today, lawd_cache)
        except Exception as e:  # 한 공고가 실패해도 나머지는 진행
            log.append(f"[건너뜀] {raw.get('name')} {raw.get('unit')}: {e}")
            continue
        if L:
            out.append(L)
    market_fallback(out, today, log)
    prev_rows: list = []
    try:
        prev_rows = json.loads(notify.PREVIOUS.read_text(encoding="utf-8"))
    except Exception:
        pass
    prev = {x["id"]: x for x in prev_rows}
    if out and prev_rows and feature_on("market_drop_check"):   # 기능 market_drop_check (2026-12-02) — 꺼져 있으면 예전 그대로
        market_drop_check(out, prev_rows, log)
    if out and prev_rows:
        restore_missing_category(out, prev_rows, today, log)
    if not out and prev_rows:
        # 청약홈 API 가 일시적으로 빈 목록을 돌려주면(2026-09-30 00시대 실제 발생) 서비스가 비지 않게 지난 결과를 유지한다
        kept = keep_previous(prev_rows, today)
        log.append(f"[경고] 청약홈에서 공고를 0건 받았어요. 일시적인 문제일 수 있어 지난 결과({len(prev_rows)}건 중 보관 기간 안 {len(kept)}건)를 그대로 둬요")
        from .sources.applyhome import ENDPOINTS
        for cat in ("general", "remainder"):   # 원인 확인용: 날짜 필터 없이 / 있이 받은 건수
            for label, extra in (("필터 없이", {}), (f"공고일 {since} 이후", {"cond[RCRIT_PBLANC_DE::GTE]": since})):
                try:
                    j = ah._get(ENDPOINTS[cat][0], perPage=1, **extra)
                    log.append(f"[경고·확인] {cat} {label}: totalCount={j.get('totalCount')} matchCount={j.get('matchCount')} "
                               f"첫 공고={[(d.get('HOUSE_NM'), d.get('RCRIT_PBLANC_DE')) for d in j.get('data', [])]}")
                except Exception as e:
                    log.append(f"[경고·확인] {cat} {label}: 실패 {e.__class__.__name__} {e}")
        for l in log:
            print(l)
        if not dry_run:
            DATA.parent.mkdir(parents=True, exist_ok=True)
            DATA.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
            RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
            RUN_LOG.write_text(f"실행: {today.isoformat()} · 공고 0건 받음 → 지난 결과 {len(kept)}건 유지\n\n" + "\n".join(log) + "\n",
                               encoding="utf-8")
        return []
    if read_notices:
        try:
            cache = _load_cache(NOTICE_CACHE)
            # 처음 한 번: 지난 결과에서 공고문 값을 보관 기록으로 옮긴다
            for x in prev.values():
                n = x["id"].split("-")[0]
                if n not in cache and x.get("from_notice"):
                    f0, pdf0 = _from_previous(x)
                    if f0:
                        cache[n] = {"name": x.get("name"), "found": f0, "notice_pdf": pdf0}
            apply_notice(out, log, previous=prev, cache=cache)
            if not dry_run:
                live = {L.id.split("-")[0] for L in out}
                NOTICE_CACHE.write_text(json.dumps({k: v for k, v in cache.items() if k in live}, ensure_ascii=False, indent=1,
                                                   sort_keys=True), encoding="utf-8")
        except Exception as e:
            log.append(f"[공고문] 전체 실패: {e}")
        on = feature_on
        try:
            if on("competition"):
                cmpet.apply_competition(out, log, today.isoformat())
                if on("sp_competition"):
                    cmpet.apply_sp_competition(out, log, today.isoformat())
        except Exception as e:
            log.append(f"[경쟁률] 전체 실패: {e}")
        try:
            if on("area_competition"):
                hist = cmpet.update_history(ah, out, log, today, special=on("sp_competition"))
                cmpet.attach_area_comps(out, hist, today)
                if on("sp_competition"):
                    cmpet.attach_area_sp(out, hist, today)
                if not dry_run:
                    cmpet.save_history(hist)
        except Exception as e:
            log.append(f"[지난 경쟁률] 전체 실패: {e}")
        try:
            geo.apply_geo(out, log, previous=prev, probe=not dry_run, geocode_on=on("naver_map"), nearby_on=on("nearby"),
                          lawd_cache=lawd_cache)
            if not dry_run:
                LC.save(lawd_cache)
            refill_market(out, rt, today, lawd_cache, log)
        except Exception as e:
            log.append(f"[위치] 전체 실패: {e}")
        if feature_on("market_nearby"):   # 같은 구 대신 가까운 곳(같은 동 → 반경 1·1.5·2km)부터 시세 비교 (2026-10-28, app/market_nearby.py)
            try:
                from . import market_nearby
                market_nearby.apply(out, rt, today, lawd_cache, log, save=not dry_run)
            except Exception as e:
                log.append(f"[시세·가까운 곳] 전체 실패 — 같은 구 기준 그대로: {e.__class__.__name__} {e}")
    log += market_diag_lines()
    log += [f"[실거래가 경고] {m}" for m in sorted(RTMS_ERRORS)]
    # 실제 응답 필드 기록 (필터·기능을 추가하기 전에 근거로 쓴다)
    for name, keys in RAW_KEYS.items():
        log.append(f"[응답 필드] {name}: {', '.join(keys)}")
    from .sources import rtms as _rtms
    if _rtms.SEEN_FIELDS:
        log.append(f"[응답 필드] 실거래(매매·분양권·전월세): {', '.join(sorted(_rtms.SEEN_FIELDS))}")
    try:
        for name, keys in probe_fields(ah).items():
            log.append(f"[응답 필드·미수집] {name}: {', '.join(keys)}")
    except Exception as e:
        log.append(f"[응답 필드·미수집] 확인 실패: {e}")

    log += validate.run_checks(out, today)
    if feature_on("notice_crosscheck"):
        try:
            from . import crosscheck
            log += crosscheck.run(out, NOTICE_FACTS)
        except Exception as e:
            log.append(f"[검증·공고문 불일치] 공고문 대조 실행 실패: {e}")
    try:   # 데이터 확인 전수검증 — 원인별로 나눠 공고문 못 읽음·대조 문제는 운영자 알림 (2026-10-20)
        from .check_audit import audit
        log += audit(out)[1]
    except Exception as e:
        log.append(f"[경고·전수검증] 실행 실패: {e}")
    lines = summary(out)
    cfg = notify.load_config()
    if not dry_run:   # 예전 ntfy 알림(ntfy_alerts)은 2026-10-01 정리로 삭제, 알림은 웹 푸시만
        if feature_on("web_push") or cfg.get("push_preview"):   # 웹 푸시 (기능: web_push) — 알림 서버(push/worker.js)가 구독자별로 골라 보낸다. 미리보기는 미리보기 링크로 켠 구독자만 있어 보내도 된다
            try:
                from . import webpush
                log += webpush.run(out, notify.load_previous_ids(), today, cfg)
            except Exception as e:
                log.append(f"[경고] 웹푸시 실행 실패: {e}")
    for l in log:
        print(l)
    if not dry_run:
        DATA.parent.mkdir(parents=True, exist_ok=True)
        DATA.write_text(json.dumps([l.model_dump() for l in out], ensure_ascii=False, indent=1), encoding="utf-8")
        RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
        RUN_LOG.write_text(f"실행: {today.isoformat()} · 공고 {len(out)}건\n\n" + "\n".join(lines + [""] + log) + "\n",
                           encoding="utf-8")
        print(f"저장: {DATA} ({len(out)}건)")
        if out:   # 유효한 공고를 받았을 때만 '마지막 정상 갱신' 시각을 바꾼다 (2026-10-01 00시 0건 실행에서도 갱신 시각이 바뀐 문제)
            from zoneinfo import ZoneInfo
            from datetime import datetime
            FRESH.parent.mkdir(parents=True, exist_ok=True)
            FRESH.write_text(datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M") + "\n", encoding="utf-8")
    return out


def summary(listings: list[Listing]) -> list[str]:
    lines = []
    for L in sorted(listings, key=lambda L: (["lotto", "consider", "flat", "pass", "unknown"].index(grade(L)["grade"]), L.name)):
        g = grade(L)
        m = "" if g["lo"] is None else f"마진 {g['lo']:+.2f}~{g['hi']:+.2f}억"
        head = "세대주" if L.need_head else "세대구성원"
        lines.append(f"{g['name']:<5} {L.name} {L.unit} · {L.sigungu or L.region} · 분양가 {L.price:.2f}억 {m} · {head}")
    for l in lines:
        print(l)
    return lines


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    run(dry_run=ap.parse_args().dry_run)
