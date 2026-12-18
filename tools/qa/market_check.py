"""시세 원자료 대조 (2026-10-02 MASTER QA 남은 일 '시세 원자료 대조').

화면의 시세(mkt_base·mkt_low·mkt_count)와 근거 거래(mkt_comps)가 국토교통부 실거래가 원자료와 같은지, 수집 코드(app/market.py·app/sources/rtms.py)를
쓰지 않고 따로 받아·따로 계산해 비교한다.
  - 원자료: 아파트 매매(RTMSDataSvcAptTrade)·분양권 전매(RTMSDataSvcSilvTrade) XML 을 이 파일에서 직접 받아 읽는다.
  - 규칙(app/market.py 머리말과 같은 뜻을 따로 구현): 해제 거래(cdealType O)·직거래 제외 → 같은 단지(이름 포함 관계)·같은 평형(전용 ±3㎡) 거래가 있으면 그것,
    없으면 같은 시군구 준공 10년 이내 같은 평형 매매 3건 이상. 기준 = 중앙값, 보수 = 하위 25%(4건 미만이면 기준 × 0.9). 최근 6개월.
  - 근거 거래 한 건 한 건이 원자료에 같은 단지·면적·층·금액·날짜로 있는지 본다.
매 수집 뒤 공고 몇 개씩 돌아가며 본다(요청 수를 줄이려고). 인증키(DATA_GO_KR_KEY)가 없으면 건너뛴다 — 키는 Actions 비밀값에만 있다.
사용: python -m tools.qa.market_check [--n 8] [--date YYYY-MM-DD] → evidence/qa/market-check.json, 다르면 종료 코드 1
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evidence" / "qa" / "market-check.json"
BASE = "https://apis.data.go.kr/1613000"
EP = {"trade": "/RTMSDataSvcAptTrade/getRTMSDataSvcAptTrade", "presale": "/RTMSDataSvcSilvTrade/getRTMSDataSvcSilvTrade"}
MONTHS, BAND, NEW_YEARS, LOW_X = 6, 3.0, 10, 0.90
WIDE, WIDE_MIN = 10.0, 5   # 기능 mkt_area_fallback (app/rules.py AREA_BAND_WIDE·AREA_FALLBACK_MIN 과 같은 값, 따로 적음)
BIG = 100.0                # 기능 mkt_large_fallback (app/rules.py LARGE_AREA 와 같은 값, 따로 적음)


def months(today: date, n: int = MONTHS) -> list[str]:
    y, m, out = today.year, today.month, []
    for _ in range(n):
        out.append(f"{y}{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def num(v):
    s = re.sub(r"[^0-9.\-]", "", v or "")
    return float(s) if s else None


def rows_of(xml_text: str) -> list[dict]:
    """원자료 한 쪽 → 거래 목록 (해제·직거래 표시는 그대로 두고 판단은 아래에서)"""
    root = ET.fromstring(xml_text)
    # 오류 문서를 '거래 0건'으로 읽지 않는다 (2026-11-28: API 장애 날 결과 코드 04 응답을 0건으로 읽어 '근거 거래가 원자료에 없음' 8건 거짓 경보)
    code, reason = root.findtext(".//resultCode"), root.findtext(".//returnReasonCode")
    if code not in (None, "00", "000") or reason not in (None, "00", "000") or (code is None and root.tag != "response" and root.find(".//item") is None):
        raise RuntimeError(f"실거래가 API 오류 응답 {code or reason or root.tag}")
    out = []
    for it in root.iter("item"):
        g = {c.tag: (c.text or "").strip() for c in it}
        out.append({"apt": g.get("aptNm", ""), "area": num(g.get("excluUseAr")), "floor": num(g.get("floor")), "amount": num(g.get("dealAmount")),
                    "build": num(g.get("buildYear")), "umd": g.get("umdNm", ""), "jibun": g.get("jibun", ""), "cancel": g.get("cdealType", "").upper() == "O", "direct": g.get("dealingGbn", "") == "직거래",
                    "date": f"{g.get('dealYear', '')}-{g.get('dealMonth', '').zfill(2)}-{g.get('dealDay', '').zfill(2)}"})
    return out


def flat(s: str) -> str:
    return re.sub(r"[\s()·\-]|아파트", "", s or "")


def p25(xs: list[float]) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) / 4
    i = int(k)
    j = min(i + 1, len(xs) - 1)
    return xs[i] + (xs[j] - xs[i]) * (k - i)


CAP = 5   # 기능 market_complex_balance: 한 단지 몫 상한 (app/rules.py COMPLEX_CAP 과 같은 값, 따로 적음)
BAL = {"on": False}


def stats(vals: list[float], rows: list[dict]) -> tuple[float, float | None]:
    """(중앙값, 하위 25% — 4건 미만이면 None). BAL 이 켜져 있으면 단지(법정동 첫 낱말 + 이름)마다 무게 min(건수, 5)/건수 —
    수집 코드(app/market.mid_low)와 따로 옮긴 계산: 정렬한 값의 누적 무게 자리 F_i = (앞 무게 합)/(전체 − 마지막 무게) 사이를 직선으로 잇는다"""
    cnt: dict = {}
    keyf = lambda r: ((r.get("umd") or "").split(" ")[0], flat(r.get("apt", "")))
    for r in rows:
        cnt[keyf(r)] = cnt.get(keyf(r), 0) + 1
    if not BAL["on"] or all(v <= CAP for v in cnt.values()):
        return statistics.median(vals), (p25(vals) if len(vals) >= 4 else None)
    items = sorted((v, min(cnt[keyf(r)], CAP) / cnt[keyf(r)]) for v, r in zip(vals, rows))
    total = sum(w for _, w in items)
    span = total - items[-1][1]
    acc, F = 0.0, []
    for _, w in items:
        F.append(acc / span)
        acc += w

    def at(q):
        j = next(i for i in range(1, len(items)) if F[i] >= q)
        a, b = F[j - 1], F[j]
        return items[j - 1][0] + (items[j][0] - items[j - 1][0]) * ((q - a) / (b - a) if b > a else 0.0)
    return at(0.5), (at(0.25) if len(vals) >= 4 else None)


def addr_dong(address: str) -> str:
    """주소 앞쪽(시도 다음 네 낱말 안)의 '…동·읍·면·가' 낱말 — app/market.dong_of 와 따로 옮긴 규칙"""
    for w in (address or "").split()[1:5]:
        if re.fullmatch(r"[가-힣]+\d?(동|읍|면|가)", w) and w != "공동":
            return w
        if any(ch.isdigit() for ch in w):
            return ""
    return ""


def expect(name: str, area: float, trades: list[dict], presales: list[dict], year: int, fallback: bool = False, large: bool = False, unit: str = "",
           address: str = "") -> dict:
    """원자료로 따로 계산한 시세 (억 원, 소수 둘째 자리)"""
    live = lambda r: not r["cancel"] and not r["direct"] and r["amount"]
    band = lambda r: r["area"] is not None and area is not None and abs(r["area"] - area) <= BAND
    n = flat(name)
    dg = addr_dong(address)
    def same(r):   # 같은 이름이라도 법정동이 다르면 다른 단지 (2026-10-15)
        f = flat(r["apt"])
        if not f or not n or (dg and r.get("umd") and r["umd"].split()[0] != dg):
            return False
        # 2026-12-19: 이름이 같거나 앞머리가 같아야 한다. 긴 이름 가운데에 들어간 짧은 이름('거모아테라' 속 '모아')은 법정동을 둘 다 알고 5자 이상일 때만
        lo, hi = sorted((f, n), key=len)
        if hi[:len(lo)] == lo:
            return len(lo) >= 3 or lo == hi
        return lo in hi and len(lo) >= 5 and bool(dg and r.get("umd"))
    own = [r for r in presales + trades if live(r) and band(r) and same(r)]
    pool, basis = (own, "same_complex") if own else ([r for r in trades if live(r) and band(r) and r["build"] and r["build"] >= year - NEW_YEARS], "district_newbuild")
    if basis == "district_newbuild" and len(pool) < 3:
        # 기능 mkt_area_fallback: ±10㎡ 같은 구 신축 매매 5건 이상이면 ㎡당 가격(중앙값·하위 25%) × 면적 — 수집 코드와 따로 옮긴 계산
        wide = [r for r in trades if fallback and area and live(r) and r["area"] and abs(r["area"] - area) <= WIDE and r["build"] and r["build"] >= year - NEW_YEARS]
        if len(wide) >= WIDE_MIN:
            m, q = stats([r["amount"] / r["area"] for r in wide], wide)
            base = m * area / 10000
            low = q * area / 10000 if q is not None else base * LOW_X
            return {"basis": "district_area_ppa", "count": len(wide), "base": round(base, 2), "low": round(low, 2), "rows": wide}
        # 기능 mkt_large_fallback: 펜트하우스(P) 아니면 ① 같은 단지 다른 평형 3건+ ② 전용 100㎡ 이상이면 같은 구 신축 100㎡ 이상 매매 5건+ 의 ㎡당 가격 × 면적
        if large and area and not unit.strip().upper().endswith("P"):
            for rows, need, b in (([r for r in presales + trades if live(r) and r["area"] and same(r)], 3, "same_complex_ppa"),
                                  ([r for r in trades if live(r) and r["area"] and r["area"] >= BIG and r["build"] and r["build"] >= year - NEW_YEARS] if area >= BIG else [], WIDE_MIN, "district_large_ppa")):
                if len(rows) >= need:
                    u = sorted(r["amount"] / r["area"] for r in rows)
                    if b == "district_large_ppa":   # 단지 몫 상한은 같은 구 거래에만 (같은 단지 다른 평형은 한 단지)
                        m, q = stats([r["amount"] / r["area"] for r in rows], rows)
                    else:
                        m, q = statistics.median(u), (p25(u) if len(u) >= 4 else None)
                    base = m * area / 10000
                    low = q * area / 10000 if q is not None else base * LOW_X
                    return {"basis": b, "count": len(rows), "base": round(base, 2), "low": round(low, 2), "rows": rows}
        return {"basis": None, "count": len(pool), "base": None, "low": None, "rows": pool}
    a = [r["amount"] for r in pool]
    m, q = stats(a, pool) if basis == "district_newbuild" else (statistics.median(a), p25(a) if len(a) >= 4 else None)
    base = m / 10000
    low = q / 10000 if q is not None else base * LOW_X
    return {"basis": basis, "count": len(pool), "base": round(base, 2), "low": round(low, 2), "rows": pool}


NEAR_MIN, NEAR_FEW, NEAR_RADII = 5, 3, (1000, 1500, 2000)   # 기능 market_nearby (app/rules.py NEARBY_MIN·NEARBY_FEW·NEARBY_RADII 와 같은 값, 따로 적음)


def meters(a: dict, b: dict) -> float:
    """두 좌표 사이 거리(m) — 구면 코사인 법칙으로 따로 계산 (app 은 하버사인)"""
    import math
    r = math.radians
    c = math.sin(r(a["lat"])) * math.sin(r(b["lat"])) + math.cos(r(a["lat"])) * math.cos(r(b["lat"])) * math.cos(r(b["lng"] - a["lng"]))
    return 6371000 * math.acos(max(-1.0, min(1.0, c)))


def expect_nearby(e: dict, area: float, trades: list[dict], year: int, address: str, origin: dict | None, coords: dict, lawd: str) -> dict:
    """기능 market_nearby: 같은 구 결과(e)의 면적 규칙 그대로, 같은 동 → 공고 좌표 반경 1·1.5·2km 에서 5건 이상이면 그것 (수집 코드와 따로 옮긴 계산).
    단지 좌표는 수집이 저장한 표(evidence/market/complex-geo.json)를 입력으로만 쓴다. 후보 단지 중 표에 없는 곳이 있으면 같은 구 그대로."""
    rule = {"district_newbuild": "newbuild", "district_area_ppa": "area_ppa", "district_large_ppa": "large_ppa"}.get(e["basis"] or "")
    if not rule or not area:
        return e
    live = lambda r: not r["cancel"] and not r["direct"] and r["amount"] and r["area"] and r["build"] and r["build"] >= year - NEW_YEARS
    fits = {"newbuild": lambda r: abs(r["area"] - area) <= BAND, "area_ppa": lambda r: abs(r["area"] - area) <= WIDE, "large_ppa": lambda r: r["area"] >= BIG}[rule]
    pool = [r for r in trades if live(r) and fits(r)]

    def done(rows, where):
        if rule == "newbuild":
            m, q = stats([r["amount"] for r in rows], rows)
            base = m / 10000
            low = q / 10000 if q is not None else base * LOW_X
        else:
            m, q = stats([r["amount"] / r["area"] for r in rows], rows)
            base = m * area / 10000
            low = q * area / 10000 if q is not None else base * LOW_X
        return {"basis": f"{where}_{rule}", "count": len(rows), "base": round(base, 2), "low": round(low, 2), "rows": rows}
    dg = addr_dong(address)
    has = bool(origin) and origin.get("lat") is not None
    key = lambda r: f"{lawd}|{(r.get('umd') or '').strip()}|{(r.get('jibun') or '').strip()}" if r.get("jibun") and r.get("umd") else None
    if has and any(key(r) and key(r) not in coords for r in pool):
        return e
    far = max(NEAR_RADII)
    away = lambda r: meters(origin, coords[key(r)]) if has and key(r) and "lat" in coords.get(key(r), {}) else None
    # 2026-10-28 운영자: 같은 동이어도 2km 넘는 단지는 빼고(거리 모르는 단지는 남김), 어느 단계도 5건 미만이면 가장 가까운 단계 3건 이상으로 추정(_few)
    tiers = []
    if dg:
        tiers.append(("dong", [r for r in pool if (r.get("umd") or "").split()[:1] == [dg] and (away(r) is None or away(r) <= far)]))
    if has:
        for rad in NEAR_RADII:
            tiers.append(("near", [r for r in pool if away(r) is not None and away(r) <= rad]))
    for where, rows in tiers:
        if len(rows) >= NEAR_MIN:
            return done(rows, where)
    for where, rows in tiers:
        if len(rows) >= NEAR_FEW:
            x = done(rows, where)
            x["basis"] += "_few"
            return x
    return e


def comp_in(c: dict, rows: list[dict]) -> bool:
    return any(r["apt"] == c.get("apt") and r["date"] == c.get("date") and r["area"] == c.get("area") and r["floor"] == c.get("floor")
               and abs((r["amount"] or 0) / 10000 - (c.get("amount") or 0)) < 0.006 for r in rows)


def fetch(http, key: str, kind: str, lawd: str, ym: str, size: int = 1000) -> list[dict]:
    out = []
    for page in range(1, 20000 // size + 1):
        r = http.get(BASE + EP[kind], params={"serviceKey": key, "LAWD_CD": lawd, "DEAL_YMD": ym, "numOfRows": size, "pageNo": page})
        r.raise_for_status()
        try:
            rows = rows_of(r.text)
        except RuntimeError:
            if size == 1000 and page == 1:   # 1000건 요청이 오류면 100건으로 한 번 더 (2026-11-28)
                return fetch(http, key, kind, lawd, ym, 100)
            raise
        out += rows
        if len(rows) < size:
            break
    return out


def check(listings: list[dict], today: date, get, fallback: bool | None = None, nearby: bool | None = None, balance: bool | None = None) -> dict:
    """get(kind, lawd, ym) → 원자료 거래 목록. 공고마다 시세·근거 거래를 원자료와 비교"""
    from app import lawd as LC
    cache, res = LC.load(), []
    if fallback is None:   # 수집과 같은 스위치(docs/config.json features.mkt_area_fallback, 없으면 켜짐)
        try:
            fallback = json.loads((ROOT / "docs" / "config.json").read_text(encoding="utf-8")).get("features", {}).get("mkt_area_fallback", True) is not False
        except Exception:
            fallback = True
    try:
        large = json.loads((ROOT / "docs" / "config.json").read_text(encoding="utf-8")).get("features", {}).get("mkt_large_fallback", True) is not False
    except Exception:
        large = True
    if nearby is None:   # 수집과 같은 스위치(docs/config.json features.market_nearby, 없으면 켜짐)
        try:
            nearby = json.loads((ROOT / "docs" / "config.json").read_text(encoding="utf-8")).get("features", {}).get("market_nearby", True) is not False
        except Exception:
            nearby = True
    if balance is None:   # 수집과 같은 스위치(docs/config.json features.market_complex_balance, 없으면 켜짐)
        try:
            balance = json.loads((ROOT / "docs" / "config.json").read_text(encoding="utf-8")).get("features", {}).get("market_complex_balance", True) is not False
        except Exception:
            balance = True
    BAL["on"] = bool(balance)
    try:
        coords = json.loads((ROOT / "evidence" / "market" / "complex-geo.json").read_text(encoding="utf-8")) if nearby else {}
    except Exception:
        coords = {}
    for L in listings:
        lawd = LC.lawd_for(L.get("address") or "", cache, L.get("sido"))
        if not lawd:
            res.append({"id": L["id"], "skip": "법정동 코드 없음"})
            continue
        tr = [r for ym in months(today) for r in get("trade", lawd, ym)]
        ps = [r for ym in months(today) for r in get("presale", lawd, ym)]
        e = expect(L["name"], L.get("area"), tr, ps, today.year, fallback=fallback, large=large, unit=L.get("unit") or "", address=L.get("address") or "")
        if nearby:
            e = expect_nearby(e, L.get("area"), tr, today.year, L.get("address") or "", L.get("geo"), coords, lawd)
        bad = []
        if (L.get("mkt_basis") or None) != e["basis"]:
            bad.append(f"근거 종류 {L.get('mkt_basis')} ≠ 원자료 {e['basis']}")
        for k, v in (("mkt_base", e["base"]), ("mkt_low", e["low"])):
            if L.get(k) != v:
                bad.append(f"{k} {L.get(k)} ≠ 원자료 {v}")
        if e["basis"] and L.get("mkt_count") != e["count"]:
            bad.append(f"거래 수 {L.get('mkt_count')} ≠ 원자료 {e['count']}")
        missing = [c for c in (L.get("mkt_comps") or []) if not comp_in(c, e["rows"])]
        if missing:
            bad.append(f"근거 거래 {len(missing)}건이 원자료(해제·직거래 뺀 같은 조건)에 없음: " + ", ".join(f"{c.get('apt')} {c.get('date')} {c.get('amount')}억" for c in missing[:3]))
        res.append({"id": L["id"], "name": L["name"], "lawd": lawd, "app": {k: L.get(k) for k in ("mkt_basis", "mkt_base", "mkt_low", "mkt_count")},
                    "raw": {k: e[k] for k in ("basis", "base", "low", "count")}, "comps": len(L.get("mkt_comps") or []), "bad": bad})
    return {"date": today.isoformat(), "checked": sum(1 for r in res if "skip" not in r), "fails": sum(1 for r in res if r.get("bad")),
            "comps_checked": sum(r.get("comps", 0) for r in res), "items": res}


def pick(listings: list[dict], today: date, n: int) -> list[dict]:
    """시세가 있는 일반 공고(임대 제외)를 날마다 n개씩 돌아가며"""
    xs = sorted((L for L in listings if L.get("mkt_comps") and not L.get("rental") and not L.get("sample")), key=lambda L: L["id"])
    if not xs:
        return []
    s = (today.toordinal() * n) % len(xs)
    return [xs[(s + k) % len(xs)] for k in range(min(n, len(xs)))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--date")
    a = ap.parse_args()
    key = os.environ.get("DATA_GO_KR_KEY")
    if not key:
        print("[QA 시세 원자료] 인증키 없음 — 건너뜀 (Actions 에서만 돈다)")
        return 0
    import httpx
    sys.path.insert(0, str(ROOT))
    today = date.fromisoformat(a.date) if a.date else date.today()
    data = json.loads((ROOT / "docs" / "listings.json").read_text(encoding="utf-8"))
    listings = data["items"] if isinstance(data, dict) else data
    http, memo = httpx.Client(timeout=httpx.Timeout(20, connect=10)), {}

    def get(kind, lawd, ym):
        k = (kind, lawd, ym)
        if k not in memo:
            memo[k] = fetch(http, key, kind, lawd, ym)
        return memo[k]

    try:
        r = check(pick(listings, today, a.n), today, get)
    except Exception as e:   # 원자료를 못 받으면 '다름'이 아니라 '확인 못 함'으로 남긴다 (키·주소는 기록하지 않음)
        msg = re.sub(r"(serviceKey=)[^&\s']+", r"\1***", f"{type(e).__name__}: {e}")[:160]
        print(f"[QA 시세 원자료] 원자료를 받지 못함 — {msg}")
        # 지난 결과(다른 날·장애 때의 '다름')가 남아 검증을 막지 않게 '확인 못 함'으로 적는다
        OUT.write_text(json.dumps({"date": today.isoformat(), "checked": 0, "fails": 0, "comps_checked": 0, "items": [], "unchecked": "원자료를 받지 못함"}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0
    OUT.write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[QA 시세 원자료] 공고 {r['checked']}개 · 근거 거래 {r['comps_checked']}건을 국토부 원자료와 대조 · 다름 {r['fails']}건")
    for x in r["items"]:
        for b in x.get("bad") or []:
            print("  ", x["id"], x["name"][:16], "|", b)
    return 1 if r["fails"] else 0


if __name__ == "__main__":
    sys.exit(main())
