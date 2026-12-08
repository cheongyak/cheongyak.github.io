"""공고 위치(좌표)와 주변 입지.

- 좌표: 네이버 클라우드 플랫폼(NCP) Maps Geocoding. 키는 GitHub Secrets
  NCP_MAPS_CLIENT_ID / NCP_MAPS_CLIENT_SECRET 에만 둔다. 키가 없으면 이 단계는 건너뛴다.
  분양 주소는 '○○동 일원 (○○지구 A-4블록)'처럼 지번이 없는 경우가 많아
  (1) 지번·도로명까지 (2) 동·읍·면까지 순서로 찾고, 어느 쪽으로 찾았는지(precision)를 남긴다.
  못 찾으면 좌표를 만들지 않는다 (추측 좌표 금지).
- 주변 입지: OpenStreetMap(Overpass API)의 역·학교 위치로 공고 좌표에서의 직선거리를 잰다.
  도보 시간은 직선거리 × 1.3 ÷ 분당 67m 로 계산한 추정치다.
- 한 번 구한 값은 지난 실행 결과(docs/listings.json)에서 재사용한다 (주소가 같을 때).
"""
from __future__ import annotations

import math
import os
import re
import time
from typing import Optional

import httpx

from . import region as RG

GEOCODE_URL = "https://maps.apigw.ntruss.com/map-geocode/v2/geocode"
OVERPASS_URLS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
                 "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
GEO_SOURCE = "네이버 클라우드 플랫폼 Geocoding"
NEARBY_SOURCE = "OpenStreetMap"
STATION_RADIUS_M = 2000
SCHOOL_RADIUS_M = 1500
GEO_BUDGET_SEC = 240      # 주변 입지 조회에 쓰는 최대 시간
KOREA = (33.0, 39.0, 124.0, 132.0)   # 위도 최소·최대, 경도 최소·최대


def keys() -> Optional[tuple[str, str]]:
    cid, sec = os.environ.get("NCP_MAPS_CLIENT_ID"), os.environ.get("NCP_MAPS_CLIENT_SECRET")
    return (cid, sec) if cid and sec else None


_LOT = re.compile(r"산?\d+(?:-\d+)?(?:번지)?")
_STOP = re.compile(r"^(일원|일대|외|및)$|블록$|BL$|지구$|단지$|[A-Za-z]+\d")
_ADMIN_END = re.compile(r"(동|읍|면|리|\d가)$")


# 도로명 뒤에 건물번호가 붙어 적힌 꼴 '장현천로155' → '장현천로 155'. '을지로3가'(동 이름)·'중앙로12번길'·'테헤란로7길'은 그대로
_ROAD_NUM = re.compile(r"([가-힣\d]*[가-힣][로길])(\d+(?:-\d+)?)(?![\d가번로]|[가-힣]?길)")
_ADMIN_HEAD = re.compile(r"^[가-힣]{1,4}(시|군|구)$")


def address_queries(address: str) -> list[tuple[str, str]]:
    """공고 주소 → [(검색어, 정밀도)] (정확한 것부터).
    본문 주소로 검색어를 못 만들면 괄호 안 주소('(인천광역시 검단구 이음4로 101)'·'(내동 495번지 외)')로 한 번 더 만든다 (2026-12-07)."""
    base = RG.norm_city(RG.main_address(address))   # '화성특례시' → '화성시' (네이버 지오코딩이 특례시 이름을 못 찾음)
    out = _queries(re.sub(r"\([^)]*\)", " ", base))
    if out:
        return out
    # 괄호 안: 시·도로 시작하면 그대로, 아니면 본문 앞쪽 시·도·시군구를 붙인다 (동·지번·도로명이 있을 때만 검색어가 생김)
    head = []
    for i, t in enumerate(base.split()):
        if (i == 0 and RG.sido_of(t)) or (i > 0 and _ADMIN_HEAD.match(t) and not re.search(r"(지구|도시)$", t)):
            head.append(t)
        else:
            break
    for inner in re.findall(r"\(([^)]*)\)", base):
        inner = inner.strip()
        if not inner:
            continue
        rest = inner.split()
        if any(re.fullmatch(r"\d+동", t) for t in rest):   # '(아파트 101동)' 같은 건물 동은 주소가 아님
            continue
        while rest and rest[0] in head:      # '(유성구 용계동 …)' 처럼 본문과 겹치는 시군구는 한 번만
            rest.pop(0)
        if not RG.sido_of(inner) and rest and _ADMIN_HEAD.match(rest[0]) and not re.search(r"(지구|도시)$", rest[0]):
            continue                         # 본문과 다른 시군구가 괄호에 있으면 섞지 않는다
        # 시·도만 있고 시군구가 없는 머리('인천 …')에는 붙이지 않는다 — 같은 동 이름이 다른 구에도 있을 수 있음
        cand = inner if RG.sido_of(inner) else (" ".join(head + rest) if len(head) >= 2 and rest else "")
        out = _queries(cand) if cand else []
        if out:
            return out
    return []


def _queries(s: str) -> list[tuple[str, str]]:
    s = _ROAD_NUM.sub(r"\1 \2", s)
    s = s.split(" 및 ")[0].split(",")[0]
    area: list[str] = []
    lot = None
    for t in s.split():
        if _LOT.fullmatch(t):
            if area:
                lot = t.replace("번지", "")
            break
        if _STOP.search(t):
            break
        area.append(t)
    out = []
    if lot:
        out.append((" ".join(area + [lot]), "exact"))
    last = max((i for i, t in enumerate(area) if _ADMIN_END.search(t)), default=None)
    if last is not None and last >= 1:
        q = " ".join(area[: last + 1])
        if not out or out[0][0] != q:
            out.append((q, "dong"))
    return out


def in_korea(lat: float, lng: float) -> bool:
    return KOREA[0] <= lat <= KOREA[1] and KOREA[2] <= lng <= KOREA[3]


def geocode(address: str, sido: Optional[str], http: httpx.Client, key: tuple[str, str]) -> tuple[Optional[dict], str]:
    """(좌표 dict 또는 None, 기록 메시지)."""
    tried = []
    for q, precision in address_queries(address):
        r = http.get(GEOCODE_URL, params={"query": q},
                     headers={"x-ncp-apigw-api-key-id": key[0], "x-ncp-apigw-api-key": key[1], "Accept": "application/json"})
        if r.status_code != 200:
            return None, f"Geocoding 응답 {r.status_code}: {r.text[:120]}"
        body = r.json()
        addrs = body.get("addresses") or []
        tried.append(f"'{q}' {len(addrs)}건")
        if not addrs:
            continue
        a = addrs[0]
        lat, lng = float(a["y"]), float(a["x"])
        found = a.get("jibunAddress") or a.get("roadAddress") or ""
        if not in_korea(lat, lng):
            tried.append("국내 범위 밖이라 버림")
            continue
        if sido and RG.sido_of(found) and RG.sido_of(found) != sido:
            tried.append(f"시·도가 달라 버림 ({found})")
            continue
        return ({"lat": round(lat, 6), "lng": round(lng, 6), "precision": precision, "query": q,
                 "matched": found, "source": GEO_SOURCE}, " · ".join(tried))
    return None, " · ".join(tried) or "검색어를 만들지 못했어요"


def _dist_m(lat1, lng1, lat2, lng2) -> int:
    p = math.pi / 180
    a = (math.sin((lat2 - lat1) * p / 2) ** 2
         + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lng2 - lng1) * p / 2) ** 2)
    return int(round(12742000 * math.asin(math.sqrt(a))))


def walk_min(m: int) -> int:
    return max(1, round(m * 1.3 / 67))


def overpass_query(lat: float, lng: float) -> str:
    c = f"{lat},{lng}"
    return (f"[out:json][timeout:25];("
            f'node["railway"="station"](around:{STATION_RADIUS_M},{c});'
            f'node["public_transport"="station"]["subway"="yes"](around:{STATION_RADIUS_M},{c});'
            f'nwr["amenity"="school"](around:{SCHOOL_RADIUS_M},{c});'
            f");out center tags;")


SCHOOL_KINDS = ("초등학교", "중학교", "고등학교")


def parse_nearby(elements: list[dict], lat: float, lng: float) -> list[dict]:
    """Overpass 결과 → 가까운 역(최대 2곳)과 초·중·고 각각 가장 가까운 한 곳."""
    stations: dict[str, dict] = {}
    schools: dict[str, dict] = {}
    for e in elements:
        t = e.get("tags") or {}
        name = (t.get("name:ko") or t.get("name") or "").strip()
        y = e.get("lat", (e.get("center") or {}).get("lat"))
        x = e.get("lon", (e.get("center") or {}).get("lon"))
        if not name or y is None or x is None:
            continue
        d = _dist_m(lat, lng, float(y), float(x))
        if t.get("amenity") == "school":
            kind = next((k for k in SCHOOL_KINDS if name.endswith(k)), None)
            if kind and d <= SCHOOL_RADIUS_M and (kind not in schools or d < schools[kind]["m"]):
                schools[kind] = {"kind": kind, "name": name, "m": d, "lat": float(y), "lng": float(x)}
            continue
        if t.get("railway") == "station" or t.get("public_transport") == "station":
            if t.get("station") in ("funicular", "monorail") or t.get("usage") == "freight":
                continue
            label = name if name.endswith("역") else name + "역"
            key = re.sub(r"\s+", "", label)
            if d <= STATION_RADIUS_M and (key not in stations or d < stations[key]["m"]):
                stations[key] = {"kind": "역", "name": label, "m": d, "lat": float(y), "lng": float(x)}
    near = sorted(stations.values(), key=lambda s: s["m"])[:2]
    near += [schools[k] for k in SCHOOL_KINDS if k in schools]
    for n in near:
        n["walk"] = walk_min(n["m"])
    return near


def nearby(lat: float, lng: float, http: httpx.Client) -> tuple[Optional[list[dict]], str]:
    q = overpass_query(lat, lng)
    errs = []
    for url in OVERPASS_URLS:
        host = url.split("/")[2]
        try:
            r = http.post(url, data={"data": q}, timeout=60)
            if r.status_code == 200:
                return parse_nearby(r.json().get("elements") or [], lat, lng), host
            errs.append(f"{host} 응답 {r.status_code}")
        except Exception as e:
            errs.append(f"{host} {e.__class__.__name__}")
    return None, ", ".join(errs)


_ROUND = re.compile(r"((?:추가\s*)?입주자\s*모집\s*공고|불법행위\s*재공급|취소\s*후\s*재공급|계약\s*취소\s*주택|조합원\s*취소분|잔여\s*세대|사후\s*접수|재공급|무순위|잔여)")
SIBLING_MAX_M = 3000   # 동 중심과 같은 단지 정확한 위치가 이보다 멀면 같은 단지로 보지 않는다


def complex_name_key(name: str) -> str:
    """'동탄신도시 금강펜테리움 7차 센트럴파크 불법행위재공급' · '… 센트럴파크(2차)' → 같은 열쇠. 끝 괄호(회차)와 공급 방식 낱말을 뺀다(단지 이름의 '7차'는 남김)."""
    n = re.sub(r"\s*\([^)]*\)\s*$", "", name or "")
    n = _ROUND.sub("", n)
    return re.sub(r"[\s·()]", "", n)


def _households(L) -> Optional[int]:
    c = getattr(L, "complex", None) or {}
    h = c.get("households") if isinstance(c, dict) else None
    return h if isinstance(h, int) and h > 0 else None


def borrow_sibling_geo(groups: dict, found: dict, log: list[str]) -> int:
    """주소가 동까지뿐인 공고(precision dong 또는 못 찾음)는 같은 단지의 다른 공고가 정확한 주소로 찾은 좌표를 쓴다.
    (2026-11-24 운영자 제보: 2026930048 '화성시 신동 동탄2택지개발지구(A57-2블럭)'은 동 중심에서 잰 시세 6.48~6.88억 → 마진없음,
     같은 단지 2026910303 '동탄신리천로8길 17'은 정확한 위치 시세 5.0~5.4억 → 비추천. 같은 집이 공고마다 판정이 갈림)
    같은 단지로 보는 조건(모두): 단지 이름 열쇠가 같음 · 모집공고문 총 세대수가 같음 · 시도가 같음 ·
    동 중심 좌표가 있으면 그 정확한 위치와 SIBLING_MAX_M 안. 반환: 빌려 쓴 공고 수"""
    exact = {}
    for nid, (geo, _) in found.items():
        if geo and geo.get("precision") == "exact" and not geo.get("via"):
            L0 = groups[nid][0]
            exact.setdefault((complex_name_key(L0.name), _households(L0), L0.sido), (nid, geo, L0))
    n = 0
    for nid, (geo, nb) in list(found.items()):
        if geo and geo.get("precision") == "exact":
            continue
        L0 = groups[nid][0]
        hh = _households(L0)
        hit = exact.get((complex_name_key(L0.name), hh, L0.sido)) if hh else None
        if not hit or hit[0] == nid:
            continue
        sid, sgeo, S0 = hit
        if geo and geo.get("lat") is not None and _dist_m(geo["lat"], geo["lng"], sgeo["lat"], sgeo["lng"]) > SIBLING_MAX_M:
            log.append(f"[위치] {L0.name}: 같은 이름·세대수 공고 {sid} 의 위치가 동 중심에서 {SIBLING_MAX_M}m 넘게 떨어져 빌려 쓰지 않음")
            continue
        new = {k: sgeo[k] for k in ("lat", "lng", "matched", "source") if k in sgeo}
        new.update({"precision": "exact", "query": sgeo.get("query"),
                    "via": {"notice": sid, "address": S0.address, "own": geo.get("query") if geo else None}})
        found[nid] = (new, found[sid][1])   # 주변 입지도 그 위치 것
        n += 1
        log.append(f"[위치] {L0.name}: 공고 주소가 {'동까지뿐' if geo else '좌표 없음'}이라 같은 단지 공고 {sid}({S0.address})의 정확한 위치를 씀")
    return n


def apply_geo(listings: list, log: list[str], previous: Optional[dict] = None, http: Optional[httpx.Client] = None,
              probe: bool = False, geocode_on: bool = True, nearby_on: bool = True, lawd_cache: Optional[dict] = None) -> None:
    """공고(주소)별로 한 번 좌표와 주변 입지를 구해 같은 공고의 주택형 전체에 넣는다."""
    previous = previous or {}
    prev_by_notice: dict[str, dict] = {}
    for pid, p in previous.items():
        prev_by_notice.setdefault(pid.split("-")[0], p)
    groups: dict[str, list] = {}
    for L in listings:
        groups.setdefault(L.id.split("-")[0], []).append(L)
    key = keys()
    client = http or httpx.Client(timeout=20, headers={"User-Agent": "cheongyakpass.kr (daily collector)"})
    start = time.monotonic()
    stat = {"exact": 0, "dong": 0, "none": 0, "reused": 0, "nearby": 0}
    found: dict[str, tuple] = {}
    # 1) 좌표: 빠르므로 모든 공고를 먼저 처리한다
    for nid, Ls in groups.items():
        L0 = Ls[0]
        prev = prev_by_notice.get(nid)
        geo = nb = None
        if prev and prev.get("address") == L0.address and prev.get("geo"):
            geo, nb = prev["geo"], prev.get("nearby")
            stat["reused"] += 1
        elif key and geocode_on:
            try:
                geo, msg = geocode(L0.address, L0.sido, client, key)
            except Exception as e:
                geo, msg = None, f"오류 {e.__class__.__name__}"
            log.append(f"[위치] {L0.name}: {'찾음 (' + geo['precision'] + ') ' + geo['matched'] if geo else '못 찾음'} ← {msg}")
        found[nid] = (geo, nb)
    # 1-1) 동 중심뿐인 공고는 같은 단지 다른 공고의 정확한 위치를 쓴다 (2026-11-24, 같은 집이 공고마다 시세·판정이 갈리지 않게)
    stat["borrowed"] = borrow_sibling_geo(groups, found, log)
    geo_sec = time.monotonic() - start
    # 2) 주변 입지: 공용 서버라 느릴 수 있어 시간 제한 안에서만. 못 한 공고는 다음 실행에서 다시 시도한다
    for nid, (geo, nb) in found.items():
        if nearby_on and geo and nb is None and time.monotonic() - start < GEO_BUDGET_SEC:
            nb, msg = nearby(geo["lat"], geo["lng"], client)
            log.append(f"[입지] {groups[nid][0].name}: " + (", ".join(f"{n['name']} {n['m']}m" for n in nb) or "반경 안에 역·학교 없음"
                                                          if nb is not None else f"조회 실패 ({msg})"))
            found[nid] = (geo, nb)
            time.sleep(1)   # Overpass 공용 서버 예의
    # 3) 시군구 코드: 표에 없는 지역(서울·경기·인천 밖)은 좌표로 네이버 역지오코딩 → 법정동 코드 앞 5자리 (다음 실행부터 시세 조회에 씀)
    if key and lawd_cache is not None:
        from . import lawd as LW
        tried, seen = 0, set()
        for nid, (geo, nb) in found.items():
            addr, hint = groups[nid][0].address, groups[nid][0].sido
            k = LW.key_of(addr, hint)
            if not geo or not k or k in seen or LW.lawd_for(addr, lawd_cache, hint) or tried >= 30:
                continue
            seen.add(k)
            tried += 1
            try:
                info, msg = LW.reverse(geo["lat"], geo["lng"], client, key)
            except Exception as e:
                info, msg = None, f"오류 {e.__class__.__name__}"
            if info and LW.matches(addr, info):
                lawd_cache[k] = {"code": info["code"], "legal_code": info["legal_code"], "names": info["names"], "from": groups[nid][0].name}
                log.append(f"[지역코드] {k} = {info['code']} ({info['names']}, 네이버 역지오코딩)")
            else:
                log.append(f"[지역코드] {k}: 못 구함 ({msg if not info else '지역 이름 불일치 ' + info['names']})")
                if "Reverse Geocoding" in msg:  # 권한이 없으면 나머지도 같은 결과라 멈춘다
                    log.append("[지역코드] 역지오코딩 권한이 없어 나머지 지역은 건너뜀")
                    break
        # 표에 있는 지역 몇 곳은 역지오코딩과 같은지 대조해 둔다 (표·역지오코딩 모두의 점검)
        checked = 0
        for nid, (geo, nb) in found.items():
            addr = groups[nid][0].address
            table = LW.RG.lawd_of(LW.RG.sigungu_of(addr))
            if not geo or not table or checked >= 3 or geo.get("precision") != "exact":
                continue
            checked += 1
            try:
                info, msg = LW.reverse(geo["lat"], geo["lng"], client, key)
            except Exception as e:
                info, msg = None, str(e)
            log.append(f"[지역코드·대조] {LW.key_of(addr)}: 표 {table} / 역지오코딩 {info['code'] if info else msg}"
                       + (" 일치" if info and info["code"] == table else " ← 확인 필요" if info else ""))
    for nid, Ls in groups.items():
        geo, nb = found[nid]
        stat[geo["precision"] if geo else "none"] += 1
        stat["nearby"] += nb is not None
        qs = address_queries(Ls[0].address)
        for L in Ls:
            L.geo, L.nearby = geo, nb
            L.map_query = qs[0][0] if qs else Ls[0].address
    if not key:
        log.append("[위치] 네이버 지도 키(NCP_MAPS_CLIENT_ID/SECRET)가 없어 새 좌표는 찾지 않았어요")
        if probe and stat["nearby"] == 0:
            # 키가 들어오기 전에 역·학교 조회가 동작하는지 점검 (서울 광진구 구의동 부근 고정 좌표, 데이터에는 넣지 않음)
            try:
                nb, msg = nearby(37.5402, 127.0858, client)
                log.append("[입지·점검] " + (", ".join(f"{n['name']} {n['m']}m" for n in nb) if nb else f"결과 없음 ({msg})"))
            except Exception as e:
                log.append(f"[입지·점검] 실패: {e.__class__.__name__}")
    log.append(f"[위치] 공고 {len(groups)}건: 정확 {stat['exact']} · 동 기준 {stat['dong']} · 못 찾음 {stat['none']}"
               f" (지난 값 재사용 {stat['reused']}, 같은 단지 공고 위치 {stat.get('borrowed', 0)}) · 주변 입지 {stat['nearby']}건 · 좌표 {geo_sec:.0f}초, 전체 {time.monotonic() - start:.0f}초")
