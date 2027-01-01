"""판정 검증 사례 만들기 (기능: judge_cases) → tests/judge/cases.json

화면의 판정 엔진(docs/index.html)과 **따로** 공고문·법령 표를 그대로 옮긴 계산(이 파일의 oracle)으로 기대값을 정한다.
같은 출처를 서로 다른 코드로 두 번 구현해 결과를 맞춰 보는 방식이라, 한쪽 코드가 틀리면 사례가 깨진다.

출처 (모두 evidence/notices 원문에서 직접 확인한 표):
  - 가점: 2026000103 「가점 산정기준 [별표1]의 2 나목」 무주택기간·부양가족·입주자저축 가입기간 표, 배우자 통장 50%·최대 3점
  - 소득 기준 금액: 2026000414 <표4>·<표5> '도시근로자 가구당 월평균소득액' 3인 이하 7,533,763원 … 8인 11,064,819원 (100%), 9인 이상 1인당 579,278원
  - 공공 특별공급 단계: 2026000414 신생아(100/120·140/150·140/200) 신혼부부·생애최초(100/120·130/140·130/200) 다자녀(120/130·120/200) 노부모(120/130·120/200)
  - 출산가구 완화: 2026000409·414 1명 +10%p, 2명 이상 +20%p, 부동산 237,050·258,600천원, 자동차 49,960·54,510천원
  - 민영 특별공급 단계: 2026000453 신혼부부 100%(맞벌이 120%, 1인 100% 이하)·140%(160%, 1인 140% 이하)·추첨(부동산 3억3,100만원), 생애최초·신생아 130%·160%
  - 예치금: 2026000453 '전용 85㎡ 이하 300·250·200만원' (특별시·부산 / 그 밖의 광역시 / 그 외)
  - 공공 일반공급 60㎡ 이하: 2026000414 '100% 이하(맞벌이 200%)', 2단계 '100%(맞벌이 140%)', 부동산 215,500천원·자동차 45,420천원
  - 신혼희망타운: 2026820010 130%(맞벌이 140%), 총자산 362,000천원(출산 397,000·431,000천원)
  - 공공임대 일반공급: 2026000307 <표4> 가구원수별 금액(1인 4,576,036 · 2인 6,452,897/11,732,540 · 3인 8,168,429/16,336,858 …), 총자산 362,000천원(출산 397,000천원)
  - 거주지: 2026000453 '경기도 광명시 2년 이상 계속 거주자 → 기타지역(수도권)', 2026000414 '인천광역시 → 기타지역(수도권)'
실행: python -m tools.make_judge_cases   (사례를 바꾸면 다시 만들고, tools/judge_check.mjs 로 화면 엔진과 대조)
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "judge" / "cases.json"

BASE100 = [7533763, 8802202, 9326985, 9906263, 10485541, 11064819]   # 2026000414 <표4> 100% (3인 이하~8인)


def amt(n: int, pct: int) -> int:
    b = BASE100[0] if n <= 3 else BASE100[n - 3] if n <= 8 else BASE100[5] + 579278 * (n - 8)
    return (b * pct + 50) // 100   # 공고문 표와 같은 반올림


def months(a: str, b: str) -> int:
    y1, m1, d1 = map(int, a.split("-")); y2, m2, d2 = map(int, b.split("-"))
    return (y2 - y1) * 12 + (m2 - m1) - (1 if d2 < d1 else 0)


def add_years(d: str, n: int) -> str:
    y, m, dd = d.split("-")
    return f"{int(y) + n}-{m}-{dd}"


# ---------- oracle: 가점 ([별표1]) ----------
def minor_months(since: str, birth: str, ref: str) -> int:
    """규칙 제10조⑥ (2024.7.1 시행): 가점 산정 시 '미성년자로서 가입한 2023년 12월 31일 이전의 기간(2년 초과 시 2년)과 2024년 1월 1일 이후의 기간의 합이
    5년을 초과하면 5년만 인정'. 성년 = 만 19세(민법). 성년 뒤 기간은 그대로. 반환: 인정 개월 수"""
    whole = months(since, ref)
    adult = add_years(birth, 19)
    if since >= adult:
        return whole
    end = min(adult, ref)
    before = max(0, months(since, min(end, "2024-01-01"))) if since < "2024-01-01" else 0
    after = max(0, months(max(since, "2024-01-01"), end)) if end > "2024-01-01" else 0
    minor = min(60, min(24, before) + after)
    if minor >= before + after:
        return whole
    return (months(adult, ref) if ref > adult else 0) + minor


def score(p: dict, ref: str) -> list:
    hh_any = p.get("hhHomes") in ("1", "2+")
    # 규칙 제53조 1·5·9호: 세대가 1채만 가졌고 그 집이 소형·저가, 20㎡ 이하, 상속 공유지분이면 무주택
    exc = p.get("hhHomes") != "2+" and p.get("ownExc") in ("small_apt", "small_villa", "tiny", "inherit")
    mine = not exc and (p.get("selfOwn") or (p.get("married") and p.get("spouseOwn")))
    other = not mine and not exc and ((p.get("household") == "parents" and p.get("parentsOwn") and not p.get("parents60")) or (hh_any and p.get("hhOwner") == "other"))
    who = not mine and not exc and hh_any and not p.get("hhOwner") and not (p.get("household") == "parents" and p.get("parentsOwn")) and not p.get("selfOwn") and not (p.get("married") and p.get("spouseOwn"))
    if mine or other:   # 별표1 가목 1) '세대원 모두 주택을 소유하지 않아야 한다' (60세 이상 직계존속 명의는 제53조제6호로 무주택)
        a = 0
    elif who:
        a = None
    else:
        thirty = add_years(p["birth"], 30)
        start = thirty
        if p.get("married") and p.get("marriedOn") and p["marriedOn"] < thirty:
            start = p["marriedOn"]
        if p.get("homeSoldOn") and p["homeSoldOn"] > start:
            start = p["homeSoldOn"]
        if p.get("married") and p.get("spouseSoldOn") and p["spouseSoldOn"] > start:   # 별표1 3) 신청자 또는 배우자
            start = p["spouseSoldOn"]
        if ref < start:
            a = 0
        else:
            y = months(start, ref) // 12
            a = 2 if y < 1 else min(32, 2 + 2 * y)
    b = min(35, 5 + 5 * p["dependents"])
    m = minor_months(p["acctSince"], p["birth"], ref) if p.get("birth") else months(p["acctSince"], ref)
    c = 1 if m < 6 else 2 if m < 12 else min(17, m // 12 + 2)
    if p.get("married") and p.get("spouseAcctSince"):
        sm = months(p["spouseAcctSince"], ref) / 2
        c = min(17, c + (1 if sm < 6 else 2 if sm < 12 else 3))
    return [a, b, c]


PUB = {"newborn": [("우선공급", 100, 120), ("일반공급", 140, 150), ("추첨", 140, 200)],
       "newlywed": [("우선공급", 100, 120), ("일반공급", 130, 140), ("추첨", 130, 200)],
       "first": [("우선공급", 100, 120), ("일반공급", 130, 140), ("추첨", 130, 200)],
       "multichild": [("우선공급 (배점순)", 120, 130), ("추첨", 120, 200)],
       "elder": [("우선공급", 120, 130), ("추첨", 120, 200)]}
MIN = {"newborn": [("우선공급", 130, None), ("일반공급", 160, None)],
       "first": [("우선공급", 130, None), ("일반공급", 160, None)],
       "newlywed": [("우선공급", 100, 120), ("일반공급", 140, 160)]}


def relax_add(p: dict) -> int | None:
    new = p.get("pregnant") is True or (p.get("youngestBirth") or "") >= "2023-03-28"
    if new:
        return 20 if (p.get("kidsMinor") or 0) >= 2 or (p.get("pregnant") is True and p.get("youngestBirth")) else 10
    if (p.get("kidsMinor") == 0 and p.get("pregnant") is False) or ((p.get("kidsMinor") or 0) > 0 and p.get("youngestBirth") and p.get("pregnant") is False):
        return 0
    return None


def relax_range(p: dict) -> tuple[int, int]:
    """[확실한 최소, 가능한 최대] 완화 %p. 공고문 「’23.3.28. 이후 출생한 자녀(태아 포함)가 1명만 있는 경우 10%p, 2명 이상(’23.3.28. 이후 출생한 자녀가 1명이고,
    ’23.3.27. 전 출생한 자녀가 있는 경우 포함)인 경우 20%p」(2026000409 13쪽). 만 19세 이상 자녀는 묻지 않으므로 +10%p 로 확인된 사람도 +20%p 일 수 있다."""
    a = relax_add(p)
    return (0, 20) if a is None else (0, 0) if a == 0 else (a, 20)


def sp_expect(pub: bool, t: str, p: dict, n: int) -> dict:
    y = p["hhIncomeYear"]
    mon = y * 10000 / 12
    dual = bool(p.get("married") and p.get("income", 0) > 0 and p.get("spouseIncome", 0) > 0)
    if pub:
        add = relax_add(p) or 0
        for nm, a, b in PUB[t]:
            if mon <= amt(n, (b if dual else a) + add):
                re_lim = {0: 21550, 10: 23705, 20: 25860}[add]
                car_lim = {0: 4542, 10: 4996, 20: 5451}[add]
                soft = relax_range(p)[1] > add   # 더 큰 완화가 가능하면 <표3> 최대(258,600천원·54,510천원) 안쪽은 '확인 필요'
                re_v, car_v = p.get("realEstate", 0), p.get("carValue", 0)
                if (re_v > re_lim and not (soft and re_v <= 25860)) or (car_v > car_lim and not (soft and car_v <= 5451)):
                    return {"s": "fail"}
                if re_v > re_lim or car_v > car_lim:
                    return {"s": "warn"}
                return {"s": "ok", "stage": nm}
        mx = PUB[t][-1][2 if dual else 1]
        if relax_range(p)[1] > add and mon <= amt(n, mx + 20):
            return {"s": "warn"}
        return {"s": "fail"}
    st = MIN[t]
    selfm, spm = p.get("income", 0) * 10000 / 12, p.get("spouseIncome", 0) * 10000 / 12
    for nm, a, b in st:
        lim = b if (dual and b) else a
        ok = mon <= amt(n, lim)
        if ok and dual and t == "newlywed":
            ok = min(selfm, spm) <= amt(n, a)
        if ok:
            return {"s": "ok", "stage": nm}
    return {"s": "ok", "stage": "추첨"} if p.get("realEstate", 0) <= 33100 else {"s": "fail"}


# 공공임대 특별공급 (2026000307 군포대야미 A-1, 기능 rental_special) — 원문을 손으로 옮긴 표. 화면 코드와 따로.
#  <표5> 가구원수별 퍼센트 금액 (1인~8인, 원). 200% 는 원문 표4 금액이 100%의 2배(3인 16,336,858 = 8,168,429 × 2)
R_T5 = {100: [3813363, 5866270, 8168429, 8802202, 9326985, 9906263, 10485541, 11064819],
        110: [4194699, 6452897, 8985272, 9682422, 10259684, 10896889, 11534095, 12171301],
        120: [4576036, 7039524, 9802115, 10562642, 11192382, 11887516, 12582649, 13277783],
        130: [4957372, 7626151, 10618958, 11442863, 12125081, 12878142, 13631203, 14384265],
        140: [5338708, 8212778, 11435801, 12323083, 13057779, 13868768, 14679757, 15490747],
        150: [5720045, 8799405, 12252644, 13203303, 13990478, 14859395, 15728312, 16597229],
        160: [6101381, 9386032, 13069486, 14083523, 14923176, 15850021, 16776866, 17703710]}
R_T5[200] = [2 * v for v in R_T5[100]]
r_amt = lambda pct, n: R_T5[pct][n - 1]
#  <표4> (표4-3) 3인 이상 [단계, 비율, 외벌이 %, 맞벌이 %] · (표4-2) 2인 [외벌이 %, 맞벌이 %]
R_SP = {"multichild": ([("우선공급 (배점순)", 90, 120, 130), ("추첨", 10, 120, 200)], None),
        "elder": ([("우선공급", 90, 120, 130), ("추첨", 10, 120, 200)], [(130, 140), (130, 200)]),
        "first": ([("우선공급", 70, 100, 120), ("일반공급", 20, 130, 140), ("추첨", 10, 130, 200)], [(110, 130), (140, 150), (140, 200)]),
        "newlywed": ([("우선공급", 70, 100, 120), ("일반공급", 20, 130, 140), ("추첨", 10, 130, 200)], [(110, 130), (140, 150), (140, 200)]),
        "newborn": ([("우선공급", 70, 100, 120), ("일반공급", 20, 140, 150), ("추첨", 10, 140, 200)], [(110, 130), (150, 160), (150, 200)])}
R_KID = {"옛자녀": {"youngestBirth": "2019-01-01"}, "신생아1": {"youngestBirth": "2025-06-01"},
         "새2명옛": {"kidsMinor": 2, "kidsOnDeed": 2, "hhSize": 4, "dependents": 3, "youngestBirth": "2019-01-01"},
         "2인": {"dependents": 1, "kidsMinor": 0, "kidsOnDeed": 0, "youngestBirth": "", "pregnant": False, "hhSize": 2}}


def rental_sp_expect(t: str, p: dict, n: int) -> dict:
    """2026000307: 단계별 소득 기준(첫 단계부터) + 총자산 362,000천원(출산 1명 397,000 · 2명 이상 431,000천원). 소득이 마지막 단계도 넘으면
    출산가구 완화(<표5>, +10·20%p) 가능성이 있으면 '확인 필요', 아니면 '불가'. 총자산은 부동산+금융+기타+자동차−부채."""
    mon = p["hhIncomeYear"] * 10000 / 12
    dual = bool(p.get("married") and p.get("income", 0) > 0 and p.get("spouseIncome", 0) > 0) and n > 1
    names = [x[0] for x in R_SP[t][0]]
    pcts = R_SP[t][1] if n == 2 else [(a, b) for _, _, a, b in R_SP[t][0]]
    stage = next((nm for nm, (a, b) in zip(names, pcts) if mon <= r_amt(b if dual else a, n)), None)
    tot = sum(p.get(k) or 0 for k in ("realEstate", "carValue", "cash", "liquid", "deposit", "townInsurance", "townFinOther", "townOtherAsset")) - (p.get("townDebt") or 0)
    ra = relax_add(p)
    if tot > 36200:
        if ra == 0 or tot > 43100:
            return {"s": "fail"}
        if not (ra and tot <= 39700):
            return {"s": "warn"}
    if stage is None:
        top = pcts[-1][1 if dual else 0]
        return {"s": "warn"} if ra != 0 and mon <= r_amt(100, n) * (top + 20) / 100 else {"s": "fail"}
    return {"s": "ok", "stage": stage}


def main() -> None:
    cases = []
    # 분양 판정 사례의 조건은 '모든 칸을 사용자가 넣은 상태'로 본다 — 기본값 0·아니요 칸(배우자 집·소득, 현금 등)도 넣은 값(_set).
    # 비워 둔 칸을 보는 사례는 profile 에 _set 을 직접 준다 (2026-10-06 기본값 0 칸 점검: 빈칸은 '모름'). 임대(lhrent)는 lh_add 가 따로 정한다
    ZERO_ALL = ["spouseOwn", "spouseIncome", "spouseLoan", "recentWin", "acctAmount", "cash", "liquid", "deposit", "income", "loanMonthly"]
    def add(**c):
        pr = c.get("profile")
        if c.get("fn") != "lhrent" and isinstance(pr, dict) and "_set" not in pr:
            c["profile"] = dict(pr, _set=ZERO_ALL)
        cases.append(c)

    # ---------- 1) 가점 45건 (광명 시티프라디움 2026000453, 공고일 2026-09-18) ----------
    REF = "2026-09-18"
    base = {"selfOwn": False, "married": False, "spouseOwn": False, "dependents": 0, "acctSince": "2020-01-01", "birth": "1990-01-01"}
    grid = [
        {"birth": "1996-09-19"},                                   # 만 30세 전날 → 미혼 0점
        {"birth": "1996-09-18"},                                   # 공고일에 만 30세 → 1년 미만 2점
        {"birth": "1995-09-18"},                                   # 정확히 1년 → 4점
        {"birth": "1995-09-19"},                                   # 1년 하루 모자람 → 2점
        {"birth": "1980-01-01"},                                   # 16년 → 32점(최대)
        {"birth": "1981-09-18"},                                   # 15년 → 32점
        {"birth": "1981-09-19"},                                   # 14년 → 30점
        {"birth": "1998-01-01", "married": True, "marriedOn": "2022-01-01"},   # 30세 전 혼인 → 혼인일부터 4년 → 10점
        {"birth": "1998-01-01", "married": True, "marriedOn": "2026-09-19"},   # 혼인이 공고일 뒤 → 0점
        {"birth": "1990-01-01", "married": True, "marriedOn": "2021-01-01"},   # 30세 뒤 혼인 → 30세(2020-01-01)부터 6년 → 14
        {"birth": "1985-01-01", "homeSoldOn": "2024-01-01"},       # 처분일부터 2년 → 6점
        {"birth": "1985-01-01", "homeSoldOn": "2026-01-01"},       # 처분일부터 1년 미만 → 2점
        {"birth": "1985-01-01", "selfOwn": True},                  # 지금 집 있음 → 0점
        {"birth": "1985-01-01", "married": True, "marriedOn": "2015-01-01", "spouseOwn": True},   # 배우자 집 → 0
        {"birth": "1985-01-01", "married": True, "marriedOn": "2015-01-01", "spouseOwn": False},  # 30세(2015-01-01)=혼인 → 11년 → 24
    ]
    deps = [0, 1, 2, 3, 6, 7]
    accts = ["2026-04-01", "2026-03-18", "2025-09-19", "2025-09-18", "2024-09-18", "2011-09-18", "2005-01-01"]
    i = 0
    for g in grid:
        p = dict(base, **g)
        add(id=f"score-{i:02d}", fn="score", listing="2026000453-059.9742A", profile=p, expect={"parts": score(p, REF)},
            basis="2026000103 가점 산정기준 [별표1]의 2 나목 — 무주택기간"); i += 1
    for d in deps:
        p = dict(base, dependents=d)
        add(id=f"score-{i:02d}", fn="score", listing="2026000453-059.9742A", profile=p, expect={"parts": score(p, REF)},
            basis="2026000103 가점표 — 부양가족 0명 5점, 1명마다 5점, 6명 이상 35점"); i += 1
    for a in accts:
        p = dict(base, acctSince=a)
        add(id=f"score-{i:02d}", fn="score", listing="2026000453-059.9742A", profile=p, expect={"parts": score(p, REF)},
            basis="2026000103 가점표 — 입주자저축 가입기간 6개월 미만 1점 … 15년 이상 17점"); i += 1
    for sa in ["2026-01-01", "2025-09-18", "2025-03-18", "2024-09-18", "2010-01-01"]:
        for own in ["2020-01-01", "2012-01-01"]:
            p = dict(base, married=True, marriedOn="2019-01-01", acctSince=own, spouseAcctSince=sa)
            add(id=f"score-{i:02d}", fn="score", listing="2026000453-059.9742A", profile=p, expect={"parts": score(p, REF)},
                basis="2026000103 배우자 통장 — 가입기간 50%의 점수(6개월 미만 1·1년 미만 2·1년 이상 3), 합계 최대 17점"); i += 1
    for d, a, s in [(3, "2010-01-01", None), (2, "2018-05-05", "2015-05-05"), (4, "2014-02-28", "2026-02-28")]:
        p = dict(base, birth="1984-02-29", married=True, marriedOn="2012-03-01", dependents=d, acctSince=a, spouseAcctSince=s)
        add(id=f"score-{i:02d}", fn="score", listing="2026000453-059.9742A", profile=p, expect={"parts": score(p, REF)},
            basis="2026000103 가점표 — 세 항목 합계 (윤년 생일 포함)"); i += 1

    # ---------- 2) 공공 특별공급 소득 단계 (인천계양 A6 2026000414, 3인 가구) ----------
    pub_base = {"homeSido": "인천", "homeSigun": "계양구", "sidoOwnSince": "2015-01-01", "sidoSince": "2015-01-01", "areaSince": "2015-01-01",
                "household": "head", "headSince": "2015-01-01", "selfOwn": False, "married": True, "marriedOn": "2023-05-01", "spouseOwn": False,
                "acctType": "all", "acctSince": "2014-01-01", "acctAmount": 1500, "acctCount": 30, "acctPaid": 1500, "hhHomes": "0",
                "win5y": False, "recentWin": False, "everWin": "none", "birth": "1990-03-01", "dependents": 2, "kidsMinor": 1, "youngestBirth": "2025-06-01",
                "pregnant": False, "hhSize": 3, "kidsOnDeed": 1, "eldersOnDeed": 0, "spouseIncome": 0, "realEstate": 0, "carValue": 1000,
                "hhNeverOwned": True, "taxYears5": True, "elder65": True}
    kidvars = {"신생아1": {"youngestBirth": "2025-06-01"}, "옛자녀": {"youngestBirth": "2019-01-01"}, "새2명": {"kidsMinor": 2, "kidsOnDeed": 2, "hhSize": 4},
               "모름": {"kidsMinor": None, "youngestBirth": "", "pregnant": None, "kidsOnDeed": 1}}
    i = 0
    for t in ["newborn", "newlywed", "first", "multichild", "elder"]:
        for pct in ([100, 140] if t in ("newborn", "newlywed", "first") else [120]):
            for kv in (["신생아1", "옛자녀"] if t != "multichild" else ["새2명"]):
                for side in ("le", "gt"):
                    p = dict(pub_base, **kidvars[kv])
                    if t == "multichild":
                        p.update(kidsMinor=2, kidsOnDeed=2, hhSize=4, youngestBirth="2025-06-01")
                    if t == "elder":
                        p.update(eldersOnDeed=None)   # 소득 단계만 보는 사례 — 기본 프로필의 '같은 등본 부모 0명'은 노부모 요건과 맞지 않아 모름으로 둠
                    if t == "newborn" and kv == "옛자녀":
                        continue   # 2세 미만 자녀가 없으면 신생아 대상이 아님
                    n = 1 + 1 + p["kidsOnDeed"]
                    radd = relax_add(p) or 0
                    lim = amt(n, pct + radd)
                    y = (lim * 12) // 10000 + (0 if side == "le" else 1)
                    p.update(hhIncomeYear=y, income=y)
                    add(id=f"pub-{i:03d}", fn="sp", listing="2026000414-059.8400A", type=t, profile=p, expect=sp_expect(True, t, p, n),
                        basis=f"2026000414 {t} 소득 단계 {pct}%(+출산 {radd}%p) {'이하' if side == 'le' else '초과(1만원)'}"); i += 1
    for kv, re_v, car in [("신생아1", 23705, 1000), ("신생아1", 23706, 1000), ("새2명", 25860, 1000), ("옛자녀", 21551, 1000),
                          ("신생아1", 0, 4996), ("신생아1", 0, 4997), ("옛자녀", 0, 4542), ("옛자녀", 0, 4543)]:
        p = dict(pub_base, **kidvars[kv], hhIncomeYear=5000, income=5000, realEstate=re_v, carValue=car)
        n = 1 + 1 + p["kidsOnDeed"]
        add(id=f"pub-{i:03d}", fn="sp", listing="2026000414-059.8400A", type="first", profile=p, expect=sp_expect(True, "first", p, n),
            basis="2026000414 <표2>·<표3> 부동산 215,500·237,050·258,600천원, 자동차 45,420·49,960·54,510천원"); i += 1
    for kv, pct in [("모름", 141), ("모름", 151), ("모름", 160), ("모름", 161)]:
        p = dict(pub_base, **kidvars[kv])
        n = 3
        y = (amt(n, pct) * 12) // 10000
        p.update(hhIncomeYear=y, income=y)
        add(id=f"pub-{i:03d}", fn="sp", listing="2026000414-059.8400A", type="first", profile=p, expect=sp_expect(True, "first", p, n),
            basis="2026000414 출산가구 완화 — 자녀 정보가 없으면 +20%p 안쪽은 '확인 필요'"); i += 1
    mxf = PUB["first"][-1][1]
    for pct in [mxf + 10, mxf + 11, mxf + 20, mxf + 21]:   # 신생아 1명(+10%p 확인)·만 19세 이상 자녀 모름 → +10~+20%p 사이는 '확인 필요', 넘으면 '불가'
        p = dict(pub_base, **kidvars["신생아1"])
        y = (amt(3, pct) * 12) // 10000 if pct in (mxf + 10, mxf + 20) else (amt(3, pct - 1) * 12) // 10000 + 1
        p.update(hhIncomeYear=y, income=y)
        add(id=f"pub-{i:03d}", fn="sp", listing="2026000414-059.8400A", type="first", profile=p, expect=sp_expect(True, "first", p, 3),
            basis="2026000414 13쪽 출산가구 완화 '2명 이상(’23.3.28. 이후 출생 자녀 1명이고 ’23.3.27. 전 출생 자녀가 있는 경우 포함) 20%p' — 신생아 1명은 +10%p 확정, +20%p 가능"); i += 1
    for re_v in (25860, 25861):
        p = dict(pub_base, **kidvars["신생아1"], hhIncomeYear=5000, income=5000, realEstate=re_v, carValue=1000)
        add(id=f"pub-{i:03d}", fn="sp", listing="2026000414-059.8400A", type="first", profile=p, expect=sp_expect(True, "first", p, 3),
            basis="2026000414 <표3> 2명 이상 부동산 258,600천원 — 신생아 1명은 그 안쪽 '확인 필요', 넘으면 '불가'"); i += 1
    for dual_pct in [119, 121, 149, 151, 199, 201]:
        p = dict(pub_base)
        lim = amt(3, dual_pct)
        y = (lim * 12) // 10000
        p.update(hhIncomeYear=y, income=y // 2, spouseIncome=y - y // 2, youngestBirth="2019-01-01")
        add(id=f"pub-{i:03d}", fn="sp", listing="2026000414-059.8400A", type="newlywed", profile=p, expect=sp_expect(True, "newlywed", p, 3),
            basis=f"2026000414 신혼부부 맞벌이 기준(120/140/200%) — 소득 {dual_pct}% 근처"); i += 1

    # ---------- 3) 민영 특별공급 소득 단계 (광명 2026000453) ----------
    min_base = dict(pub_base, homeSido="경기", homeSigun="광명시", acctCount=None, acctPaid=None, carValue=None)
    i = 0
    for t, pcts in [("newborn", [130, 160]), ("first", [130, 160]), ("newlywed", [100, 140])]:
        for pct in pcts:
            for side in ("le", "gt"):
                p = dict(min_base)
                y = (amt(3, pct) * 12) // 10000 + (0 if side == "le" else 1)
                p.update(hhIncomeYear=y, income=y)
                add(id=f"min-{i:03d}", fn="sp", listing="2026000453-059.9742A", type=t, profile=p, expect=sp_expect(False, t, p, 3),
                    basis=f"2026000453 {t} 소득구분 {pct}% {'이하' if side == 'le' else '초과'}"); i += 1
    for dual_pct, split in [(119, 0.5), (121, 0.5), (119, 0.95), (159, 0.5), (161, 0.5)]:
        p = dict(min_base)
        y = (amt(3, dual_pct) * 12) // 10000
        a = int(y * split)
        p.update(hhIncomeYear=y, income=a, spouseIncome=y - a)
        add(id=f"min-{i:03d}", fn="sp", listing="2026000453-059.9742A", type="newlywed", profile=p, expect=sp_expect(False, "newlywed", p, 3),
            basis="2026000453 신혼부부 맞벌이 120%·160%, 부부 중 1인 100%·140% 이하"); i += 1
    for re_v in [33100, 33101]:
        p = dict(min_base)
        y = (amt(3, 170) * 12) // 10000
        p.update(hhIncomeYear=y, income=y, realEstate=re_v)
        add(id=f"min-{i:03d}", fn="sp", listing="2026000453-059.9742A", type="first", profile=p, expect=sp_expect(False, "first", p, 3),
            basis="2026000453 추첨공급 '160% 초과하나 부동산가액 3억 3,100만원 이하'"); i += 1

    # ---------- 4) 청약통장 1순위 (광명 2026000453: 투기과열 24개월, 전용 59.97㎡ → 85㎡ 이하 예치금) ----------
    i = 0
    for since, sido, amount in [("2024-09-18", "경기", 200), ("2024-09-19", "경기", 200), ("2014-01-01", "경기", 199), ("2014-01-01", "서울", 299),
                                ("2014-01-01", "서울", 300), ("2014-01-01", "인천", 250), ("2014-01-01", "인천", 249), ("2014-01-01", "부산", 300),
                                ("2014-01-01", "대전", 249), ("2014-01-01", "세종", 200), ("2026-03-18", "경기", 1500), ("2014-01-01", "강원", 200)]:
        p = {"acctType": "all", "acctSince": since, "acctAmount": amount, "homeSido": sido, "household": "head"}
        need = 300 if sido in ("서울", "부산") else 250 if sido in ("인천", "대구", "광주", "대전", "울산") else 200
        add(id=f"acct-{i:02d}", fn="acct", listing="2026000453-059.9742A", profile=p,
            expect={"가입기간": "ok" if months(since, REF) >= 24 else "fail", "예치금": "ok" if amount >= need else "fail"},
            basis="2026000453 1순위 '가입기간 24개월 경과 + 지역별·면적별 예치금(85㎡ 이하 300·250·200만원)'"); i += 1

    # ---------- 5) 공공 일반공급 60㎡ 이하 소득·자산 (인천계양 A6 2026000414) ----------
    i = 0
    for pct, dual, kv in [(100, False, "옛자녀"), (101, False, "옛자녀"), (140, True, "옛자녀"), (141, True, "옛자녀"), (200, True, "옛자녀"),
                          (201, True, "옛자녀"), (109, False, "신생아1"), (111, False, "모름"),
                          (111, False, "신생아1"), (121, False, "신생아1"), (119, False, "새2명"), (121, False, "새2명")]:
        p = dict(pub_base, **kidvars[kv])
        n3 = 1 + 1 + p["kidsOnDeed"]   # 본인·배우자·같은 등본 자녀 (공고문 가구원수 산정)
        y = (amt(n3, pct) * 12) // 10000 if pct in (100, 140, 200) else (amt(n3, pct - 1) * 12) // 10000 + 1
        p.update(hhIncomeYear=y, income=(y // 2 if dual else y), spouseIncome=(y - y // 2 if dual else 0))
        mon = y * 10000 / 12
        cap, pri = (200, 140) if dual else (100, 100)
        lo, hi = relax_range(p)
        if mon <= amt(n3, cap) or (lo and mon <= amt(n3, cap + lo)):
            exp = "ok"
        elif mon > amt(n3, cap + hi):
            exp = "fail"
        else:
            exp = "warn"
        add(id=f"pubgen-{i:02d}", fn="pubgen", listing="2026000414-059.8400A", profile=p, expect={"소득": exp},
            basis="2026000414 일반공급(60㎡ 이하) '월평균소득 100% 이하(맞벌이 200%)', 출산가구 +10/20%p"); i += 1

    # ---------- 6) 신혼희망타운 소득·총자산 (인천계양 A17 2026820010) ----------
    town_base = dict(pub_base, youngestBirth="2019-01-01", cash=0, liquid=0, deposit=0, townInsurance=0, townFinOther=0, townOtherAsset=0, townDebt=0)
    i = 0
    for pct, dual in [(130, False), (131, False), (140, True), (141, True), (200, True), (201, True)]:
        p = dict(town_base)
        y = (amt(3, pct) * 12) // 10000 if pct in (130, 140, 200) else (amt(3, pct - 1) * 12) // 10000 + 1
        p.update(hhIncomeYear=y, income=(y // 2 if dual else y), spouseIncome=(y - y // 2 if dual else 0))
        cap = 200 if dual else 130
        add(id=f"town-{i:02d}", fn="town", listing="2026820010-055.8800B", profile=p, expect={"소득": "ok" if y * 10000 / 12 <= amt(3, cap) else "fail"},
            basis="2026820010 신청자격 ③ '130%(단, 본인 및 배우자가 모두 소득이 있는 경우에는 200%) 이하' (1·2단계 우선공급은 130%/140%)"); i += 1
    for re_v, cash, debt, kv, exp in [(20000, 16200, 0, "옛자녀", "ok"), (20000, 16201, 0, "옛자녀", "fail"), (30000, 10000, 3800, "옛자녀", "ok"),
                                      (30000, 9700, 0, "신생아1", "ok"), (30000, 9701, 0, "신생아1", "warn"), (0, 0, 5000, "옛자녀", "ok")]:
        p = dict(town_base, **kidvars[kv], hhIncomeYear=5000, income=5000, realEstate=re_v, cash=cash, townDebt=debt, carValue=0)
        add(id=f"town-{i:02d}", fn="town", listing="2026820010-055.8800B", profile=p, expect={"총자산": exp},
            basis="2026820010 <표3> 총자산(부동산+금융+기타+자동차−부채) 362,000천원, 출산 1명 397,000천원 (2명 이상 여부는 따로 묻지 않아 넘으면 확인 필요)"); i += 1

    # ---------- 6-2) 무주택 세대 (공공분양 인천계양 A6 2026000414 — '무주택세대구성원') ----------
    # 규칙 제2조제4호 무주택세대구성원 = 세대원 전원 무주택, 제53조제6호 60세 이상 직계존속(배우자 직계존속 포함) 소유는 무주택으로 봄.
    # 세대 주택이 있다고 했는데 본인·배우자·부모님 명의가 아니면 누구 것인지 몰라 '확인 필요'
    i = 0
    for over, exp in [({"hhHomes": "0"}, "ok"),
                      ({"hhHomes": "1"}, "warn"),
                      ({"hhHomes": "2+"}, "warn"),
                      ({"hhHomes": "1", "household": "parents", "parentsOwn": True, "parents60": True}, "ok"),
                      ({"hhHomes": "1", "household": "parents", "parentsOwn": True, "parents60": False}, "fail"),
                      ({"hhHomes": "1", "selfOwn": True}, "fail"),
                      ({"hhHomes": "1", "hhOwner": "parent60"}, "ok"),
                      ({"hhHomes": "1", "hhOwner": "other"}, "fail")]:
        p = dict(pub_base, **over)
        add(id=f"home-{i:02d}", fn="home", listing="2026000414-059.8400A", profile=p, expect={"s": exp},
            basis="주택공급에 관한 규칙 제2조제4호·제53조제6호, 2026000414 '무주택세대구성원'"); i += 1
    for lid, over in [("2026000453-059.9742A", {"hhHomes": "1"}), ("2026000443-059.9986A", {"hhHomes": "1"})]:
        p = dict(pub_base, **over)   # 민영 일반공급: 1순위는 유주택 세대도 가능 (제28조①1호, 규제지역 2주택 이상만 제외) → 무주택 항목 자체는 '가능'
        add(id=f"home-{i:02d}", fn="home", listing=lid, profile=p, expect={"s": "ok"},
            basis=f"{lid.split('-')[0]} 민영 1순위 — 유주택 세대도 신청(추첨제), 규칙 제28조①1호"); i += 1

    # ---------- 6-2b) 특별공급의 무주택 (세대 주택 명의) — 규칙 제53조 단서: 60세 이상 직계존속 예외는 노부모부양(제46조·공공 별표6 2라)에 적용 안 함 ----------
    i = 0
    for t_, over, exp in [("first", {}, "ok"), ("first", {"hhHomes": "1"}, "warn"), ("first", {"hhHomes": "1", "hhOwner": "parent60", "realEstate": 20000}, "ok"),
                          ("first", {"hhHomes": "1", "hhOwner": "other"}, "fail"), ("elder", {"hhHomes": "1", "hhOwner": "parent60", "eldersOnDeed": None}, "fail")]:
        p = dict(pub_base, **{**dict(hhIncomeYear=3000, income=3000, realEstate=0, carValue=1000, youngestBirth="2019-01-01"), **over})
        add(id=f"sphome-{i:02d}", fn="sp", listing="2026000414-059.8400A", type=t_, profile=p, expect={"s": exp},
            basis="규칙 제2조제4호 무주택세대구성원·제53조제6호(60세 이상 직계존속 소유는 무주택, 노부모부양 특별공급 제외), 2026000414 특별공급 '무주택세대구성원'"); i += 1

    # ---------- 6-3) 노부모부양 '같은 세대별 주민등록표등본에 등재되어 있는 경우에 한함' (민영 광명 2026000453) ----------
    i = 0
    for over, exp in [({"elder65": True, "eldersOnDeed": 1, "elders1y": True, "hhSize": 4}, "ok"), ({"elder65": True, "eldersOnDeed": 0}, "warn"), ({"elder65": False}, "fail")]:
        p = dict(pub_base, homeSido="경기", homeSigun="광명시", **over)
        add(id=f"elder-{i:02d}", fn="sp", listing="2026000453-059.9742A", type="elder", profile=p, expect={"s": exp},
            basis="2026000453 노부모부양 '만65세 이상의 직계존속을 3년 이상 계속하여 부양(같은 세대별 주민등록표등본에 등재되어 있는 경우에 한함)'"); i += 1

    # ---------- 6-4) 2순위 (광명 2026000453 투기과열 — 세대원은 1순위 불가) ----------
    # 2026000453 '2순위 : 예치금액과 관계없이 청약예금·청약부금·주택청약종합저축에 가입한 분', 규칙 제28조①2호 '제2순위 : 제1순위에 해당하지 아니하는 자'.
    # 통장 가입 → 2순위만(r2), 통장 정보 없음 → 확인 필요(unsure), 통장 없음 → 불가(no)
    i = 0
    for over, exp in [({"acctType": "all"}, "r2"), ({"acctType": "", "acctSince": "", "acctAmount": 0}, "unsure"), ({"acctType": "none"}, "no")]:
        p = dict(pub_base, homeSido="경기", homeSigun="광명시", household="parents", parentsOwn=False, headSince="", **over)
        add(id=f"rank2-{i:02d}", fn="bucket", listing="2026000453-059.9742A", profile=p, expect={"b": exp},
            basis="2026000453 '2순위 : 예치금액과 관계없이 청약예금·청약부금·주택청약종합저축에 가입한 분' · 투기과열 1순위 세대주 요건"); i += 1

    # ---------- 7) 거주지 (광명 2026000453 · 인천계양 A6 2026000414) ----------
    i = 0
    for lid, sido, sigun, since, exp in [
        ("2026000453-059.9742A", "경기", "광명시", "2015-01-01", ["ok", "해당지역"]),
        ("2026000453-059.9742A", "경기", "광명시", "2024-09-18", ["ok", "해당지역"]),
        ("2026000453-059.9742A", "경기", "광명시", "2024-09-19", ["ok", "기타지역"]),
        ("2026000453-059.9742A", "서울", "", "2015-01-01", ["ok", "기타지역"]),
        ("2026000453-059.9742A", "경기", "수원시", "2015-01-01", ["ok", "기타지역"]),
        ("2026000453-059.9742A", "부산", "", "2015-01-01", ["fail", "신청 불가"]),
        ("2026000414-059.8400A", "인천", "계양구", "2026-08-30", ["ok", "해당지역"]),
        ("2026000414-059.8400A", "서울", "", "2015-01-01", ["ok", "기타지역"]),
        ("2026000414-059.8400A", "경기", "부천시", "2015-01-01", ["ok", "기타지역"]),
        ("2026000414-059.8400A", "충남", "천안시", "2015-01-01", ["fail", "신청 불가"])]:
        p = {"homeSido": sido, "homeSigun": sigun, "sidoOwnSince": since, "sidoSince": since, "areaSince": since}
        add(id=f"res-{i:02d}", fn="residence", listing=lid, profile=p, expect={"s": exp[0], "v": exp[1]},
            basis="해당지역 2년 이상(광명)·인천 거주(기간 요건 없음) → 기타지역 수도권 → 그 밖은 신청 불가 (2026000453·414 신청자격)"); i += 1
    # 7-1) 시·도 단위 해당지역 + 거주기간 (제주 삼도이동 1지구 토지임대부 2026000434, 2026-11-06 밤 자동 개선 — 표 머리 '공공'을 못 읽어 1년 미만도 해당지역처럼 보이던 것)
    #   원문: '입주자모집공고일(2026.10.27.) 현재 제주특별자치도 1년 이상 계속 거주자(2025.10.27. 이전부터 계속 거주)에게 우선 공급' ·
    #         1쪽 표 기타지역 '제주특별자치도 1년 미만 계속 거주자' → 제주 1년 미만은 기타지역, 제주 밖은 신청 불가. 경계: 2025-10-27 전입(해당) / 10-28(기타)
    i = 0
    for sido, since, exp in [("제주", "2015-01-01", ["ok", "해당지역"]), ("제주", "2025-10-27", ["ok", "해당지역"]),
                             ("제주", "2025-10-28", ["ok", "기타지역"]), ("서울", "2015-01-01", ["fail", "신청 불가"])]:
        p = {"homeSido": sido, "homeSigun": "제주시" if sido == "제주" else "", "sidoOwnSince": since, "sidoSince": since, "areaSince": since}
        add(id=f"res-jeju-{i:02d}", fn="residence", listing="2026000434-059.9783A", profile=p, expect={"s": exp[0], "v": exp[1]},
            basis="2026000434 '입주자모집공고일(2026.10.27.) 현재 제주특별자치도 1년 이상 계속 거주자(2025.10.27. 이전부터 계속 거주)에게 우선 공급' · 기타지역 '제주특별자치도 1년 미만 계속 거주자'"); i += 1

    # ---------- 8) 2026-10-01 판정엔진 감사에서 고친 규칙 (경계값 포함) ----------
    REF453, REF414, REF409 = "2026-09-18", "2026-08-26", "2026-08-26"
    gw = dict(pub_base, homeSido="경기", homeSigun="광명시")
    i = 0
    def g(**c):
        nonlocal i
        add(id=f"audit-{i:03d}", **c); i += 1
    # 가점: 세대원 명의 주택 (별표1 가목 1), 미성년 가입기간 (제10조⑥)
    sb = {"selfOwn": False, "married": False, "spouseOwn": False, "dependents": 0, "acctSince": "2020-01-01", "birth": "1985-01-01", "household": "head"}
    for over in [{"hhHomes": "1", "hhOwner": "other"}, {"hhHomes": "1", "hhOwner": "parent60"}, {"household": "parents", "parentsOwn": True, "parents60": False},
                 {"household": "parents", "parentsOwn": True, "parents60": True}, {"hhHomes": "0"}]:
        pp = dict(sb, **over)
        g(fn="score", listing="2026000453-059.9742A", profile=pp, expect={"parts": score(pp, REF453)}, basis="별표1 가목 1) '입주자모집공고일 현재 세대원 모두 주택을 소유하지 않아야 한다', 제53조제6호")
    for birth, since in [("2001-03-01", "2011-01-01"), ("2007-01-01", "2010-01-01"), ("2005-05-05", "2023-01-01"), ("1990-01-01", "2005-01-01"),
                         ("2006-01-01", "2020-01-01"), ("2004-09-18", "2015-09-18"), ("2010-01-01", "2012-06-01")]:
        pp = dict(sb, birth=birth, acctSince=since)
        g(fn="score", listing="2026000453-059.9742A", profile=pp, expect={"parts": score(pp, REF453)},
          basis="규칙 제10조⑥ 미성년 가입기간: 2023.12.31 이전 2년 한도 + 2024.1.1 이후 합계 5년 한도 (성년 뒤 기간은 그대로)")
    # 재당첨 제한 (제54조① — 비규제 민영 제외)
    for lid, over, exp in [("2026000443-059.9986A", {"recentWin": True, "everWin": "yes", "win5y": True}, "ok"),
                           ("2026000453-059.9742A", {"recentWin": True, "everWin": "yes", "win5y": True}, "fail"),
                           ("2026000414-059.8400A", {"recentWin": True, "everWin": "yes", "win5y": True}, "fail"),
                           ("2026000414-059.8400A", {"everWin": None, "win5y": None, "recentWin": False}, "ok"),   # 사용자 방침(2026-10-01): 당첨 이력을 비우면 없음
                           ("2026000443-059.9986A", {"everWin": None, "recentWin": False}, "ok")]:
        g(fn="item", item="재당첨 제한 (내 이력)", listing=lid, profile=dict(gw, **over), expect={"s": exp},
          basis="규칙 제54조① '다른 분양주택(…투기과열지구 및 청약과열지역이 아닌 지역에서 공급되는 민영주택은 제외)'")
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01", recentWin=True, everWin="yes", win5y=True),
      expect={"s": "fail"}, basis="규칙 제54조① 재당첨 제한은 특별공급에도 적용 (2026000414 특별공급 유의사항)")
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01", recentWin=False, everWin="yes", win5y=False),
      expect={"s": "warn"}, basis="규칙 제55조 특별공급은 한 차례 — 예전 당첨 종류를 묻지 않아 확인 필요")
    # 공공 생애최초·노부모는 1순위 (제43조①1호·제46조) — 투기과열 변형 공고(테스트용)에서는 24회·세대주
    for over, exp in [({"acctCount": 20}, "fail"), ({"acctCount": 24}, "ok"), ({"acctCount": 24, "household": "parents", "parentsOwn": False}, "fail"), ({"acctCount": 24, "acctPaid": 599}, "fail")]:
        g(fn="sp", type="first", listing="2026000414-REG", profile=dict(pub_base, hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01", **over), expect={"s": exp},
          basis="규칙 제43조①1호 '제27조제1항의 1순위 무주택세대구성원 + 저축액 600만원', 제27조①1다 투기과열 24개월·24회·세대주 (공공 변형 공고)")
    # 신혼부부 (공공 2026000409 '혼인 7년 이내이거나 6세 이하 자녀', 예비신혼·한부모 / 민영 혼인 7년)
    nb = dict(pub_base, hhIncomeYear=3000, income=3000)
    for over, exp in [({"marriedOn": "2015-01-01", "youngestBirth": "2020-01-01"}, "ok"), ({"marriedOn": "2015-01-01", "youngestBirth": "2019-08-26"}, "fail"),
                      ({"marriedOn": "2015-01-01", "youngestBirth": "2019-08-27"}, "ok"), ({"marriedOn": "2019-08-26", "youngestBirth": "2010-01-01"}, "ok"),
                      ({"marriedOn": "2019-08-25", "youngestBirth": "2010-01-01"}, "fail"), ({"married": False, "marriedOn": "", "townType": "pre"}, "warn"),
                      ({"married": False, "marriedOn": "", "townType": "single", "youngestBirth": "2021-01-01"}, "ok"),
                      ({"married": False, "marriedOn": "", "townType": "single", "youngestBirth": "2015-01-01"}, "fail"),
                      ({"married": False, "marriedOn": "", "townType": "none"}, "fail"), ({"married": False, "marriedOn": "", "townType": None}, "fail")]:   # 사용자 방침: 예비신혼·한부모를 안 고르면 해당 없음
        g(fn="sp", type="newlywed", listing="2026000409-059.9200A", profile=dict(nb, **over), expect={"s": exp},
          basis="2026000409 신혼부부 '혼인기간이 7년 이내(2019.08.26.~2026.08.26.)이거나 6세 이하(만 7세 미만) 자녀', 예비신혼부부(혼인으로 구성될 세대 — 예비 배우자 정보 미입력), 한부모가족")
    for mo, exp in [("2019-09-18", "ok"), ("2019-09-17", "fail")]:
        g(fn="sp", type="newlywed", listing="2026000453-059.9742A", profile=dict(gw, marriedOn=mo, hhIncomeYear=3000, income=3000), expect={"s": exp},
          basis="2026000453 민영 신혼부부 '혼인기간 7년 이내' — 공고일 2026.09.18 기준 경계")
    # 신생아 '2세 미만(공고일 기준 2년 이내 출생)' 경계와 임신 여부 미입력
    for yb, preg, exp in [("2024-09-18", False, "ok"), ("2024-09-17", False, "fail"), ("2024-09-17", None, "fail"), ("2024-09-17", True, "ok")]:   # 사용자 방침: 임신 여부를 비우면 아니요
        g(fn="sp", type="newborn", listing="2026000453-059.9742A", profile=dict(gw, youngestBirth=yb, pregnant=preg, hhIncomeYear=3000, income=3000), expect={"s": exp},
          basis="2026000453 신생아 '입주자모집공고일 현재 2세 미만(2024.09.18. 이후 출생)' — 임신 중이면 태아로 해당")
    # 생애최초: 미혼·무자녀는 민영 추첨만(단독세대 60㎡ 이하), 공공은 불가 (제43조①③, 2026000409)
    fb = dict(gw, married=False, marriedOn="", kidsMinor=0, kidsOnDeed=0, youngestBirth="", pregnant=False, spouseIncome=0, hhIncomeYear=3000, income=3000)
    g(fn="sp", type="first", listing="2026000453-059.9742A", profile=dict(fb, household="head", hhSize=1), expect={"s": "ok", "stage": "추첨 (미혼·무자녀)"},
      basis="규칙 제43조③2나·④ 미혼·무자녀는 3호(추첨) 물량, 단독세대주 전용 60㎡ 이하 — 59.97㎡")
    g(fn="sp", type="first", listing="2026000103-084.0000A", profile=dict(fb, homeSigun="성남시", household="head", hhSize=1), expect={"s": "fail"},
      basis="규칙 제43조③ 후단 '단독세대주…에게는 주거전용면적이 60제곱미터 이하인 주택으로만' — 84㎡")
    g(fn="sp", type="first", listing="2026000103-084.0000A", profile=dict(fb, homeSigun="성남시", household="parents", parentsOwn=False, parents60=False, hhSize=3), expect={"s": "fail"},
      basis="2026000103 투기과열 생애최초 '1순위' — 규제지역 1순위는 세대주 (규칙 제28조①1다·제43조③1호)")
    g(fn="sp", type="first", listing="2026000426-084.8786A", profile=dict(fb, homeSido="충남", homeSigun="천안시", household="parents", parentsOwn=False, parents60=False, hhSize=3), expect={"s": "ok", "stage": "추첨 (미혼·무자녀)"},
      basis="규칙 제43조③ — 비규제지역, 부모님 세대의 세대원(단독세대 아님)은 면적 제한 없이 추첨 물량 (천안 84㎡)")
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, married=False, marriedOn="", kidsMinor=0, kidsOnDeed=0, youngestBirth="", pregnant=False, spouseIncome=0, hhIncomeYear=3000, income=3000, hhSize=1),
      expect={"s": "fail"}, basis="2026000409·414 공공분양 '1인 가구의 경우 생애최초 특별공급 청약신청 불가', 신청자격 ③ 혼인 중이거나 미혼 자녀")
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, married=False, marriedOn="", kidsMinor=0, kidsOnDeed=None, youngestBirth="", pregnant=False, spouseIncome=0, hhIncomeYear=3000, income=3000, hhSize=2),
      expect={"s": "warn"}, basis="생애최초 '미혼인 자녀(혼인 중이 아니면 같은 등본)' — 같은 등본 자녀 수를 모르면 확인 필요")
    # 통장 종류: 공공은 청약저축 그대로 가능(부칙 제7조), 민영은 청약저축 1·2순위 모두 불가
    g(fn="item", item="통장 종류 (공공분양)", listing="2026000414-059.8400A", profile=dict(pub_base, acctType="saving"), expect={"s": "none"},
      basis="규칙 부칙 제7조(2015.9.1 전 가입 청약저축은 종전 규정), 2026000409 '저축총액(주택청약종합저축 및 청약저축은 매월 최대 25만원…)'")
    g(fn="item", item="통장 종류 (공공분양)", listing="2026000414-059.8400A", profile=dict(pub_base, acctType="deposit"), expect={"s": "fail"},
      basis="2026000409 '종전 통장(청약저축·청약예금·청약부금)을 주택청약종합저축으로 전환하여 … 공고일 전일까지 전환한 경우에만' — 예금·부금")
    g(fn="bucket", listing="2026000453-059.9742A", profile=dict(gw, acctType="saving"), expect={"b": "no"},
      basis="2026000453 '2순위 : 예치금액과 관계없이 청약예금·청약부금·주택청약종합저축에 가입한 분' — 청약저축은 2순위도 아님")
    # 무주택: 세대 주택 수를 안 넣으면 공공·특별공급은 확인 필요
    g(fn="home", listing="2026000414-059.8400A", profile=dict(pub_base, hhHomes=""), expect={"s": "warn"},
      basis="규칙 제2조제4호 무주택세대구성원 — 세대원 주택 여부를 모르면 판정하지 않음")
    # 규제지역 2주택: 60세 이상 부모님 명의는 주택 수에서 뺌 (제53조제6호)
    g(fn="item", item="2주택 이상 세대 아님 (규제지역 1순위)", listing="2026000453-059.9742A", profile=dict(gw, hhHomes="2+", hhOwner="parent60"), expect={"s": "ok"},
      basis="규칙 제53조제6호 60세 이상 직계존속 소유 주택은 무주택으로 봄 — 2주택 판정에서 제외")
    # 거주: 공고일 뒤 전입
    g(fn="item", item="거주지", listing="2026000453-059.9742A", profile=dict(gw, sidoOwnSince="2026-12-01", areaSince="2026-12-01", sidoSince="2026-12-01"), expect={"s": "warn"},
      basis="2026000453 '입주자모집공고일 현재 … 거주' — 공고일 뒤 전입이면 공고일 당시 주소를 모름")
    g(fn="bucket", listing="2026000453-059.9742A", profile=dict(gw, household="parents", parentsOwn=False, parents60=True, sidoOwnSince="2026-12-01", areaSince="2026-12-01", sidoSince="2026-12-01"), expect={"b": "unsure"},
      basis="2026000453 1순위 세대주(투기과열) 미충족이어도, 공고일 당시 주소를 모르면 2순위 자격(거주 요건)도 모름 → 확인 필요")
    # 규제지역 세대주 추정은 1순위 요건 → 세대원은 2순위 (제27조①1다, 공공 변형 공고)
    g(fn="bucket", listing="2026000414-REG", profile=dict(pub_base, household="parents", parentsOwn=False, parents60=False, hhIncomeYear=5000, income=5000), expect={"b": "r2"},
      basis="규칙 제27조①1다 투기과열·청약과열 국민주택 1순위 '세대주' — 세대원은 2순위")
    # 신혼희망타운: 세대주·순위 없음 (2026820008 신청자격 ①~④), 예비신혼부부는 예비 배우자 정보가 없어 확인 필요
    tb = dict(town_base, hhIncomeYear=5000, income=5000, realEstate=0, carValue=0)
    g(fn="item", item="세대주", listing="2026820010-REG", profile=dict(tb, household="parents", parentsOwn=False, parents60=False), expect={"s": "none"},
      basis="2026820008~011 신혼희망타운 신청자격 ①~④ — 세대주 요건 없음 (공고문에서 세대주 요건을 읽지 않은 경우)")
    g(fn="item", item="세대 5년 내 당첨 없음 (규제지역 1순위)", listing="2026820010-REG", profile=dict(tb, win5y=True, everWin="yes", recentWin=False), expect={"s": "none"},
      basis="신혼희망타운은 1순위·2순위가 없다 (2026820008 입주자 선정 1·2·3단계)")
    g(fn="item", item="신청 유형 (신혼희망타운)", listing="2026820010-055.8800B", profile=dict(tb, married=False, marriedOn="", townType="pre"), expect={"s": "warn"},
      basis="2026820008 예비신혼부부 ① '혼인으로 구성할 세대원 전원이 무주택', ③·④ 소득·총자산 그 세대 기준 — 예비 배우자 정보 미입력")
    # 60세 이상 부모님 명의 집은 무주택이지만 공공 자산에는 포함 (2026000409·414 '제53조에 의거 주택으로 보지 않는 경우에도 … 자산보유기준 적용 대상')
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01", hhHomes="1", hhOwner="parent60", realEstate=0), expect={"s": "warn"},
      basis="2026000414 '제53조에 의거 주택으로 보지 않는 경우에도 해당 주택과 그 주택의 부속 토지는 자산보유기준 적용 대상' — 부동산 0 입력")
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01", hhHomes="1", hhOwner="parent60", realEstate=30000), expect={"s": "fail"},
      basis="2026000414 <표2> 부동산 215,500천원 — 부모님(60세 이상) 집을 포함한 부동산 3억")
    # 생애최초 혼자 사는 세대는 60㎡ 이하 (세대주 여부 답과 관계없이 가구원수 1)
    g(fn="sp", type="first", listing="2026000426-084.8786A", profile=dict(fb, homeSido="충남", homeSigun="천안시", household="spouse", hhSize=1), expect={"s": "fail"},
      basis="규칙 제43조③ 후단 단독세대 — 가구원수 1명이면 전용 60㎡ 이하만 (천안 84㎡)")
    # ---------- 9) 해당하는 분만 답하는 질문 (기능: optional_inputs, 사용자 방침 2026-10-01: 비우면 해당 없음) ----------
    for over, exp in [({"selfOwn": True, "hhHomes": "1", "ownExc": "small_villa"}, "ok"), ({"selfOwn": True, "hhHomes": "1", "ownExc": "small_apt"}, "ok"),
                      ({"selfOwn": True, "hhHomes": "1", "ownExc": "tiny"}, "ok"), ({"selfOwn": True, "hhHomes": "1", "ownExc": None}, "fail"),
                      ({"selfOwn": True, "hhHomes": "2+", "ownExc": "small_apt"}, "fail"), ({"hhHomes": "1", "hhOwner": "other", "ownExc": "small_villa"}, "ok")]:
        g(fn="home", listing="2026000414-059.8400A", profile=dict(pub_base, **over), expect={"s": exp},
          basis="규칙 제53조 본문·5호·9호 '주택공급신청자가 속한 세대가 … 1호 또는 1세대만 소유하고 있는 경우' 무주택으로 봄 — 2채 이상이면 적용 안 함")
    g(fn="item", item="주택 소유 예외", listing="2026000414-059.8400A", profile=dict(pub_base, selfOwn=True, hhHomes="1", ownExc="other"), expect={"s": "warn"},
      basis="규칙 제53조 2·7·11호 등 조건이 복잡한 예외 — 판정하지 않고 확인 필요")
    g(fn="sp", type="first", listing="2026000414-059.8400A", profile=dict(pub_base, selfOwn=True, hhHomes="1", ownExc="small_villa", hhNeverOwned=False, hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01"), expect={"s": "fail"},
      basis="생애최초는 '세대에 속한 모든 자가 과거 주택을 소유한 사실이 없는 경우' (규칙 제43조①) — 무주택으로 봐도 소유 이력은 남음")
    g(fn="sp", type="newlywed", listing="2026000414-059.8400A", profile=dict(pub_base, selfOwn=True, hhHomes="1", ownExc="small_villa", hhIncomeYear=3000, income=3000, realEstate=20000), expect={"s": "ok", "stage": "우선공급"},
      basis="규칙 제53조제9호 — 공공분양 특별공급의 무주택세대구성원 판정에도 적용 (노부모부양만 제6호 제외), 부동산 2억은 215,500천원 이하")
    for over in [{"selfOwn": True, "hhHomes": "1", "ownExc": "small_villa"}, {"married": True, "marriedOn": "2015-01-01", "spouseSoldOn": "2023-05-01"},
                 {"married": True, "marriedOn": "2015-01-01", "homeSoldOn": "2024-02-01", "spouseSoldOn": "2023-05-01"}]:
        pp = dict(sb, **over)
        g(fn="score", listing="2026000453-059.9742A", profile=pp, expect={"parts": score(pp, REF453)},
          basis="별표1 가목 2)·3) 소형·저가주택은 무주택, '주택공급신청자 또는 배우자가 … 최근에 무주택자가 된 날'부터")
    for over, exp in [({"everWin": "yes", "win5y": True, "recentWin": False, "winSpecial": True}, "fail"),
                      ({"everWin": "yes", "win5y": True, "recentWin": False, "winSpecial": False}, "ok"),
                      ({"everWin": "yes", "win5y": False, "recentWin": False, "winSpecial": None}, "warn")]:
        g(fn="sp", type="first", listing="2026000443-059.9986A", profile=dict(pub_base, homeSido="부산", homeSigun="", hhIncomeYear=3000, income=3000, youngestBirth="2019-01-01", **over), expect={"s": exp},
          basis="규칙 제55조 '특별공급은 한 차례에 한정하여 1세대 1주택' — 예전 당첨이 특별공급인지 (비규제 민영이라 재당첨 제한은 해당 없음)")
    g(fn="sp", type="elder", listing="2026000453-059.9742A", profile=dict(gw, elder65=None), expect={"s": "fail"},
      basis="사용자 방침(2026-10-01): 해당하는 분만 답하는 질문은 비우면 해당 없음 — 노부모부양 요건 미충족")
    for cash, exp in [(10000, "ok"), (33000, "warn")]:
        tp = dict(town_base, hhIncomeYear=5000, income=5000, realEstate=0, carValue=0, cash=cash, townInsurance=None, townFinOther=None, townOtherAsset=None, townDebt=None)
        g(fn="town", listing="2026820010-055.8800B", profile=tp, expect={"총자산": exp},
          basis="2026820010 <표3> 총자산 362,000천원 — 비운 보험·기타 자산은 0으로 보되 합계가 기준의 90%(32,580만원)를 넘으면 확인 필요")
    g(fn="pubgen", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=5000, income=5000, realEstate=None, carValue=1000), expect={"소득": "ok"},
      basis="2026000414 일반공급 — 자산 칸을 비운 무주택자는 부동산 0 (소득 판정은 그대로)")

    # 소득: 세대 소득을 비우고 같은 등본에 부모님이 있으면 추정으로 판정하지 않음
    g(fn="pubgen", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=None, income=3000, household="parents", parentsOwn=False, parents60=True), expect={"소득": "warn"},
      basis="2026000414 '무주택세대구성원 전원(…)의 소득을 합산' — 같은 등본 부모님 소득 미입력")

    # ---------- 10) 일반공급 물량 0 주택형 (기능: gen_none, 2026-10-02 사용자 지적) ----------
    # 2026000414 인천계양 A6 공고문 공급표: 59G 일반 0·특별공급 6(신생아1·신혼1·생애최초1·다자녀1·기관 등2), 59C 총 15세대 전부 사전청약 당첨자 몫(이번 공급 0).
    # 2026930036 과천 푸르지오 라비엔오 84D 불법행위 재공급: 공급규모 '불법행위재공급 주택 2세대 [특별공급 2세대(신혼부부 1, 노부모부양 1)]', 청약홈 일반 세대수 0, 유형별 특공 세대수 없음.
    # 기대값: 일반공급이 없으면 일반공급 판정을 쓰지 않고 특별공급 판정 중 가장 좋은 것 (oracle sp_expect, 위 2) 공공 특별공급 소득 단계 표)
    def best(types, p):
        ss = [sp_expect(True, t, p, 3)["s"] for t in types]
        return "ok" if "ok" in ss else "unsure" if "warn" in ss else "no"
    g59 = ["newborn", "newlywed", "first", "multichild"]
    p = dict(pub_base, hhIncomeYear=3000, income=3000)
    g(fn="bucket", listing="2026000414-059.9700G", profile=p, expect={"b": best(g59, p)},
      basis="2026000414 공급표 59G 일반공급 0세대 — 특별공급(신생아 소득 100% 이하 우선공급)으로 신청 가능")
    p = dict(pub_base, hhIncomeYear=30000, income=30000)
    assert best(g59, p) == "no"
    g(fn="bucket", listing="2026000414-059.9700G", profile=p, expect={"b": "no"},
      basis="2026000414 공급표 59G 일반공급 0세대 — 특별공급 4유형 모두 소득 기준(<표4>·<표5> 최대 200%+완화 20%p) 초과")
    g(fn="bucket", listing="2026000414-SPELDER", profile=dict(pub_base, hhIncomeYear=3000, income=3000, elder65=False), expect={"b": "no"},
      basis="일반 0세대·노부모부양 특별공급만 있는 주택형(2026000414 59G 변형) — 규칙 제46조 '65세 이상 직계존속을 3년 이상 계속 부양' 미충족이면 신청할 공급이 없음 (일반공급 요건을 다 갖춰도)")
    p = dict(pub_base, hhIncomeYear=3000, income=3000)
    assert best(g59, p) == "ok"
    g(fn="bucket", listing="2026000414-SPNULL", profile=p, expect={"b": "unsure"},
      basis="일반 0세대인데 특별공급 세대수를 모름(2026000414 59G 에서 세대수만 지운 변형 — 수집이 못 읽은 경우) → 이번 공급이 0세대일 수도 있어(같은 공고 59C 는 0세대) 특별공급 자격이 맞아도 '가능'으로 단정하지 않음 (2026-10-31 단조성)")
    g(fn="bucket", listing="2026000414-059.8300C", profile=dict(pub_base, hhIncomeYear=3000, income=3000), expect={"b": "no"},
      basis="2026000414 공급표 59C 총공급 15세대 = 사전청약 당첨자 15 → 이번 공고 공급 0세대 (일반 0·특별 0)")
    p36 = dict(pub_base, homeSido="경기", homeSigun="과천시", hhIncomeYear=3000, income=3000)
    nw = sp_expect(False, "newlywed", p36, 3)["s"]   # 민영 신혼부부 특별공급 oracle (위 3) 2026000453 표)
    g(fn="bucket", listing="2026930036-084.7450D", profile=p36, expect={"b": "ok" if nw == "ok" else "unsure"},
      basis="2026930036 공급대상 표 84D 특별공급 2세대(노부모부양 1, 신혼부부 1, 기능 resupply_special) · 과천시 거주·혼인 3년·2025년생·월소득 100% 이하 → 신혼부부 특별공급 가능 (블라인드 감사 V13 'ok')")
    # 2026930038 고양 장항 아테라 84A 불법행위 재공급 (2026-10-05 주간 블라인드 W41): 공급대상 표 '총공급 4 · 노부모 부양 특별공급 3 · 일반공급 1'(특공 계 칸 없음),
    # 신청자격 '경기도 고양시에 거주하는 무주택세대주', '청약통장 가입여부와 관계없이 청약신청 가능'. 노부모부양 = 규칙 제46조 '65세 이상 직계존속을 3년 이상 계속 부양'.
    p38 = dict(pub_base, homeSido="경기", homeSigun="고양시", acctType="none", hhIncomeYear=3000, income=3000)
    bJ = "2026930038 공급대상 표 84A 노부모 부양 특별공급 3세대(기능 resupply_special) · '고양시에 거주하는 무주택세대주' · '청약통장 가입여부와 관계없이' · 규칙 제46조 65세 이상 직계존속 3년 부양"
    g(fn="sp", listing="2026930038-084.9958A", type="elder", profile=dict(p38, elder65=True, eldersOnDeed=1), expect={"s": "ok"}, basis=bJ + " → 충족(통장 없어도)")
    g(fn="sp", listing="2026930038-084.9958A", type="elder", profile=dict(p38, elder65=False), expect={"s": "fail"}, basis=bJ + " → 65세 이상 직계존속 부양 아님")
    g(fn="sp", listing="2026930038-084.9958A", type="elder", profile=dict(p38, elder65=True, eldersOnDeed=1, homeSido="서울", homeSigun="마포구"), expect={"s": "fail"}, basis=bJ + " → 고양시 거주 아님")
    g(fn="sp", listing="2026930038-084.9958A", type="elder", profile=dict(p38, elder65=True, eldersOnDeed=1, household="parents", parentsOwn=False), expect={"s": "fail"}, basis=bJ + " → 세대주 아님")

    # ---------- 11) 공공임대 일반공급 (군포대야미 A-1 6년 분양전환공공임대 2026000307, 공고일 2026-06-30) — 기능 rental_rules ----------
    # 원문 <표4> 금액을 이 파일에 따로 옮겨 적는다 (화면·파서 값을 쓰지 않음):
    #  (표4-1) 1인 일반공급 120% 4,576,036 · (표4-2) 2인 추첨공급 110% 6,452,897 / 맞벌이 200% 11,732,540, 우선공급1순위자 맞벌이 150% 8,799,405
    #  (표4-3) 3인 이상 추첨공급 100% 8,168,429 · 8,802,202 · … / 맞벌이 200% 16,336,858 · 17,604,404 · …
    #  <표2> 총자산 362,000천원 · <표3> 출산 1명 397,000천원
    RL = "2026000307-055.0000A"
    R_ELIG = {1: (4576036, None), 2: (6452897, 11732540), 3: (8168429, 16336858), 4: (8802202, 17604404)}
    r_base = dict(pub_base, homeSido="경기", homeSigun="군포시", acctCount=30, realEstate=0, carValue=0, cash=0, liquid=0, deposit=0,
                  townInsurance=0, townFinOther=0, townOtherAsset=0, townDebt=0)
    shape = {1: dict(married=False, marriedOn="", dependents=0, kidsMinor=0, kidsOnDeed=0, youngestBirth="", pregnant=False, hhSize=1),
             2: dict(married=True, dependents=1, kidsMinor=0, kidsOnDeed=0, youngestBirth="", pregnant=False, hhSize=2),
             3: dict(youngestBirth="2019-01-01"),
             4: dict(kidsMinor=2, kidsOnDeed=2, hhSize=4, dependents=3, youngestBirth="2019-01-01")}
    i = 0
    for n, (single, dual_amt) in R_ELIG.items():
        for dual, lim in ((False, single), (True, dual_amt)):
            if lim is None:
                continue
            le = lim * 12 // 10000                 # 만원/년 — 월평균이 기준 이하가 되는 가장 큰 값
            for y, exp in ((le, "ok"), (le + 1, "fail")):
                p = dict(r_base, **shape[n], hhIncomeYear=y, income=(y // 2 if dual else y), spouseIncome=(y - y // 2 if dual else 0))
                assert (y * 10000 / 12 <= lim) == (exp == "ok")
                add(id=f"rental-{i:02d}", fn="pubgen", listing=RL, profile=p, expect={"소득": exp},
                    basis=f"2026000307 일반공급 신청자격 ③ · <표4> {n}인{' 맞벌이' if dual else ''} 상한 월 {lim:,}원 (공공분양 '3인 이하' 표와 다름)"); i += 1
    for re_v, cash, kv, exp in [(30000, 6200, "옛자녀", "ok"), (30000, 6201, "옛자녀", "fail"), (30000, 9700, "신생아1", "ok"), (30000, 9701, "신생아1", "warn")]:
        p = dict(r_base, **kidvars[kv], hhIncomeYear=3000, income=3000, realEstate=re_v, cash=cash)
        add(id=f"rental-{i:02d}", fn="item", item="총자산 (공공임대 일반공급)", listing=RL, profile=p, expect={"s": exp},
            basis="2026000307 <표2> 총자산 362,000천원 이하 · <표3> '23.3.28 이후 출생 자녀 1명 397,000천원"); i += 1
    # 공공분양식 기준의 분양전환공공임대 (기능 rental_pub_table, 2026-10-09): 익산 부송에코르 10년 공공임대 2026000402(공고일 2026-10-08)
    # 원문 (표3) 일반공급 추첨공급(신청 가능 상한) 금액을 이 파일에 따로 옮겨 적는다: 1인 120% 4,576,036 · 2인 110% 6,452,897 / 맞벌이 200% 11,732,540 ·
    # 3인 100% 8,168,429 / 맞벌이 16,336,858 · 4인 8,802,202 / 17,604,404 — <표2> 부동산(건물+토지) 215,500천원 · 자동차 45,420천원 (총자산형 아님)
    PL4 = "2026000402-059.9288A"
    P_ELIG = {1: (4576036, None), 2: (6452897, 11732540), 3: (8168429, 16336858), 4: (8802202, 17604404)}
    p_base = dict(r_base, homeSido="전북", homeSigun="익산시")
    for n, (single, dual_amt) in P_ELIG.items():
        for dual, lim in ((False, single), (True, dual_amt)):
            if lim is None:
                continue
            le = lim * 12 // 10000
            for y, exp in ((le, "ok"), (le + 1, "fail")):
                q = dict(p_base, **shape[n], hhIncomeYear=y, income=(y // 2 if dual else y), spouseIncome=(y - y // 2 if dual else 0))
                assert (y * 10000 / 12 <= lim) == (exp == "ok")
                add(id=f"rental-{i:02d}", fn="pubgen", listing=PL4, profile=q, expect={"소득": exp},
                    basis=f"2026000402 (표3) 일반공급 추첨공급 {n}인{' 맞벌이' if dual else ''} 상한 월 {lim:,}원 (1·2인은 공공분양 '3인 이하' 금액과 다름)"); i += 1
    q = dict(p_base, **kidvars["신생아1"], hhIncomeYear=8168429 * 12 // 10000 + 1, income=8168429 * 12 // 10000 + 1)
    add(id=f"rental-{i:02d}", fn="pubgen", listing=PL4, profile=q, expect={"소득": "warn"},
        basis="2026000402 3인 100% 초과 · 2023.3.28 이후 출생 자녀 → 출산가구 소득기준 완화(+10%p, 공고문 <표5>)라 불가로 단정하지 않음"); i += 1
    for re_v, car_v, exp in [(21550, 0, "ok"), (21551, 0, "fail"), (0, 4542, "ok"), (0, 4543, "fail")]:
        q = dict(p_base, **shape[1], hhIncomeYear=3000, income=3000, realEstate=re_v, carValue=car_v)
        add(id=f"rental-{i:02d}", fn="item", item="자산 (공공임대 일반공급)", listing=PL4, profile=q, expect={"s": exp},
            basis="2026000402 <표2> 부동산(건물+토지) 215,500천원 · 자동차 45,420천원 이하 (자녀 없음 — 완화 없음)"); i += 1
    # 공공분양식 공공임대 특별공급 (기능 rental_pub_table_sp, 2026-10-10): 2026000402 원문 (표3) 특별공급 칸 금액을 이 파일에 따로 옮겨 적는다 (화면·파서 값을 쓰지 않음).
    #  다자녀 우선공급(90%) 120%/맞벌이 130% · 추첨(10%) 120%/200% — 3인 9,802,115/10,618,958 · 9,802,115/16,336,858, 4인 10,562,642/11,442,863 · 10,562,642/17,604,404
    #  노부모 우선(90%) 2인 7,626,151/8,212,778 · 3인 9,802,115/10,618,958, 추첨(10%) 2인 7,626,151/11,732,540 · 3인 9,802,115/16,336,858
    #  생애최초 3인 우선(70%) 8,168,429/9,802,115 · 일반(20%) 10,618,958/11,435,801 · 추첨(10%) 10,618,958/16,336,858
    #  신생아 3인 우선(70%) 8,168,429/9,802,115 · 일반(20%) 11,435,801/12,252,644 · 추첨(10%) 11,435,801/16,336,858
    #  신혼부부 칸은 3인 이상 금액이 도시근로자 2025 기준과 맞지 않음(예: 일반공급 맞벌이 140% 3인 10,677,762 ≠ 11,435,801) → 판정하지 않음(확인 필요)
    #  자산 <표2> 부동산 21,550만·자동차 4,542만, <표3> 출산 자녀 1명 23,705만·4,996만 / 2명 이상 25,860만·5,451만
    P_SP = {"multichild": [("우선공급 (배점순)", {3: (9802115, 10618958), 4: (10562642, 11442863)}), ("추첨", {3: (9802115, 16336858), 4: (10562642, 17604404)})],
            "elder": [("우선공급", {2: (7626151, 8212778), 3: (9802115, 10618958)}), ("추첨", {2: (7626151, 11732540), 3: (9802115, 16336858)})],
            "first": [("우선공급", {3: (8168429, 9802115)}), ("일반공급", {3: (10618958, 11435801)}), ("추첨", {3: (10618958, 16336858)})],
            "newborn": [("우선공급", {3: (8168429, 9802115), 4: (8802202, 10562642)}), ("일반공급", {3: (11435801, 12252644), 4: (12323083, 13203303)}),
                        ("추첨", {3: (11435801, 16336858), 4: (12323083, 17604404)})]}   # 신생아 4인: 우선 8,802,202/10,562,642 · 일반 12,323,083/13,203,303 · 추첨 12,323,083/17,604,404
    P_TOP = {"multichild": (120, 200), "elder": (120, 200), "first": (130, 200), "newborn": (140, 200)}   # 마지막 단계 % (외벌이, 맞벌이) — 출산가구 +20%p 상한 계산용

    def pt_sp_expect(t, q, n, dual):
        mon = q["hhIncomeYear"] * 10000 / 12
        stage = next((nm for nm, a in P_SP[t] if mon <= a[n][1 if dual else 0]), None)
        ra = relax_add(q)
        re_lim, car_lim = {0: (21550, 4542), 10: (23705, 4996), 20: (25860, 5451)}.get(ra, (21550, 4542))
        for v, lim, mx in ((q.get("realEstate") or 0, re_lim, 25860), (q.get("carValue") or 0, car_lim, 5451)):
            if v > lim:
                return {"s": "warn"} if (ra is None or ra == 10) and v <= mx else {"s": "fail"}
        if stage is None:
            top = P_SP[t][-1][1][n][1 if dual else 0]
            pct = P_TOP[t][1 if dual else 0]
            return {"s": "warn"} if ra != 0 and mon <= top / pct * (pct + 20) else {"s": "fail"}
        return {"s": "ok", "stage": stage}
    pb = dict(p_base)
    for t, kv, n, dual in [("multichild", "새2명옛", 4, False), ("multichild", "새2명옛", 4, True), ("elder", "옛자녀", 3, False), ("elder", "옛자녀", 3, True), ("elder", "2인", 2, False),
                           ("first", "옛자녀", 3, False), ("first", "옛자녀", 3, True), ("newborn", "신생아1", 3, False), ("newborn", "신생아1", 3, True)]:
        for nm, a in P_SP[t]:
            lim = a[n][1 if dual else 0]
            for side in ("le", "gt"):
                y = lim * 12 // 10000 + (0 if side == "le" else 1)
                q = dict(pb, **R_KID[kv], hhIncomeYear=y, income=(y // 2 if dual else y), spouseIncome=(y - y // 2 if dual else 0))
                if t == "elder":   # 2026000307 사례와 같게: 부양 부모님 수는 비워 가구원수 그대로 (노부모 가구원수 산정은 hh_count 사례가 따로 봄)
                    q.update(elder65=True, eldersOnDeed=None)
                ex = pt_sp_expect(t, q, n, dual)
                add(id=f"rental-{i:02d}", fn="sp", type=t, listing=PL4, profile=q, expect=ex,
                    basis=f"2026000402 (표3) {t} {nm} {n}인{' 맞벌이' if dual else ''} 월 {lim:,}원 {'이하' if side == 'le' else '초과'}"); i += 1
    for kv, re_v, car_v in [("옛자녀", 21550, 0), ("옛자녀", 21551, 0), ("옛자녀", 0, 4543), ("신생아1", 23705, 0), ("신생아1", 23706, 0), ("신생아1", 0, 4996), ("신생아1", 0, 4997), ("신생아1", 25861, 0)]:
        q = dict(pb, **R_KID[kv], hhIncomeYear=6000, income=6000, realEstate=re_v, carValue=car_v)
        t = "newborn" if kv == "신생아1" else "first"
        add(id=f"rental-{i:02d}", fn="sp", type=t, listing=PL4, profile=q, expect={"s": pt_sp_expect(t, q, 3, False)["s"]},
            basis=f"2026000402 <표2> 부동산 21,550만·자동차 4,542만 / <표3> 출산 자녀 1명 23,705만·4,996만 (부동산 {re_v:,} · 자동차 {car_v:,})"); i += 1
    new2 = dict(kidsMinor=2, kidsOnDeed=2, hhSize=4, dependents=3, youngestBirth="2025-06-01")   # 2023.3.28 뒤 출생 포함 자녀 2명 → 출산가구 +20%p
    for re_v, car_v in [(25860, 0), (25861, 0), (0, 5451), (0, 5452), (23706, 0)]:
        q = dict(pb, **new2, hhIncomeYear=6000, income=6000, realEstate=re_v, carValue=car_v)
        add(id=f"rental-{i:02d}", fn="sp", type="newborn", listing=PL4, profile=q, expect={"s": pt_sp_expect("newborn", q, 4, False)["s"]},
            basis=f"2026000402 <표3> 출산 자녀 2명 이상 부동산 25,860만·자동차 5,451만 (부동산 {re_v:,} · 자동차 {car_v:,})"); i += 1
    q = dict(pb, **R_KID["옛자녀"], married=True, marriedOn="2022-01-01", hhIncomeYear=3000, income=3000)
    add(id=f"rental-{i:02d}", fn="sp", type="newlywed", listing=PL4, profile=q, expect={"s": "warn"},
        basis="2026000402 (표3) 신혼부부 칸 금액이 도시근로자 2025 × % 와 다름(3인 일반공급 맞벌이 140% 10,677,762) → 판정하지 않고 확인 필요"); i += 1
    # 공공임대 특별공급 (기능 rental_special): 원문 <표4> 유형별 단계·퍼센트와 <표5> 가구원수별 퍼센트 금액을 이 파일에 따로 옮겨 적는다 (화면·파서 값을 쓰지 않음)
    for t, kv, n, dual in [("newlywed", "옛자녀", 3, False), ("newlywed", "옛자녀", 3, True), ("newlywed", "2인", 2, False), ("newlywed", "2인", 2, True),
                           ("newborn", "신생아1", 3, False), ("first", "옛자녀", 3, False), ("elder", "옛자녀", 3, False), ("multichild", "새2명옛", 4, False)]:
        tiers = R_SP[t][1] if n == 2 else [(a, b) for _, _, a, b in R_SP[t][0]]
        for k, (a, b) in enumerate(tiers):
            lim = r_amt(b if dual else a, n)
            for side in ("le", "gt"):
                y = lim * 12 // 10000 + (0 if side == "le" else 1)
                p = dict(r_base, **R_KID[kv], hhIncomeYear=y, income=(y // 2 if dual else y), spouseIncome=(y - y // 2 if dual else 0))
                if t == "elder":
                    p.update(eldersOnDeed=None)
                add(id=f"rental-{i:02d}", fn="sp", type=t, listing=RL, profile=p, expect=rental_sp_expect(t, p, n),
                    basis=f"2026000307 <표4> 공공임대 {t} {n}인{' 맞벌이' if dual else ''} {k + 1}단계 {b if dual else a}% 월 {lim:,}원 {'이하' if side == 'le' else '초과'} (<표5> 금액)"); i += 1
    for kv, re_v in [("옛자녀", 36200), ("옛자녀", 36201), ("신생아1", 39700), ("신생아1", 39701), ("신생아1", 43101)]:
        p = dict(r_base, **R_KID[kv], hhIncomeYear=3000, income=3000, realEstate=re_v)
        add(id=f"rental-{i:02d}", fn="sp", type="newlywed", listing=RL, profile=p, expect=rental_sp_expect("newlywed", p, 3),
            basis="2026000307 '3. 총자산보유기준 적용대상: … 신혼부부 … 특별공급' <표2> 362,000천원 · <표3> 출산 1명 397,000천원 · 2명 이상 431,000천원"); i += 1

    # ---------- 12) 경계값 보강 (2026-10-02 MASTER QA 코드 변이 검사에서 못 잡던 규칙, evidence/qa/code-mutation.json) ----------
    i = 0
    def b(**c):
        nonlocal i
        add(id=f"edge-{i:02d}", **c); i += 1
    # 공공분양 일반공급 소득·자산 기준은 '전용면적 60㎡ 이하만 적용'(2026000414 요약표) — 60.00㎡ 는 대상, 60.01㎡ 는 아님. 기준을 못 읽은 공고는 대상이면 확인 필요
    b(fn="item", item="소득·자산 (공공 일반공급)", listing="2026000414-A60", profile=dict(pub_base, hhIncomeYear=3000, income=3000), expect={"s": "warn"},
      basis="2026000414 '* 전용면적 60㎡ 이하만 적용' — 정확히 60㎡ 는 적용 대상 (기준 미확인 → 확인 필요)")
    b(fn="item", item="소득·자산 (공공 일반공급)", listing="2026000414-A6001", profile=dict(pub_base, hhIncomeYear=3000, income=3000), expect={"s": "none"},
      basis="2026000414 '* 전용면적 60㎡ 이하만 적용' — 60.01㎡ 는 소득·자산 기준 없음")
    # 민영 예치금: '전용 85㎡ 이하 300·250·200만원', '102㎡ 이하 600·400·300만원' (2026000453) — 85.00㎡ 는 첫 구간
    for lid, amount, exp in [("2026000453-A85", 200, "ok"), ("2026000453-A8501", 200, "fail"), ("2026000453-A8501", 300, "ok")]:
        b(fn="acct", listing=lid, profile={"acctType": "all", "acctSince": "2014-01-01", "acctAmount": amount, "homeSido": "경기", "household": "head"},
          expect={"가입기간": "ok", "예치금": exp}, basis="2026000453 예치금 표 — 경기(광역시 외) 85㎡ 이하 200만원, 102㎡ 이하 300만원 (85.00㎡ 는 85㎡ 이하)")
    # 예치금 칸을 비워 둠(기본값 0, 입력 표시 _set 없음 — 빠른 시작에서 건너뜀) = 모름 → 확인. 0원이라고 넣었으면 미충족 (2026-10-06 사용자 제보: 빈칸을 0원으로 보고 '1순위 미충족·2순위만')
    for nm, prof, exp in [("예치금 비워 둠", {"acctAmount": 0, "_set": []}, "warn"), ("예치금 0원이라고 넣음", {"acctAmount": 0, "_set": ["acctAmount"]}, "fail"),
                          ("예치금 200만 넣음", {"acctAmount": 200, "_set": ["acctAmount"]}, "ok"), ("예치금 199만 넣음", {"acctAmount": 199}, "fail")]:
        b(fn="acct", listing="2026000453-A85", profile=dict({"acctType": "all", "acctSince": "2014-01-01", "homeSido": "경기", "household": "head"}, **prof),
          expect={"가입기간": "ok", "예치금": exp}, basis="2026000453 예치금 표 경기 85㎡ 이하 200만원 — " + nm + " (입력하지 않은 칸은 충족·미충족으로 단정하지 않음)")
    # 투기과열지구 1순위 가입기간 24개월 (2026000453 '가입기간 24개월 경과'). 공고문에서 못 읽은 규제지역 공고(2026000414-REG)도 24개월로 본다
    for since, exp in [("2024-08-31", "ok"), ("2024-09-01", "fail"), ("2025-08-31", "fail")]:
        assert (months(since, "2026-08-31") >= 24) == (exp == "ok")
        b(fn="acct", listing="2026000414-REG", profile=dict(pub_base, acctSince=since), expect={"가입기간": exp},
          basis="주택공급규칙 제27조 투기과열지구·청약과열지역 1순위 24개월 (2026000414 변형, 공고일 2026-08-31 기준 2024-08-31 가입 = 정확히 24개월)")
    # 거주기간 기준일: '2024.09.18. 이전부터 계속 거주' (2026000453) — 기준일 당일 전입은 해당지역
    for since, v in [("2024-09-18", "해당지역 (2년 이상)"), ("2024-09-19", "기타지역")]:
        b(fn="residence", listing="2026000453-059.9742A", profile={"homeSido": "경기", "homeSigun": "광명시", "sidoOwnSince": since, "sidoSince": since, "areaSince": since},
          expect={"s": "ok", "v": v}, basis="2026000453 '경기도 광명시 2년 이상 계속 거주자 (2024.08.28. 이전부터)' 형식 — 기준일 당일 전입은 해당지역, 다음 날은 기타지역")
    # 신혼희망타운 신청 유형: 혼인 7년 이내(공고일 2026-09-30 → 2019-09-30 혼인까지), 한부모 만 6세 이하 자녀(2019-09-30 출생은 공고일에 만 7세)
    tb12 = dict(town_base, hhIncomeYear=5000, income=5000, realEstate=0, carValue=0, youngestBirth="2012-01-01")
    for mo, exp in [("2019-09-30", "ok"), ("2019-09-29", "fail"), ("2018-12-01", "fail")]:
        b(fn="item", item="신청 유형 (신혼희망타운)", listing="2026820010-055.8800B", profile=dict(tb12, married=True, marriedOn=mo), expect={"s": exp},
          basis="2026820010 신혼부부 '혼인 중인 사람으로서 혼인기간이 7년 이내' — 공고일 2026-09-30 기준 2019-09-30 혼인 = 7년 이내, 하루 전은 초과 (6세 이하 자녀 없음)")
    for yb, exp in [("2019-10-01", "ok"), ("2019-09-30", "fail")]:
        b(fn="item", item="신청 유형 (신혼희망타운)", listing="2026820010-055.8800B", profile=dict(tb12, married=False, marriedOn="", townType="single", youngestBirth=yb), expect={"s": exp},
          basis="2026820010 한부모가족 '만 6세 이하 자녀' — 2019-09-30 출생은 공고일(2026-09-30)에 만 7세라 제외, 2019-10-01 출생은 만 6세")
    # 판정 묶음: 자격은 되지만 확인할 항목(세대 소득 미입력)이 있으면 '확인 필요' — '신청 가능'으로 올리지 않는다
    b(fn="bucket", listing="2026000414-059.8400A", profile=dict(pub_base, hhIncomeYear=None, income=0, spouseIncome=0, _set=[k for k in ZERO_ALL if k not in ("income", "spouseIncome")]), expect={"b": "unsure"},   # 소득 칸을 넣지 않음(기본값 0)
      basis="2026000414 60㎡ 이하 공공분양 일반공급은 세대 소득 기준이 있어 소득을 모르면 판정할 수 없음 → 확인 필요 (가짜 '가능' 금지)")

    # ---------- 13) 거주 요건은 특별공급에도 공통 (2026-10-02 사용자 지적: 과천 84D 카드 '특별공급 확인 필요' ↔ 상세 '신청 불가') ----------
    i = 0
    def v1(**c):
        nonlocal i
        add(id=f"common-{i:02d}", **c); i += 1
    v1(fn="bucket", listing="2026930036-084.7450D", profile=dict(pub_base, homeSido="서울", homeSigun="", sidoOwnSince="2015-01-01", hhIncomeYear=3000, income=3000), expect={"b": "no"},
       basis="2026930036 '본 입주자모집공고의 특별공급은 해당 주택건설지역 거주자 중 …'·'경기도 과천시 거주자' — 서울 거주자는 일반 0세대 주택형의 특별공급도 신청 불가")
    v1(fn="bucket", listing="2026000414-059.9700G", profile=dict(pub_base, homeSido="충남", homeSigun="천안시", sidoOwnSince="2015-01-01", sidoSince="2015-01-01", areaSince="2015-01-01", hhIncomeYear=3000, income=3000), expect={"b": "no"},
       basis="2026000414 '입주자모집공고일 현재 수도권 거주' — 충남 거주자는 59G(일반 0세대)의 특별공급도 신청 불가")
    v1(fn="bucket", listing="2026000414-059.9700G", profile=dict(pub_base, homeSido="", homeSigun="", hhIncomeYear=3000, income=3000), expect={"b": "unsure"},
       basis="2026000414 수도권 거주 요건 — 사는 곳을 모르면 특별공급 소득이 맞아도 '가능'으로 단정하지 않음")
    v1(fn="sp", type="newborn", listing="2026000414-059.8400A", profile=dict(pub_base, homeSido="충남", homeSigun="천안시", sidoOwnSince="2015-01-01", sidoSince="2015-01-01", areaSince="2015-01-01", hhIncomeYear=3000, income=3000), expect={"s": "fail"},
       basis="2026000414 수도권 거주 요건은 특별공급(신생아)에도 적용 — 충남 거주자는 불가")
    v1(fn="sp", type="newlywed", listing="2026000453-059.9742A", profile=dict(pub_base, homeSido="부산", homeSigun="", sidoOwnSince="2015-01-01", sidoSince="2015-01-01", areaSince="2015-01-01", hhIncomeYear=3000, income=3000), expect={"s": "fail"},
       basis="2026000453 '경기도 광명시 거주자 / 서울·경기·인천 거주자' — 부산 거주자는 민영 신혼부부 특별공급도 불가")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    # ---------- 14) 판정 범위 밖 공고는 '가능'·'불가'로 확정하지 않음 (기능 judge_scope, 2026-10-02 사용자 QA '임대 → 분양' · '지원하지 않는 유형 → 가능') ----------
    # 2025000645 이천 5년 공공건설임대 임차인모집: 청약홈 RENT_SECD_NM '분양전환 가능임대', 원문 '신청자격 / 청약통장 자격요건 / 소득 또는 자산기준' 표가 있으나 이 서비스가 읽지 못함(pub_limits 없음)
    #  → 분양 규칙(국민주택 1순위 등)으로 판정하면 안 됨: 조건이 아무리 좋아도·유주택이어도 '확인 필요'.
    # 2026000307 소득·총자산 표를 못 읽은 경우(-NOLIM, 받기 실패 가정)도 같음. 표를 읽은 2026000307 은 위 11) 처럼 판정한다.
    i = 0
    good = dict(pub_base, homeSido="경기", homeSigun="이천시", sidoSince="2010-01-01", areaSince="2010-01-01", acctCount=60, acctSince="2015-01-01",
                hhIncomeYear=3000, income=3000, realEstate=0, carValue=0, cash=0, liquid=0, deposit=0, townInsurance=0, townFinOther=0, townOtherAsset=0, townDebt=0)
    # 2025000645 는 '국민주택(5년 공공건설임대)' 신청자격 표의 '소득 또는 자산기준' 칸이 모두 '-'(기준 없음)라 수집이 pub_limits {kind:'none'} 으로 읽는다 (기능 rent_noincome, 2026-10-05)
    #  → 원문 '이천시 또는 수도권(서울·경기·인천)에 거주하는 … 무주택세대구성원', 일반공급 1순위 '12개월 경과, 월납입금 12회 이상', 2순위 '가입'으로 판정. 특별공급은 판정하지 않음(확인 필요)
    i2 = 0
    for nm, pr, exp in (("조건 좋음", good, "ok"), ("유주택", dict(good, selfOwn=True, hhHomes="1", hhNeverOwned=False), "no"),
                        ("통장 없음", dict(good, acctType="none"), "no"), ("다른 지역", dict(good, homeSido="부산", homeSigun="해운대구"), "no")):
        add(id=f"rent5-{i2:02d}", fn="bucket", listing="2025000645-052.9256C", profile=pr, expect={"b": exp},
            basis=f"2025000645 국민주택(5년 공공건설임대) 신청자격 — 이천시·수도권 거주 무주택세대구성원, 1순위 12개월·12회, 소득·자산기준 없음('-') ({nm})"); i2 += 1
        add(id=f"rent5-{i2:02d}", fn="sp", type="newlywed", listing="2025000645-052.9256C", profile=pr, expect={"s": "warn"},
            basis=f"2025000645 공공임대 특별공급은 판정하지 않음 — 확인 필요 ({nm})"); i2 += 1
    for lid, why in (("2026000307-055.0000A-NOLIM", "2026000307 분양전환공공임대 — 소득·총자산 표 못 읽음"),):
        for nm, pr in (("조건 좋음", good), ("유주택", dict(good, selfOwn=True, hhHomes="1", hhNeverOwned=False)), ("통장 없음", dict(good, acctType="none")),
                       ("다른 지역", dict(good, homeSido="부산", homeSigun="해운대구"))):
            add(id=f"scope-{i:02d}", fn="bucket", listing=lid, profile=pr, expect={"b": "unsure"},
                basis=f"{why} → 분양 규칙으로 '가능'·'불가'를 확정하지 않음 ({nm}). 판정 범위 밖은 확인 필요"); i += 1
            for t in ("newlywed", "first"):
                if lid.startswith("2026000307"):
                    add(id=f"scope-{i:02d}", fn="sp", type=t, listing=lid, profile=pr, expect={"s": "warn"}, basis=f"{why} — 특별공급도 판정하지 않음 ({nm})"); i += 1

    # ---------- 15) 청년 특별공급 (기능 youth_special, 2026-10-05) ----------
    # 공공주택 특별법 시행규칙 [별표 6의6] 가목, 모집공고문 2026000313(LH 고양창릉 S-3) 신청자격 ①~④ — 금액은 원문에서 이 파일에 따로 옮겨 적는다(화면·파서 값을 쓰지 않음):
    #  <표4> '청년 특별공급 소득기준 1인 도시근로자 가구원수별 가구당 월평균소득액의 140% 5,338,708', <표2> '(청년 특별공급은 신청자 본인 276,000천원 이하 및 부모 1,035,000천원 이하)',
    #  <표3> 출산가구 '청년 특별공급의 경우, 본인 311,000천원 이하(+10%p) · 345,000천원 이하(+20%p)'. 시험 공고는 인천계양 A6(2026000414, 공고일 2026-08-31)에 이 금액을 붙인 것.
    YL, YREF, Y_INC, Y_SELF, Y_PAR, Y_SELF20 = "2026000414-YOUTH", "2026-08-31", 5338708, 27600, 103500, 34500
    y_base = dict(pub_base, married=False, marriedOn="", dependents=0, kidsMinor=0, kidsOnDeed=0, youngestBirth="", pregnant=False, hhSize=1,
                  birth="1995-05-01", selfEverOwned=False, youthAsset=10000, parentsAsset=50000, income=4000, hhIncomeYear=None, taxYears5=True)

    def youth_expect(p: dict) -> dict:
        fail = warn = False
        b = p.get("birth") or ""
        if not b:
            warn = True
        elif b > add_years(YREF, -19) or b <= add_years(YREF, -40):
            fail = True
        if p.get("married") is True:
            fail = True
        elif p.get("married") is None:
            warn = True
        if p.get("selfOwn") is True or p.get("selfEverOwned") is True:
            fail = True
        elif p.get("selfEverOwned") is None and p.get("hhNeverOwned") is not True:
            warn = True
        if months(p["acctSince"], YREF) < 6 or (p.get("acctCount") or 0) < 6:
            fail = True
        ra = relax_add(p)
        if (p.get("income") or 0) * 10000 / 12 > Y_INC:
            fail, warn = (fail, True) if ra != 0 else (True, warn)
        ya, pa = p.get("youthAsset"), p.get("parentsAsset")
        if ya is None:
            warn = True
        elif ya > Y_SELF:
            if ra != 0 and ya <= Y_SELF20:
                warn = True
            else:
                fail = True
        if pa is None:
            warn = True
        elif pa > Y_PAR:
            fail = True
        if fail:
            return {"s": "fail"}
        if warn:
            return {"s": "warn"}
        return {"s": "ok", "stage": "우선공급 (배점순)" if p.get("taxYears5") is True else "추첨"}

    i = 0
    inc_le = Y_INC * 12 // 10000
    for nm, ch in [("기본", {}), ("만 19세 되는 날", {"birth": add_years(YREF, -19)}), ("만 19세 하루 전", {"birth": "2007-09-01"}),
                   ("만 39세 마지막 날", {"birth": "1986-09-01"}), ("만 40세 되는 날", {"birth": add_years(YREF, -40)}), ("생일 모름", {"birth": ""}),
                   ("혼인 중", {"married": True, "marriedOn": "2024-01-01"}), ("혼인 모름", {"married": None}),
                   ("본인 집 있음", {"selfOwn": True}), ("본인 집 가진 적 있음", {"selfEverOwned": True}),
                   ("이력 모름", {"selfEverOwned": None, "hhNeverOwned": None}), ("이력 모름·세대 이력 없음", {"selfEverOwned": None, "hhNeverOwned": True}),
                   ("세대원(부모) 집 있음", {"household": "parents", "parentsOwn": True, "parents60": False, "hhHomes": "1", "hhOwner": "other", "hhNeverOwned": False}),
                   ("통장 5회", {"acctCount": 5}), ("통장 5개월", {"acctSince": "2026-03-01"}), ("통장 6개월", {"acctSince": "2026-02-28"}),
                   ("소득 140% 이하", {"income": inc_le}), ("소득 140% 초과", {"income": inc_le + 1}),
                   ("소득 초과·출산 완화 가능", {"income": inc_le + 1, "kidsMinor": 1, "youngestBirth": "2025-01-01", "kidsOnDeed": 1, "hhSize": 2}),
                   ("본인 자산 2억7,600만", {"youthAsset": Y_SELF}), ("본인 자산 초과", {"youthAsset": Y_SELF + 1}),
                   ("본인 자산 초과·출산 완화", {"youthAsset": Y_SELF + 1, "kidsMinor": 1, "youngestBirth": "2025-01-01", "kidsOnDeed": 1, "hhSize": 2}),
                   ("본인 자산 +20% 초과", {"youthAsset": Y_SELF20 + 1, "kidsMinor": 1, "youngestBirth": "2025-01-01", "kidsOnDeed": 1, "hhSize": 2}),
                   ("부모 자산 10억3,500만", {"parentsAsset": Y_PAR}), ("부모 자산 초과", {"parentsAsset": Y_PAR + 1}),
                   ("본인 자산 모름", {"youthAsset": None}), ("부모 자산 모름", {"parentsAsset": None}), ("소득세 5년 미만", {"taxYears5": False})]:
        p = dict(y_base, **ch)
        add(id=f"youth-{i:02d}", fn="sp", type="youth", listing=YL, profile=p, expect=youth_expect(p),
            basis=f"2026000313 청년 특별공급 신청자격 ①~④·<표2>·<표4> (공공주택 특별법 시행규칙 [별표 6의6] 가목) — {nm}"); i += 1


    # ---------- 16) LH 임대 자격 (기능 lh_rental, 2026-10-05) ----------
    # 분양 판정과 따로 도는 rentalJudge. 공고 조건은 tests/judge/lh_notices.json — 정답 데이터(tests/golden/lh_rental.json, 공고문 원문 확인값)에서 만든 것(파서 결과 아님).
    # 규칙(공공주택 특별법 시행규칙 별표 3·4·5·5의2 + 공고문): 계층 자격(청년 만19~39세(통합 18~39)·미혼 / 고령자 만65세 이상 / 신혼 혼인 7년 이내 또는 6세 이하 자녀 /
    # 대학생·주거급여수급자는 이 서비스가 묻지 않아 확인), 무주택(본인 또는 세대 전원), 소득 = 세대 월평균소득 ≤ 기준×퍼센트(1인·2인·3인 이상),
    # 총자산(부동산+금융+기타+자동차−부채) ≤ 한도, 자동차 ≤ 한도. 출산가구('23.3.28 이후 출생·태아)는 +20%p 안이면 확인 필요.
    # 도시근로자 2025 월평균소득 100%(원): 국민·영구임대 공고문 70%·90% 열(1인 90% 3,432,027 → 3,813,363 / 2인 80% 4,693,016 → 5,866,270 / 3인 70% 5,717,900 → 8,168,429 /
    # 4인 6,161,541 → 8,802,202 / 5인 6,528,890 → 9,326,985 / 6인 6,934,384 → 9,906,263 / 7인 7,339,879 → 10,485,541 / 8인 7,745,373 → 11,064,819, 원주태장4 2015122300020740)
    URB = {1: 3813363, 2: 5866270, 3: 8168429, 4: 8802202, 5: 9326985, 6: 9906263, 7: 10485541, 8: 11064819}
    LHN = {n["id"]: n for n in json.loads((ROOT / "tests/judge/lh_notices.json").read_text(encoding="utf-8"))}

    # 2026-10-05 안전성 점검(외부 QA R3~R5): 확실히 충족만 ok, 확실히 미충족만 no, 모르는 것(내 조건 미입력·공고문 기준 못 읽음)은 check.
    # 기본값이 0·false 인 칸(본인·배우자 소득, 현금·금융자산·보증금, 배우자 주택)은 사용자가 넣었다고 표시(_set)했을 때만 값으로 본다.
    ZK = {"spouseOwn": False, "spouseIncome": 0, "spouseLoan": 0, "recentWin": False, "acctAmount": 0, "cash": 0, "liquid": 0, "deposit": 0, "income": 0, "loanMonthly": 0}

    def ent(p, k):
        v = p.get(k)
        if v is None or v == "":
            return False
        if k in ZK and type(v) is type(ZK[k]) and v == ZK[k]:
            return k in (p.get("_set") or [])
        return True
    pv = lambda p, k: p.get(k) if ent(p, k) else None

    def sigun_match(inp, sigun):   # 사는 시·군(자유 입력) ↔ 공고문 시·군: True/False/None(판단 불가: 구 이름만·알 수 없는 표기)
        bare_ = lambda x: re.sub(r"(시|군)$", "", re.sub(r"\s", "", x or ""))
        SIDO = ("서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주")
        big = ("특별시", "광역시", "특별자치시")
        ws = [w for w in re.split(r"[\s,·]+", inp or "") if w]
        ws = [w for w in ws if not w.startswith(SIDO) or (w.endswith(("시", "군")) and not w.endswith(big + ("도",)))]
        sg = [w for w in ws if w.endswith(("시", "군")) and not w.endswith(big)]
        if sg: return any(bare_(w) == bare_(sigun) for w in sg)
        if any(w.endswith("구") for w in ws): return None
        if len(ws) == 1: return True if bare_(ws[0]) == bare_(sigun) else None
        return None

    def lh_group(N, g, p):
        p = {k: (None if v == "" else v) for k, v in p.items()}   # 빈 글자 = 모름
        T, ref, st, na = N["terms"], N["terms"].get("ref_date") or N["posted"], [], False   # 사회주택: 공고문의 모집 공고일
        b = p.get("birth") or ""
        age = None
        if b:
            y, m, d = map(int, b.split("-")); ry, rm, rd = map(int, ref.split("-"))
            age = ry - y - (1 if (rm, rd) < (m, d) else 0)
        yn = lambda v: "ok" if v is True else "no" if v is False else "check"     # 공고 화면에서 묻는 예/아니요(내 답)
        k = g["key"]
        if k == "청년":
            if g.get("age_min") is None and g.get("age_max") is None: st.append("check")   # 나이 기준을 못 읽음
            elif age is None: st.append("check")
            elif (g.get("age_min") is not None and age < g["age_min"]) or (g.get("age_max") is not None and age > g["age_max"]):
                if g.get("newcomer"): st.append("check")   # 행복주택 사회초년생(소득 있는 업무 종사 총 5년 이내 등)은 나이 무관 — SH 2026년 2차 행복주택 4-3 ①-㉯
                else: na = True
            elif g.get("age_min") is None or g.get("age_max") is None: st.append("check")   # 한쪽 기준만 읽음
            if g.get("married_ok"): pass
            elif p.get("married") is True: na = True
            elif p.get("married") is None: st.append("check")
        elif k == "대학생":
            if p.get("lhStudent") is False: na = True
            else: st.append(yn(p.get("lhStudent")))
            if p.get("married") is True: na = True
            elif p.get("married") is None: st.append("check")   # 대학생 계층은 미혼
        elif k == "고령자":
            if g.get("age_min") is None or age is None: st.append("check")
            elif age < g["age_min"]: na = True
        elif k == "신생아가구":                                 # SH: 공고문 '‘24.10.1. 이후 출생한 자녀 및 태아'(born_from), 혼인 여부 무관
            bf = g.get("born_from")
            if not bf: st.append("check")
            elif p.get("pregnant") is True: pass
            elif p.get("youngestBirth") and p["youngestBirth"] >= bf: pass
            elif not p.get("youngestBirth") and p.get("kidsMinor") != 0: st.append("check")
            elif p.get("pregnant") is None: st.append("check")
            else: na = True
        elif k == "지원대상한부모":                             # SH: 한부모가족지원법 지원대상(증명서) — 혼인 중 아님·미성년 자녀
            if p.get("married") is True or p.get("kidsMinor") == 0 or p.get("shSupportSingle") is False: na = True
            elif p.get("married") is None: st.append("check")
            else: st.append(yn(p.get("shSupportSingle")))
        elif k == "혼인가구":                                   # SH Ⅱ: 공고일 현재 혼인신고 완료
            if p.get("married") is True: pass
            elif p.get("married") is False: na = True
            else: st.append("check")
        elif k == "신혼부부·한부모":
            lim7 = add_years(ref, -7)
            if T.get("sh"):                                    # SH: 공고문 날짜 하한('19.10.1.) — 못 읽었으면 판단 안 함
                wf, kf = g.get("wed_from"), g.get("kid6_from")
                in7 = (p["marriedOn"] >= wf) if (p.get("marriedOn") and wf) else None
                kid6 = (p["youngestBirth"] >= kf if kf else None) if p.get("youngestBirth") else None
            else:
                in7 = (p["marriedOn"] >= lim7) if p.get("marriedOn") else None   # '혼인기간 7년 이내' — 정확히 7년 포함
                kid6 = (p["youngestBirth"] > lim7) if p.get("youngestBirth") else None
            if p.get("married") is True:
                if in7 is True or kid6 is True: pass
                elif in7 is None and kid6 is not True: st.append("check")
                elif kid6 is None and (p.get("kidsMinor") is None or p["kidsMinor"] > 0): st.append("check")   # 자녀 수 모름도 확인
                else: na = True
            elif p.get("married") is False:                   # 한부모가족(6세 이하 자녀) — 공고 화면에서 묻는다
                lsp = p.get("lhSingleParent") if p.get("lhSingleParent") is not None else (True if T.get("sh") and p.get("shSupportSingle") is True else None)
                if (p.get("kidsMinor") or 0) > 0 and lsp is not False:
                    if lsp is not True: st.append("check")
                    elif kid6 is True: pass
                    elif kid6 is None: st.append("check")
                    else: na = True
                elif T.get("prewed_ok") and p.get("lhPreWed") is True: pass   # 예비신혼부부(공고문에 있을 때만, 내 답)
                else: na = True
            else: st.append("check")
        elif k == "주거급여수급자":
            if p.get("lhHousingBenefit") is False: na = True
            else: st.append(yn(p.get("lhHousingBenefit")))
        elif k == "신혼부부":                                  # SH 사회주택: 혼인 N년 이내·예비신혼부부 (한부모 없음)
            if p.get("married") is True:
                if not g.get("wed_years"): st.append("check")
                elif not p.get("marriedOn"): st.append("check")
                elif p["marriedOn"] >= f"{int(ref[:4]) - g['wed_years']}{ref[4:]}": pass
                else: na = True
            elif p.get("married") is False:
                if g.get("prewed") and p.get("lhPreWed") is True: pass
                elif g.get("prewed") and p.get("lhPreWed") is None: st.append("check")
                else: na = True
            else: st.append("check")
        elif k == "1인가구":                                   # SH 사회주택: 가구원 1명
            if p.get("hhSize") in (None, ""): st.append("check")
            elif p["hhSize"] != 1: na = True
        elif k not in ("일반", "장기종사자", "일반·60이하", "일반·60초과"): return "check"   # 이 서비스가 판정하지 않는 계층 — 다른 칸을 보지 않고 확인
        if k not in ("청년", "고령자", "대학생") and (g.get("age_min") is not None or g.get("age_max") is not None):   # SH 청년안심주택 신혼부부: 신청자 만 19~39세 (2026년 2차 공고문 5-2)
            if age is None: st.append("check")
            elif (g.get("age_min") is not None and age < g["age_min"]) or (g.get("age_max") is not None and age > g["age_max"]): na = True
        mar = p.get("married") is True or (k == "신혼부부·한부모" and p.get("married") is False and bool(T.get("prewed_ok")) and p.get("lhPreWed") is True)
        if g.get("job_sidos"):                                 # 직업기준 주민등록 요건 (시·도)
            st.append("check" if not p.get("homeSido") else "no" if p["homeSido"] not in g["job_sidos"] else "ok")
        for nt in g.get("notes") or []:                        # 공고문에만 있는 추가 요건 — 내 답(창업인 추천·직업기준·장기종사)
            nk = "lhStartupRec" if "창업인" in nt else "lhJobCriteria" if "직업기준" in nt else "lhJobIncome" if "직업요건" in nt else "lhLongWorker" if ("장기 종사" in nt or "장기종사" in nt) else None
            st.append(yn(p.get(nk)) if nk else "check")
        if k not in ("대학생", "청년"):                        # 성년자 요건 (대학생·청년은 미성년 가능)
            if age is None: st.append("check")                 # 생일 모름 → 성년자인지 모름
            elif age < 19:
                # 공고문 '성년자' 예외는 모두 미성년 '세대주'(자녀 양육·형제자매 부양·외국인 부모 한부모) → 세대원이면 불가, 세대주면 내 답
                st.append("no" if p.get("household") not in (None, "", "head") else "check" if not p.get("household") else yn(p.get("lhMinorHead")))
        hl = g["homeless"]
        unclear = hl == "self_unclear"   # 공고문 '무주택자로서'만(SH 사회주택 311375): 본인 집 있으면 불가 · 세대 기준으로 보되 '불가'는 확인 (2026-10-20)
        if unclear: hl = "self" if p.get("selfOwn") is True else "household"
        if hl not in ("self", "household", "self_or_household", "household_or_single_self"): st.append("check"); hl = None   # 무주택 범위를 못 읽음
        elif hl == "household_or_single_self":                # 855 고령자: 혼인 중이 아닌 단독세대주(1인 세대)는 본인 무주택, 그 밖에는 세대
            alone = p.get("married") is False and p.get("household") == "head" and p.get("hhSize") == 1 and not (p.get("eldersOnDeed") or 0) > 0 and not (p.get("kidsOnDeed") or 0) > 0
            hl = "self" if alone else None if (p.get("married") is None or p.get("hhSize") is None or not p.get("household")) else "household"
            if hl is None: st.append("check")
        elif hl == "self_or_household":                       # 혼인 중이면 세대원 전원, 아니면 본인 (창업지원주택 공고문 ②)
            hl = "household" if p.get("married") is True else "self" if p.get("married") is False else None
            if hl is None: st.append("check")
        s_own, sp_own = p.get("selfOwn"), pv(p, "spouseOwn")
        if hl == "self" and s_own is True and T["homeless_relaxed"] and T.get("homeless_max1") and p.get("hhHomes") != "1":
            st.append("no" if p.get("hhHomes") == "2+" else "check")   # 2호 이상 제외 — 주택 수를 알아야 함
        elif hl == "self":
            scan_own = g.get("hh_home_scan") and s_own is False and ((p.get("household") == "parents" and p.get("parentsOwn") is True) or p.get("hhHomes") in ("1", "2+"))
            scan_unk = g.get("hh_home_scan") and s_own is False and p.get("hhHomes") != "0" and p.get("household") == "parents" and p.get("parentsOwn") is None
            # SH 청년: 자격은 '무주택자(본인)'인데 Ⅷ 은 세대구성원 전원의 주택 소유를 조회 — 세대에 집이 있으면 확인(단정하지 않음)
            st.append("check" if (scan_own or scan_unk) else (yn(p.get("lhHomeOutside")) if T["homeless_relaxed"] else "no") if s_own is True else "ok" if s_own is False else "check")
        elif hl == "household":
            n0 = len(st)
            # 세대구성원 = 본인·배우자·같은 등본 직계존비속 … → 일부만 묻는 칸(본인·배우자·부모)으로는 '전원 무주택'을 확정하지 않는다.
            # 확정은 '세대 전체 주택 수 0채'(+ 배우자 따로 확인) 또는 1인 미혼 세대일 때만.
            pin = p.get("household") == "parents" or (p.get("eldersOnDeed") or 0) > 0     # 같은 등본 부모님도 세대구성원 (임대는 60세 예외 없음)
            owners = sum([s_own is True, mar and sp_own is True, pin and p.get("parentsOwn") is True])
            hh = p.get("hhHomes")
            some = owners > 0 or hh in ("1", "2+")
            if hh == "0" and owners > 0: st.append("check")   # 세대 0채라 했는데 집 있는 세대원이 있음 — 입력이 서로 다름
            elif some and T["homeless_relaxed"] and T.get("homeless_max1") and hh != "1":   # 무주택 완화 '2호 이상 제외' — 집이 있으면 세대 전체 주택 수가 1채라고 확인돼야 함
                st.append("no" if hh == "2+" else "check")     # 무주택 완화여도 2호 이상 제외
            elif some: st.append(yn(p.get("lhHomeOutside")) if T["homeless_relaxed"] else "no")
            elif hh == "0" and s_own is not True and ((not mar and p.get("married") is False) or sp_own is False): st.append("ok")   # 혼인 여부를 모르면 확정하지 않음 (2026-10-12)
            elif hh == "0" and mar and sp_own is None: st.append("check")
            elif p.get("hhSize") == 1 and not pin and not (p.get("kidsOnDeed") or 0) > 0 and s_own is False and p.get("married") is False and not mar: st.append("ok")   # 1인 미혼 세대 (등본 부모·자녀 입력과 어긋나면 아님)
            else: st.append("check")
            if unclear: st[n0:] = ["check" if x == "no" else x for x in st[n0:]]   # 세대원 집 때문에 '불가'여도 공고문이 범위를 안 적어 확인
        kid = bool((p.get("youngestBirth") or "") >= "2023-03-28" or p.get("pregnant") is True or (p.get("lhBirthKids") or 0) > 0)
        known = p.get("lhBirthKids") not in (None, "") or ((bool(p.get("youngestBirth")) or p.get("kidsMinor") == 0) and p.get("pregnant") is not None)   # 출산 자녀 수를 답했거나 자녀·임신 여부를 모두 앎
        kid = kid or not known                                 # 출산가구 여부를 모르면 가산 가능성을 열어 둔다(불가로 단정하지 않음)
        bk = p.get("lhBirthKids")
        bonus = None if bk in (None, "") else 20 if bk >= 2 else (20 if (p.get("kidsMinor") or 0) >= 2 else 10) if bk == 1 else 0   # 출산가구 가산 %p
        def bcheck(v, lim, tbl=None):                          # 총자산·자동차 출산가구 가산 (SH 는 공고문 표 금액으로 바로 판정)
            if bonus is None: return "check"
            if bonus == 0: return "no"
            if tbl and tbl.get(str(bonus)) is not None: return "ok" if v <= tbl[str(bonus)] else "no"
            return "check" if v <= lim * (1 + bonus / 100) else "no"
        # 신청자격 거주 요건 ('공고일 현재 ○○시에 거주하는 성년자인 무주택세대구성원')
        Lc = T.get("local")
        if not Lc and T.get("local_unread"): st.append("check")   # 거주 요건 문장은 있는데 어디인지 못 읽음
        if N["type"] == "공공임대" and (T.get("regions") is None or T.get("account") is None): st.append("check")   # 공공임대 신청자격(거주지역·통장)을 못 읽음
        if Lc:
            if not p.get("homeSido"): st.append("check")
            elif Lc["sido"] and p["homeSido"] != Lc["sido"] and Lc.get("others_check"): st.append("check")   # 사회주택: 서울 밖도 직장·학교 조건으로 신청 가능
            elif Lc["sido"] and p["homeSido"] != Lc["sido"]:
                ex = re.search(r"([가-힣]+시) 거주자", Lc.get("extra") or "")   # 장기전세 '상계장암지구는 의정부시 거주자 포함' — 그 지구만 신청 가능해 확인
                st.append("check" if ex and p["homeSido"] == "경기" and sigun_match(p.get("homeSigun") or "", ex.group(1)) is not False else "no")
            elif not Lc["sido"] and not Lc["sigun"]: st.append("check")
            elif not Lc["sigun"]: st.append("ok")
            elif not p.get("homeSigun"): st.append("check")
            else:
                mt = sigun_match(p["homeSigun"], Lc["sigun"])
                # 같은 시·도 다른 시·군: 공고문 선정순서가 '남은 주택은 다른 지역(익산시 외 전북) 거주자에게 공급'이면 불가가 아니라 확인 (익산부송3 2015122300020895)
                st.append("ok" if mt is True else ("check" if Lc.get("sigun_others_check") else "no") if mt is False else "check")
        if g.get("min_family"):                                # 장기종사자: 미성년 자녀 포함 3명 이상 세대
            if p.get("kidsMinor") == 0: na = True
            elif p.get("hhSize") in (None, "") or p.get("kidsMinor") is None: st.append("check")
            elif p["hhSize"] < g["min_family"] or p["kidsMinor"] < 1: na = True
        if g.get("account_by_movein"):                         # 입주 전까지 주택청약종합저축 가입 증명
            at = p.get("acctType")
            if at in ("none", "deposit", "bugeum") or not at or at == "unknown": st.append("check")   # 청약예금·부금은 종합저축이 아님 → 입주 전 전환(공고문 806 '종전 통장(청약저축, 청약예금, 청약부금)에서 주택청약종합저축으로 전환')
        # 거주지역·청약통장 (공공임대 신청자격: 주택건설지역 거주, 1순위 가입 6개월·6회, 2순위 가입)
        if T.get("regions"):
            st.append("check" if not p.get("homeSido") else "ok" if p["homeSido"] in T["regions"] else "no")
        A = T.get("account")
        if A and A != "none":
            at = p.get("acctType")
            if at == "none": st.append("no")
            elif not at or at == "unknown": st.append("check")
            elif at in ("deposit", "bugeum"): st.append("no")   # 공고문 765 순위: 1·2순위 모두 '주택청약종합저축(청약저축 포함)에 가입'
            elif not p.get("acctSince") or p.get("acctCount") in (None, ""): st.append("ok" if A["rank2_any"] else "check")
            elif months(p["acctSince"], ref) >= A["months"] and p["acctCount"] >= A["count"]: st.append("ok")
            elif A.get("rank2"):   # 2순위에도 가입 기간·횟수가 있음 (구리갈매 S1 0000061190 순위별 자격요건 표: 2순위 6월 경과·6회 이상)
                st.append("ok" if months(p["acctSince"], ref) >= A["rank2"]["months"] and p["acctCount"] >= A["rank2"]["count"] else "no")
            else: st.append("ok" if A["rank2_any"] else "no")
        # '미적용(excluded)'은 입주자격 완화 공고이거나 공공임대(신청자격에 소득·자산 기준 없음)일 때만 믿는다
        excl_ok = T.get("relaxed") is True or N["type"] == "공공임대" or g.get("exempt") is True   # SH 지원대상 한부모가족 '소득·자산검증 불필요'
        # 소득 (대학생은 본인+부모 소득 합계 — 공고 화면에서 기준 이하인지 묻는다)
        if g["income_pct"] == "excluded":
            if not excl_ok: st.append("check")
        elif k == "대학생":
            st.append(yn(p.get("lhStudentIncome")))
        elif k != "주거급여수급자":
            member = k == "청년" and (g.get("self_basis") is True or (p.get("household") == "parents" and not g.get("married_ok") and not g.get("income_household")))   # SH 청년: 세대 소득 / 청년안심 3순위: 본인 소득 1인 기준
            n = 1 if member else p.get("hhSize")
            pct = None if (not g["income_pct"] or not n) else g["income_pct"].get("1" if n == 1 else "2" if n == 2 else "3+")
            if T["income_basis"] == "기준 중위소득":
                tb = T["income_table_100"] or {}
                base = int(tb[str(n)]) if n and str(n) in tb else (int(tb["8"]) + (n - 8) * int(T["income_add_per"])) if n and n > 8 and "8" in tb and T.get("income_add_per") else None   # 8인 초과: 공고문 1인당 증가액
            else:
                base = (URB.get(n) if n <= 8 else URB[8] + (n - 8) * 579278) if n else None   # 9인 이상: 1인당 579,278원 가산
            if not g["income_pct"] or not n or pct is None or base is None: st.append("check")
            else:
                inc, sinc = pv(p, "income"), pv(p, "spouseIncome")
                da = g.get("dual_add")                           # 공고문에서 읽은 맞벌이 가산만 (못 읽으면 가산 없이, 가산이 있어야 되는 구간은 확인)
                cand = mar and (k == "신혼부부·한부모" or da is not None)
                dual = cand and (inc or 0) > 0 and (sinc or 0) > 0
                add_ = da if (dual and da is not None) else 0
                solo = n == 1 and p.get("married") is False and p.get("household") == "head"
                year = inc if member else p["hhIncomeYear"] if p.get("hhIncomeYear") not in (None, "") else inc if solo else None
                if year is None: st.append("check")
                else:
                    mon = year * 10000 / 12
                    ia = g.get("income_amt")                     # SH 사회주택 공고문 표 금액(1~3인)이 'N%' 계산과 다름: 표 금액 이하 충족 · 둘 사이·4인 이상 확인 · N% 초과는 아래 규칙
                    lim_ = base * (pct + add_) / 100
                    if ia and (ia.get(str(n)) is None and mon <= lim_ or ia.get(str(n)) is not None and mon <= max(ia[str(n)], lim_)):
                        st.append("ok" if ia.get(str(n)) is not None and mon <= min(ia[str(n)], lim_) else "check")
                    elif mon <= base * (pct + add_) / 100: st.append("ok")
                    elif dual and da is None and mon <= base * (pct + 30) / 100: st.append("check")
                    elif cand and not dual and (inc is None or sinc is None) and da is not None and mon <= base * (pct + da) / 100: st.append("check")
                    elif kid and not T.get("birth_bonus") and mon <= base * (pct + 20 + add_) / 100:   # SH(표·없음): 소득 출산 가산 없음
                        st.append("check" if bonus is None else "ok" if mon <= base * (pct + bonus + add_) / 100 else "no")
                    elif kid and T.get("income_birth") and not dual and mon <= base * (pct + 20) / 100:   # SH 장기전세: 출산 +10/20%p, 맞벌이 가산과 중복 없음 (51차 공고문 23쪽)
                        st.append("check" if bonus is None else "ok" if mon <= base * (pct + bonus) / 100 else "no")
                    elif g.get("tier_note"): st.append("check")      # 청년안심 청년: 3순위 넘어도 2순위(본인+부모)·1순위(수급자 등)는 다른 기준
                    else: st.append("no")
        # 총자산
        if g["asset_manwon"] == "excluded":
            if not excl_ok: st.append("check")
        elif k != "주거급여수급자":
            lim = g["asset_manwon"]
            self_only = k == "대학생" or (k == "청년" and (g.get("self_basis") is True or (p.get("household") == "parents" and not g.get("married_ok") and not g.get("income_household"))))
            kb = kid and T.get("birth_bonus") != "none" and g.get("birth_bonus") != "none"   # 계층별 가산 없음(청년안심 청년)
            at = g.get("asset_bonus") if T.get("birth_bonus") == "table" else None
            amax = at["20"] if at and at.get("20") is not None else lim * 1.2 if lim not in (None, "excluded") else None
            if lim is None: st.append("check")
            elif self_only:
                v = p.get("youthAsset")
                st.append("check" if v in (None, "") else "ok" if v <= lim else bcheck(v, lim, at) if (kb and v <= amax)
                          else "check" if (g.get("tier_note") and g.get("tier_asset") is not None and v <= g["tier_asset"]) else "no")
            else:
                f = lambda x: p.get(x) or 0
                tot = f("realEstate") + f("cash") + f("liquid") + f("townInsurance") + f("townFinOther") + f("deposit") + f("townOtherAsset") + f("carValue") - f("townDebt")
                miss = [x for x in ("realEstate", "carValue", "cash", "liquid", "deposit") if not ent(p, x)]
                extra_miss = any(p.get(x) in (None, "") for x in ("townInsurance", "townFinOther", "townOtherAsset"))
                debt_miss = p.get("townDebt") in (None, "")
                # 빠진 칸은 더할수록 총자산이 커진다 → 부채를 넣었고 넣은 값만으로 한도(출산가구 가능성 있으면 +20%)를 넘으면 확실히 초과
                if tot > lim and not debt_miss and (not kb or tot > amax): st.append("no")
                elif miss: st.append("check")
                elif tot <= lim and extra_miss: st.append("check")
                elif tot > lim and debt_miss: st.append("check")
                elif tot <= lim: st.append("ok")
                else: st.append(bcheck(tot, lim, at))
        # 자동차
        if g["car_manwon"] == "excluded":
            if not excl_ok: st.append("check")
        elif g["car_manwon"] == "none": pass                   # SH Ⅱ: 자동차 개별 기준 없음(총자산에 합산)
        elif k != "주거급여수급자":
            lim, v = g["car_manwon"], p.get("carValue")
            ct = g.get("car_bonus") if T.get("birth_bonus") == "table" else None
            cmax = ct["20"] if ct and ct.get("20") is not None else round(lim * 1.2) if lim else None
            if lim is None or v in (None, ""): st.append("check")
            elif lim == 0: st.append("no" if v > 0 else "ok")
            elif v <= lim: st.append("ok")
            elif kid and T.get("birth_bonus") != "none" and g.get("birth_bonus") != "none" and v <= cmax: st.append(bcheck(v, lim, ct))
            else: st.append("no")
        return "na" if na else "no" if "no" in st else "check" if "check" in st else "ok"

    lh_base = {"household": "head", "selfOwn": False, "spouseOwn": False, "married": False, "marriedOn": "", "birth": "1995-03-01", "hhSize": 1,
               "hhIncomeYear": 3000, "income": 3000, "spouseIncome": 0, "realEstate": 0, "carValue": 1000, "cash": 2000, "liquid": 0, "deposit": 0,
               "townInsurance": 0, "townFinOther": 0, "townOtherAsset": 0, "townDebt": 0, "youthAsset": 3000, "kidsMinor": 0, "youngestBirth": "", "pregnant": False,
               "homeSido": "부산", "homeSigun": "", "acctType": "all", "hhHomes": "0"}   # 부산 영구임대 818 은 '부산시에 거주하는' 요건 — 기본은 부산 거주
    # 기본 프로필은 모든 칸을 '사용자가 넣은 값'으로 둔다(_set). 미입력 사례는 ch 에 "_set" 을 따로 주거나 값을 None 으로 둔다.
    yr = lambda won_m: int(won_m * 12 // 10000)       # 월 기준금액(원) 이하가 되는 가장 큰 연소득(만 원)
    i = 0
    def lh_add(nid, keys, nm, ch, basis):
        nonlocal_i[0] += 1
        N = LHN[nid]; p = dict(lh_base, **ch)
        if "hhHomes" not in ch and (p.get("selfOwn") is True or p.get("spouseOwn") is True or p.get("parentsOwn") is True):
            p["hhHomes"] = "1"   # 기본 '세대 0채'와 어긋나지 않게 (집이 있다고 한 사례는 세대 1채)
        if "_set" not in ch:
            p["_set"] = sorted(x for x in ZK if x in p and p[x] is not None)
        exp = {g["key"]: lh_group(N, g, p) for g in N["terms"]["groups"] if g["key"] in keys}
        add(id=f"lhrent-{nonlocal_i[0]:02d}", fn="lhrent", notice=nid, profile=p, expect=exp, basis=f"{basis} — {nm}")
    nonlocal_i = [0]
    E, K, R, H, U, B, S = "LH-2015122300020818", "LH-2015122300020740", "LH-2015122300020726", "LH-2015122300020806", "LH-2015122300020855", "LH-2015122300020870", "LH-2015122300020893"
    bE = "부산 영구임대 2015122300020818 소득 및 자산 보유기준(차목 일반 50%, 1인 70%·2인 60%, 총자산 24,500만원·자동차 4,542만원)"
    for nm, ch in [("1인 70% 이하", {"hhIncomeYear": yr(URB[1] * 0.7)}), ("1인 70% 초과", {"hhIncomeYear": yr(URB[1] * 0.7) + 1}),
                   ("2인 60% 이하", {"hhSize": 2, "hhIncomeYear": yr(URB[2] * 0.6)}), ("2인 60% 초과", {"hhSize": 2, "hhIncomeYear": yr(URB[2] * 0.6) + 1}),
                   ("3인 50% 이하", {"hhSize": 3, "hhIncomeYear": yr(URB[3] * 0.5)}), ("3인 50% 초과", {"hhSize": 3, "hhIncomeYear": yr(URB[3] * 0.5) + 1}),
                   ("3인 초과·출산가구", {"hhSize": 3, "hhIncomeYear": yr(URB[3] * 0.5) + 1, "youngestBirth": "2024-05-01", "kidsMinor": 1}),
                   ("총자산 한도", {"realEstate": 24500 - 3000}), ("총자산 1만원 초과", {"realEstate": 24500 - 3000 + 1}),
                   ("총자산 초과·부채 모름", {"realEstate": 30000, "townDebt": None}), ("총자산 일부 모름", {"townInsurance": None}),
                   ("자동차 4,542만", {"carValue": 4542, "realEstate": 0}), ("자동차 4,543만", {"carValue": 4543}),
                   ("세대에 집", {"selfOwn": True}), ("집 소유 모름", {"selfOwn": None, "hhHomes": ""}), ("본인 칸 모름·세대 주택 0채라 답함", {"selfOwn": None}), ("가구원 수 모름", {"hhSize": None}),
                   ("세대 소득 모름(추정)", {"hhIncomeYear": None}), ("부동산 모름", {"realEstate": None})]:
        lh_add(E, ["일반"], nm, ch, bE)
    bK = "원주태장4 국민임대 2015122300020740 소득 및 자산보유 기준(70%·80%·90% 표 + 1인 20%p·2인 10%p 가산, 총자산 345백만원·자동차 4,542만원)"
    for nm, ch in [("1인 90% 이하", {"hhIncomeYear": yr(URB[1] * 0.9)}), ("1인 90% 초과", {"hhIncomeYear": yr(URB[1] * 0.9) + 1}),
                   ("4인 70% 이하", {"hhSize": 4, "hhIncomeYear": yr(URB[4] * 0.7)}), ("4인 70% 초과", {"hhSize": 4, "hhIncomeYear": yr(URB[4] * 0.7) + 1}),
                   ("9인(표 밖)", {"hhSize": 9}), ("총자산 3억4,500만", {"realEstate": 34500 - 3000}), ("총자산 초과", {"realEstate": 34500 - 3000 + 1})]:
        lh_add(K, ["일반"], nm, ch, bK)
    bR = "아산 국민임대 2015122300020726 입주자격 완화(소득·총자산 적용 배제, 자동차 4,542만원 이하)"
    for nm, ch in [("소득 높음", {"hhIncomeYear": 20000}), ("총자산 높음", {"realEstate": 90000}), ("자동차 초과", {"carValue": 5000}),
                   ("세대에 집", {"selfOwn": True}), ("배우자 집", {"married": True, "marriedOn": "2020-01-01", "spouseOwn": True})]:
        lh_add(R, ["일반"], nm, ch, bR)
    bS = "익산한스빌 국민임대 2015122300020893 입주자격 완화(▪ 소득 요건 소득요건 배제 ▪ 총자산 요건 총자산요건 배제, 자동차 4,542만원 이하, 무주택세대구성원·연접지역 무주택 완화)"
    for nm, ch in [("소득 높음", {"hhIncomeYear": 20000}), ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만", {"carValue": 4543}),
                   ("혼인 여부 모름·세대 0채", {"married": None, "spouseOwn": None}), ("혼인 여부 모름·배우자 집 없음이라 답함", {"married": None, "spouseOwn": False}),
                   ("혼인·배우자 집 모름", {"married": True, "marriedOn": "2020-01-01", "spouseOwn": None})]:
        lh_add(S, ["일반"], nm, ch, bS)
    bH = "부산문현2 행복주택 2015122300020806 계층별 신청자격(대학생 본인 자산 10,800만원·차량 미소유, 청년 19~39세 120/110/100%·25,100만원, 신혼 100%(2인 110%), 고령자 65세 이상)"
    HK = ["대학생", "청년", "신혼부부·한부모", "고령자"]
    for nm, ch in [("기본(31세 미혼 1인)", {}), ("만 39세 마지막 날", {"birth": "1986-09-23"}), ("만 40세 되는 날", {"birth": "1986-09-22"}),
                   ("만 19세 되는 날", {"birth": "2007-09-22"}), ("만 19세 하루 전", {"birth": "2007-09-23"}), ("생일 모름", {"birth": ""}),
                   ("혼인 중", {"married": True, "marriedOn": "2022-01-01", "hhSize": 2, "hhIncomeYear": 6000}), ("혼인 7년 초과·자녀 없음", {"married": True, "marriedOn": "2018-01-01", "hhSize": 2}),
                   ("혼인 7년 초과·6세 자녀", {"married": True, "marriedOn": "2015-01-01", "hhSize": 3, "kidsMinor": 1, "youngestBirth": "2020-01-01", "hhIncomeYear": 8000}),
                   ("혼인일 모름", {"married": True, "marriedOn": "", "hhSize": 2}), ("미혼·자녀 있음(한부모?)", {"kidsMinor": 1, "youngestBirth": "2022-01-01", "hhSize": 2}),
                   ("맞벌이 2인 130% 이하", {"married": True, "marriedOn": "2022-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 1.3)}),
                   ("맞벌이 2인 130% 초과", {"married": True, "marriedOn": "2022-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 1.3) + 1}),
                   ("청년 1인 120% 초과", {"hhIncomeYear": yr(URB[1] * 1.2) + 1, "income": yr(URB[1] * 1.2) + 1}),
                   ("청년 세대원(본인 소득)", {"household": "parents", "parentsOwn": True, "hhSize": 4, "hhIncomeYear": 20000, "income": yr(URB[1] * 1.2)}),
                   ("청년 세대원 본인 자산 초과", {"household": "parents", "parentsOwn": False, "hhSize": 4, "income": 3000, "youthAsset": 25101}),
                   ("본인 집 있음", {"selfOwn": True}), ("자동차 없음", {"carValue": 0}), ("고령자 65세", {"birth": "1961-09-22", "hhIncomeYear": 2000, "income": 2000}),
                   ("고령자 64세", {"birth": "1961-09-23"}), ("청년 총자산 2억5,100만", {"realEstate": 25100 - 3000}), ("청년 총자산 초과", {"realEstate": 25100 - 3000 + 1})]:
        lh_add(H, HK, nm, ch, bH)
    bU = "대구연호 통합공공임대 2015122300020855 일반공급 신청자격(기준 중위소득 150%, 1인 170%·2인 160%, 신혼 맞벌이 +30%p, 청년 18~39세, 총자산 3억4,500만원·자동차 4,542만원, 2026 기준 중위소득 표)"
    MED = {int(k): v for k, v in LHN[U]["terms"]["income_table_100"].items()}
    for nm, ch in [("고령자 미혼 단독세대주·세대 주택 수 모름(본인 무주택)", {"birth": "1955-01-01", "hhHomes": "", "hhIncomeYear": 1000, "income": 1000}),
                   ("고령자 미혼 2인 세대·세대 주택 수 모름", {"birth": "1955-01-01", "hhHomes": "", "hhSize": 2, "hhIncomeYear": 1000}),
                   ("고령자 혼인 여부 모름", {"birth": "1955-01-01", "married": None, "hhIncomeYear": 1000})]:
        lh_add(U, ["고령자"], nm, ch, bU + " · 고령자 '무주택세대구성원(혼인 중이 아닌 경우로서 단독세대주로 입주하려는 사람의 경우에는 무주택자)'")
    for nm, ch in [("1인 170% 이하", {"hhIncomeYear": yr(MED[1] * 1.7)}), ("1인 170% 초과", {"hhIncomeYear": yr(MED[1] * 1.7) + 1}),
                   ("만 18세", {"birth": "2008-09-30", "hhIncomeYear": 1000, "income": 1000}), ("만 18세 하루 전", {"birth": "2008-10-01"}),
                   ("3인 150% 이하", {"hhSize": 3, "married": True, "marriedOn": "2024-01-01", "hhIncomeYear": yr(MED[3] * 1.5)}),
                   ("3인 맞벌이 180% 이하", {"hhSize": 3, "married": True, "marriedOn": "2024-01-01", "income": 4000, "spouseIncome": 4000, "hhIncomeYear": yr(MED[3] * 1.8)}),
                   ("3인 맞벌이 180% 초과", {"hhSize": 3, "married": True, "marriedOn": "2024-01-01", "income": 4000, "spouseIncome": 4000, "hhIncomeYear": yr(MED[3] * 1.8) + 1}),
                   ("1인 신혼 기준 없음", {"married": True, "marriedOn": "2024-01-01", "hhSize": 1})]:
        lh_add(U, ["청년", "신혼부부·한부모", "고령자", "일반"], nm, ch, bU)
    ADD = LHN[U]["terms"]["income_add_per"]   # 공고문 '8인을 초과하는 가구의 기준 중위소득(100%)은 1인 증가 시마다, 959,198원씩 증가'
    for nm, ch in [("9인 150% 이하", {"hhSize": 9, "hhIncomeYear": yr((MED[8] + ADD) * 1.5)}), ("9인 150% 초과", {"hhSize": 9, "hhIncomeYear": yr((MED[8] + ADD) * 1.5) + 1}),
                   ("10인 150% 이하", {"hhSize": 10, "hhIncomeYear": yr((MED[8] + 2 * ADD) * 1.5)}), ("10인 150% 초과", {"hhSize": 10, "hhIncomeYear": yr((MED[8] + 2 * ADD) * 1.5) + 1})]:
        lh_add(U, ["일반"], nm, ch, bU + " · 8인 초과 가구 기준 중위소득 = 8인 10,474,348원 + 1인당 959,198원(공고문 표 아래)")
    bB = "익산인화 행복주택 2015122300020870 입주자격 완화(소득·총자산 배제, 자동차 4,542만원, 대학생 차량 미소유, 주택건설지역·연접지역 무주택이면 신청 가능)"
    for nm, ch in [("기본", {}), ("본인 집 있음(무주택 완화)", {"selfOwn": True}), ("자동차 초과", {"carValue": 4543}), ("소득 높음", {"hhIncomeYear": 20000})]:
        lh_add(B, ["대학생", "청년", "고령자"], nm, ch, bB)
    P5, P10, CY = "LH-2015122300020765", "LH-0000061176", "LH-2015122300020780"
    bP = "마산삼계2 50년 공공임대 2015122300020765 4. 신청자격(주택건설지역 경남·울산·부산 거주 무주택세대구성원, 1순위 가입 6개월·6회, 2순위 가입, 소득·자산 기준 없음)"
    acc = {"homeSido": "경남", "acctType": "all", "acctSince": "2020-01-01", "acctCount": 30}
    for nm, ch in [("경남·1순위", acc), ("부산 거주", dict(acc, homeSido="부산")), ("서울 거주", dict(acc, homeSido="서울")), ("사는 곳 모름", dict(acc, homeSido="")),
                   ("통장 없음", dict(acc, acctType="none")), ("가입 5개월(2순위)", dict(acc, acctSince="2026-04-29", acctCount=5)), ("가입 6개월·6회", dict(acc, acctSince="2026-03-28", acctCount=6)),
                   ("청약예금", dict(acc, acctType="deposit")), ("청약부금", dict(acc, acctType="bugeum")), ("청약저축(1순위)", dict(acc, acctType="saving")), ("통장 종류 모름", dict(acc, acctType="")), ("세대에 집", dict(acc, selfOwn=True)), ("소득 높음", dict(acc, hhIncomeYear=30000, realEstate=90000))]:
        lh_add(P5, ["일반"], nm, ch, bP)
    bQ = "대전천동3 10년 분양전환 공공임대 0000061176 신청자격(국내 거주 성년 무주택세대구성원, 청약저축 가입여부·소득·자산 불문)"
    for nm, ch in [("통장 없음", {"acctType": "none"}), ("세대에 집", {"selfOwn": True}), ("서울 거주·소득 높음", {"homeSido": "서울", "hhIncomeYear": 30000})]:
        lh_add(P10, ["일반"], nm, ch, bQ)
    P10D = "LH-0000061187"   # 2026-10-22 LH 수집 복구 때 들어온 공고 — 거주지역은 대구·경북, 나머지(통장·세대주·소득·자산)는 불문
    bD = "대구 대곡·옥포·테크노4 10년 공공임대 예비입주자 0000061187 Ⅱ 신청자격(해당 주택건설지역(대구광역시 및 경상북도)의 무주택세대구성원인 성년자, 청약저축·세대주·과거 당첨·소득·자산 불문)"
    for nm, ch in [("대구 거주", {"homeSido": "대구"}), ("경북 거주", {"homeSido": "경북"}), ("서울 거주", {"homeSido": "서울"}), ("사는 곳 모름", {"homeSido": ""}),
                   ("대구·통장 없음", {"homeSido": "대구", "acctType": "none"}), ("대구·세대에 집", {"homeSido": "대구", "selfOwn": True}),
                   ("대구·소득·자산 높음", {"homeSido": "대구", "hhIncomeYear": 30000, "realEstate": 90000}), ("대구·세대원(세대주 아님)", {"homeSido": "대구", "household": "member"})]:
        lh_add(P10D, ["일반"], nm, ch, bD)
    P10G = "LH-0000061190"   # 2026-10-23 아침 자동 고치기 — 2순위에도 가입 기간·횟수가 있는 공고(rank2)
    bG = ("구리갈매 S1블록 10년 공공임대 예비입주자 0000061190 Ⅱ 신청자격(공고일 2026.10.22 현재 수도권(서울특별시, 경기도, 인천광역시) 거주 성년자 무주택세대구성원) + "
          "1쪽 '소득기준 및 자산기준 충족 여부는 불문' + 순위별 자격요건 표(1순위 가입 2년 경과·24회 이상, 2순위 가입 6월 경과·6회 이상)")
    accG = {"homeSido": "경기", "acctType": "all", "acctSince": "2020-01-01", "acctCount": 60}
    for nm, ch in [("경기·1순위", accG), ("서울", dict(accG, homeSido="서울")), ("인천", dict(accG, homeSido="인천")), ("부산 거주", dict(accG, homeSido="부산")),
                   ("사는 곳 모름", dict(accG, homeSido="")), ("통장 없음", dict(accG, acctType="none")), ("청약예금", dict(accG, acctType="deposit")),
                   ("가입 24개월·24회(1순위 경계)", dict(accG, acctSince="2024-10-22", acctCount=24)), ("가입 23개월·24회(2순위)", dict(accG, acctSince="2024-10-23", acctCount=24)),
                   ("가입 6개월·6회(2순위 경계)", dict(accG, acctSince="2026-04-22", acctCount=6)), ("가입 5개월·6회(미달)", dict(accG, acctSince="2026-04-23", acctCount=6)),
                   ("가입 6개월·5회(미달)", dict(accG, acctSince="2026-04-22", acctCount=5)), ("가입일·횟수 모름", dict(accG, acctSince="", acctCount="")),
                   ("세대에 집", dict(accG, selfOwn=True)), ("소득·자산 높음", dict(accG, hhIncomeYear=30000, realEstate=90000)), ("세대원(세대주 아님)", dict(accG, household="parents"))]:
        lh_add(P10G, ["일반"], nm, ch, bG)
    P50 = "LH-2015122300020895"
    bI = "익산부송3 50년 공공임대 2015122300020895 4. 신청자격(주택건설지역(익산시) 거주 무주택세대구성원, 1순위 가입 6개월·6회, 2순위 가입, 소득·자산 기준 없음) + 순위 결정기준(남은 주택은 익산시 외 전북 거주자에게 공급)"
    acc2 = {"homeSido": "전북", "homeSigun": "익산시", "acctType": "all", "acctSince": "2020-01-01", "acctCount": 30}
    for nm, ch in [("익산시·1순위", acc2), ("전주시(전북 다른 시)", dict(acc2, homeSigun="전주시")), ("서울", dict(acc2, homeSido="서울", homeSigun="마포구")),
                   ("시·군 모름", dict(acc2, homeSigun="")), ("통장 없음", dict(acc2, acctType="none")), ("세대에 집", dict(acc2, selfOwn=True)), ("소득 높음", dict(acc2, hhIncomeYear=30000))]:
        lh_add(P50, ["일반"], nm, ch, bI)
    bC = "인천논현 창업지원주택 2015122300020780 창업지원(행복)주택 입주자격 ①~⑤(만19~39세, 혼인 중이면 세대원·아니면 본인 무주택, 소득 100%·1인 120%·2인 110%·맞벌이 +20%p, 총자산 34,500만원·자동차 4,542만원) + 남동구 창업인 추천"
    for nm, ch in [("미혼 1인", {}), ("미혼·부모 집(본인 무주택)", {"household": "parents", "parentsOwn": True, "hhSize": 3, "hhIncomeYear": 9000}),
                   ("혼인·배우자 집", {"married": True, "marriedOn": "2024-01-01", "spouseOwn": True, "hhSize": 2, "hhIncomeYear": 6000}),
                   ("혼인 모름", {"married": None}), ("맞벌이 2인 130% 이하", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 1.3)}),
                   ("외벌이 2인 110% 초과", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 6000, "spouseIncome": 0, "hhIncomeYear": yr(URB[2] * 1.1) + 1}),
                   ("만 40세", {"birth": "1986-09-16"})]:
        lh_add(CY, ["청년"], nm, ch, bC)
    # 공고 화면 '답하기'로 받는 예/아니요 자격 (사용자 10-05 17시 '확인필요 내용은 해당 공고에서 바로 묻고 저장해서 판정')
    for nm, ch in [("창업인 추천 예", {"lhStartupRec": True}), ("창업인 추천 아니요", {"lhStartupRec": False})]:
        lh_add(CY, ["청년"], nm, ch, bC)
    for nm, ch in [("대학생 예·소득 이하·차 없음", {"lhStudent": True, "lhStudentIncome": True, "carValue": 0, "youthAsset": 5000}),
                   ("대학생 아니요", {"lhStudent": False}), ("대학생 예·소득 초과", {"lhStudent": True, "lhStudentIncome": False, "carValue": 0}),
                   ("대학생 예·소득 모름", {"lhStudent": True, "carValue": 0}), ("주거급여 예", {"lhHousingBenefit": True}), ("주거급여 아니요", {"lhHousingBenefit": False}),
                   ("미혼·자녀·한부모 예·4세", {"kidsMinor": 1, "youngestBirth": "2022-05-01", "lhSingleParent": True, "hhSize": 2, "hhIncomeYear": 5000}),
                   ("미혼·자녀·한부모 아니요", {"kidsMinor": 1, "youngestBirth": "2022-05-01", "lhSingleParent": False, "hhSize": 2}),
                   ("미혼·자녀·한부모 예·8세", {"kidsMinor": 1, "youngestBirth": "2018-01-01", "lhSingleParent": True, "hhSize": 2})]:
        lh_add(H, ["대학생", "신혼부부·한부모", "주거급여수급자"], nm, ch, bH)
    for nm, ch in [("본인 집·지역 밖 예", {"selfOwn": True, "lhHomeOutside": True}), ("본인 집·지역 밖 아니요", {"selfOwn": True, "lhHomeOutside": False})]:
        lh_add(B, ["청년", "고령자"], nm, ch, bB)
    # QA 블라인드 감사(10-05 18시)에서 찾은 빠진 요건: 신청자격 거주(영구임대)·장기종사자 세대 구성·행복주택 입주 전 청약통장
    for nm, ch in [("서울 거주", {"homeSido": "서울"}), ("사는 곳 모름", {"homeSido": ""})]:
        lh_add(E, ["일반"], nm, ch, bE + " · '모집공고일 현재 부산시에 거주하는 성년자인 무주택세대구성원'")
    E2 = "LH-2015122300020692"
    bE2 = "마산중리1 영구임대 2015122300020692 3. 신청자격 '모집공고일(2026.10.01.) 현재 창원시에 거주하는 성년자인 무주택세대구성원'"
    for nm, ch in [("경남 창원시", {"homeSido": "경남", "homeSigun": "창원시"}), ("경남 창원시 의창구", {"homeSido": "경남", "homeSigun": "창원시 의창구"}),
                   ("경남 김해시", {"homeSido": "경남", "homeSigun": "김해시"}), ("경남 시·군 모름", {"homeSido": "경남", "homeSigun": ""}), ("부산", {"homeSido": "부산"})]:
        lh_add(E2, ["일반"], nm, ch, bE2)
    W = "LH-2015122300020742"
    bW = "전주동서학 지원주택 2015122300020742 신분기준 ❹ 장기종사자(미성년자녀 1명 이상 포함 3명 이상 세대) + 직업기준"
    for nm, ch in [("2인 세대", {"hhSize": 2, "kidsMinor": 0}), ("4인·자녀2·요건 예", {"hhSize": 4, "kidsMinor": 2, "married": True, "marriedOn": "2015-01-01", "hhIncomeYear": 6000, "lhLongWorker": True, "lhJobCriteria": True}),
                   ("4인·자녀 0", {"hhSize": 4, "kidsMinor": 0}), ("가구원 모름", {"hhSize": None})]:
        lh_add(W, ["장기종사자"], nm, ch, bW)
    for nm, ch in [("전북 거주·요건 예", {"homeSido": "전북", "hhSize": 4, "kidsMinor": 2, "married": True, "marriedOn": "2015-01-01", "hhIncomeYear": 6000, "lhLongWorker": True, "lhJobCriteria": True}),
                   ("경남 거주(직업기준 주민등록 아님)", {"homeSido": "경남", "hhSize": 4, "kidsMinor": 2, "married": True, "marriedOn": "2015-01-01", "hhIncomeYear": 6000, "lhLongWorker": True, "lhJobCriteria": True}),
                   ("자녀 0·가구원 모름", {"kidsMinor": 0, "hhSize": None})]:
        lh_add(W, ["장기종사자"], nm, ch, bW + " · 직업기준 '모집공고일 기준 전북특별자치도(무형유산)·전주시(예술인)에 주민등록'")
    D = "LH-2015122300020905"   # 2026-10-31: 직업요건(사업·근로소득자)을 내 답으로 판정 — 답 없으면 확인, 아니요면 불가
    bD = "담양삼만 일자리연계형 지원주택 2015122300020905 '■ 직업요건 사업 · 근로소득자 「소득세법」 제19조제1항 또는 제20조제1항에 따른 사업소득 또는 근로소득이 있는 사람' + 신분요건 ❶ 청년 19세 이상 39세 이하이면서 혼인 중이 아닌 사람"
    for nm, ch in [("청년·직업요건 예", {"lhJobIncome": True}), ("청년·직업요건 아니요", {"lhJobIncome": False}), ("청년·직업요건 답 없음", {"lhJobIncome": None})]:
        lh_add(D, ["청년"], nm, ch, bD)
    bB2 = bE + " · 출산가구 가산('23.3.28 이후 출생 자녀 1명 +10%p, 2명 이상 또는 1명+그 전 미성년 자녀 +20%p)"
    over = yr(URB[3] * 0.5) + 1
    for nm, ch in [("3인 초과·출산 자녀 수 모름", {"hhSize": 3, "hhIncomeYear": over, "youngestBirth": "2024-05-01", "kidsMinor": 1}),
                   ("3인 초과·출산 1명(+10%p 안)", {"hhSize": 3, "hhIncomeYear": over, "youngestBirth": "2024-05-01", "kidsMinor": 1, "lhBirthKids": 1}),
                   ("3인 60% 초과·출산 1명", {"hhSize": 3, "hhIncomeYear": yr(URB[3] * 0.6) + 1, "youngestBirth": "2024-05-01", "kidsMinor": 1, "lhBirthKids": 1}),
                   ("3인 60% 초과·출산 1명+형제", {"hhSize": 3, "hhIncomeYear": yr(URB[3] * 0.6) + 1, "youngestBirth": "2024-05-01", "kidsMinor": 2, "lhBirthKids": 1}),
                   ("3인 초과·출산 0명이라 답함", {"hhSize": 3, "hhIncomeYear": over, "pregnant": True, "lhBirthKids": 0}),
                   ("자동차 초과·출산 모름", {"carValue": 4600, "youngestBirth": "2024-05-01", "kidsMinor": 1}),
                   ("자동차 초과·출산 0명", {"carValue": 4600, "youngestBirth": "2024-05-01", "kidsMinor": 1, "lhBirthKids": 0}),
                   ("9인 가구 50% 이하", {"hhSize": 9, "hhIncomeYear": yr((URB[8] + 579278) * 0.5)}), ("9인 가구 50% 초과", {"hhSize": 9, "hhIncomeYear": yr((URB[8] + 579278) * 0.5) + 1})]:
        lh_add(E, ["일반"], nm, ch, bB2)
    # 2차 블라인드 감사(evidence/audit/2026-10-05-lh)에서 고친 것: 같은 등본 부모 주택·미성년자·1인 단독세대 소득·무주택 완화 2호 이상 제외
    for nm, ch in [("세대주·같은 등본 부모 집", {"eldersOnDeed": 2, "parentsOwn": True}), ("세대주·같은 등본 부모 집 모름", {"eldersOnDeed": 1, "parentsOwn": None, "hhHomes": ""}),
                   ("만 17세", {"birth": "2009-01-01"}), ("만 17세·자녀 부양 세대주", {"birth": "2009-01-01", "kidsMinor": 1, "hhSize": 2}),
                   ("만 17세·세대주·예외 해당(내 답)", {"birth": "2009-01-01", "kidsMinor": 1, "hhSize": 2, "lhMinorHead": True}),
                   ("만 17세·세대주·예외 아님(내 답)", {"birth": "2009-01-01", "lhMinorHead": False}),
                   ("만 17세·세대원", {"birth": "2009-01-01", "household": "parents", "parentsOwn": False, "lhMinorHead": True}),
                   ("만 19세 되는 날(공고일 2026-09-22 → 2007-09-22 출생)", {"birth": "2007-09-22"}),
                   ("만 19세 하루 전(2007-09-23 출생)", {"birth": "2007-09-23", "lhMinorHead": False}),
                   ("1인 단독세대주·세대 소득 미입력", {"hhIncomeYear": None, "income": 3000}), ("1인 세대원·세대 소득 미입력", {"hhIncomeYear": None, "household": "parents", "parentsOwn": False})]:
        lh_add(E, ["일반"], nm, ch, bE + " · 신청자격(성년자인 무주택세대구성원, 세대구성원 = 같은 등본 직계존속 포함)")
    R5 = "LH-2015122300020581"
    for nm, ch in [("배우자·부모 집(2채 이상)", {"married": True, "marriedOn": "2015-01-01", "spouseOwn": True, "eldersOnDeed": 1, "parentsOwn": True, "hhHomes": "2+", "hhSize": 3}),
                   ("배우자·부모 집(공동 1채)", {"married": True, "marriedOn": "2015-01-01", "spouseOwn": True, "eldersOnDeed": 1, "parentsOwn": True, "hhHomes": "1", "hhSize": 3, "lhHomeOutside": True}),
                   ("배우자·부모 집(주택 수 모름)", {"married": True, "marriedOn": "2015-01-01", "spouseOwn": True, "eldersOnDeed": 1, "parentsOwn": True, "hhSize": 3}),
                   ("본인 집 1채·지역 밖", {"selfOwn": True, "hhHomes": "1", "lhHomeOutside": True}),
                   ("본인 집·배우자 집 있음이라 했지만 혼인 여부 모름·주택 수 모름", {"selfOwn": True, "married": None, "spouseOwn": True, "hhHomes": "", "lhHomeOutside": True}),
                   ("본인 집·배우자 칸 모름(기혼)·주택 수 모름", {"selfOwn": True, "married": True, "marriedOn": "2015-01-01", "spouseOwn": None, "hhHomes": "", "hhSize": 2, "lhHomeOutside": True}),
                   ("본인 집·미혼 1인·주택 수 모름", {"selfOwn": True, "hhHomes": "", "lhHomeOutside": True}),
                   ("세대 0채라 했지만 본인 집 있음(입력 어긋남)", {"selfOwn": True, "hhHomes": "0"})]:
        lh_add(R5, ["일반"], nm, ch, "삼척도계 국민임대 2015122300020581 입주자격 완화 ① 무주택요건 완화('해당지역 및 연접지역에 주택이 없으면 입주허용 및 소형·저가주택 허용 (단, 2호 이상의 주택 또는 분양권을 소유하고 있는 사람은 제외 (세대원 전원 기준))')")
    for nm, ch in [("혼인신고 정확히 7년 전(공고일 2026-09-22 → 2019-09-22)", {"married": True, "marriedOn": "2019-09-22", "hhSize": 2, "hhIncomeYear": 5000}),
                   ("혼인신고 7년 하루 넘음(2019-09-21)", {"married": True, "marriedOn": "2019-09-21", "hhSize": 2, "hhIncomeYear": 5000})]:
        lh_add(H, ["신혼부부·한부모"], nm, ch, bH + " · 신혼부부 '혼인기간이 7년 이내'(공고일 기준)")
    for nm, ch in [("청약통장 없음(입주 전 가입)", {"acctType": "none"}), ("청약통장 종류 모름", {"acctType": ""}), ("청약예금(입주 전 종합저축 전환)", {"acctType": "deposit"}), ("청약저축(종합저축에 포함)", {"acctType": "saving"})]:
        lh_add(H, ["청년"], nm, ch, bH + " · 청년 ⑤ '본인 입주전까지 주택청약종합저축 가입사실을 증명'")

    # ---------- 17) LH 임대 안전성 (2026-10-05 외부 QA R3~R5 · 정보가 없으면 '가능'이 되지 않는다) ----------
    # 예전에 저장된 내 조건(_set 없음): 기본값 0·false 는 '입력 안 함'이다. 0 이 아닌 값은 입력한 값.
    legacy = lambda **kw: dict(kw, _set=[])
    for nm, ch in [("R3 미혼 1인 세대주·본인·세대 소득 빈칸(기본값 0)", legacy(hhIncomeYear=None, income=0)),
                   ("R3 대조: 본인 소득 0원이라고 넣음", dict(hhIncomeYear=None, income=0, _set=["income", "cash", "liquid", "deposit", "spouseOwn", "spouseIncome"])),
                   ("R5 현금·금융·보증금 빈칸(기본값 0)", legacy(cash=0, liquid=0, deposit=0)),
                   ("R5 대조: 현금·금융·보증금 0원이라고 넣음", dict(cash=0, liquid=0, deposit=0, _set=["income", "cash", "liquid", "deposit", "spouseOwn", "spouseIncome"])),
                   ("R5 현금 빈칸·부동산만으로 한도 초과(부채 0)", legacy(cash=0, liquid=0, deposit=0, realEstate=30000)),
                   ("생일 빈칸(성년자 확인)", {"birth": ""}),
                   ("세대 주택 수 빈칸·2인 세대", {"hhHomes": "", "hhSize": 2, "hhIncomeYear": 3000}),
                   ("세대 주택 수 0채·2인 세대", {"hhHomes": "0", "hhSize": 2, "hhIncomeYear": 3000}),
                   ("1인인데 같은 등본 부모 있음·주택 수 빈칸", {"hhHomes": "", "eldersOnDeed": 1}),
                   ("세대 0채라 했지만 본인 집 있음(입력 어긋남)", {"hhHomes": "0", "selfOwn": True})]:
        lh_add(E, ["일반"], nm, ch, bE + " · 입력하지 않은 칸은 충족으로 보지 않음(2026-10-05 안전성 점검)")
    for nm, ch in [("R4 청년 세대원·본인 소득 빈칸(기본값 0)", legacy(household="parents", parentsOwn=False, hhSize=3, income=0, hhIncomeYear=9000)),
                   ("R4 대조: 청년 세대원·본인 소득 0원이라고 넣음", dict(household="parents", parentsOwn=False, hhSize=3, income=0, hhIncomeYear=9000, _set=["income", "cash", "liquid", "deposit", "spouseOwn", "spouseIncome"])),
                   ("기혼·배우자 주택 빈칸(기본값 false)·세대 0채", legacy(married=True, marriedOn="2023-01-01", hhSize=2, hhIncomeYear=5000, spouseOwn=False, cash=2000, carValue=1000)),
                   ("기혼·배우자 주택 없음이라고 넣음·세대 0채", dict(married=True, marriedOn="2023-01-01", hhSize=2, hhIncomeYear=5000)),
                   ("기혼·혼인 7년 초과·자녀 수 모름", {"married": True, "marriedOn": "2015-01-01", "hhSize": 2, "kidsMinor": None, "hhIncomeYear": 5000}),
                   ("기혼·혼인 7년 초과·자녀 0명", {"married": True, "marriedOn": "2015-01-01", "hhSize": 2, "kidsMinor": 0, "hhIncomeYear": 5000}),
                   ("맞벌이 2인 120% 초과 130% 이하·배우자 소득 빈칸", legacy(married=True, marriedOn="2022-01-01", hhSize=2, income=3000, spouseIncome=0, hhIncomeYear=yr(URB[2] * 1.3), cash=2000)),
                   ("맞벌이 2인 120% 초과 130% 이하·배우자 소득 0원이라고 넣음(외벌이)", dict(married=True, marriedOn="2022-01-01", hhSize=2, income=3000, spouseIncome=0, hhIncomeYear=yr(URB[2] * 1.3), pregnant=False, kidsMinor=0)),
                   ("예비신혼부부 예(미혼)·세대 0채", {"lhPreWed": True, "hhSize": 2, "hhIncomeYear": 5000, "spouseOwn": None}),
                   ("예비신혼부부 예·예비 배우자 집 없음", {"lhPreWed": True, "hhSize": 2, "hhIncomeYear": 5000, "spouseOwn": False}),
                   ("예비신혼부부 아니요(미혼)", {"lhPreWed": False}), ("예비신혼부부 모름(미혼)", {"lhPreWed": None}),
                   ("대학생 예·혼인 여부 모름", {"lhStudent": True, "lhStudentIncome": True, "carValue": 0, "married": None}),
                   ("고령자 생일 빈칸", {"birth": ""}),
                   ("출산 여부 모름·청년 1인 120% 초과 140% 이하", {"hhIncomeYear": yr(URB[1] * 1.4), "income": yr(URB[1] * 1.4), "pregnant": None, "kidsMinor": None}),
                   ("임신 여부만 모름·자녀 0명·청년 1인 120% 초과 140% 이하", {"hhIncomeYear": yr(URB[1] * 1.4), "income": yr(URB[1] * 1.4), "pregnant": None}),
                   ("출산 없음 확인·청년 1인 120% 초과", {"hhIncomeYear": yr(URB[1] * 1.4), "income": yr(URB[1] * 1.4), "kidsMinor": 0})]:
        lh_add(H, HK, nm, ch, bH + " · 입력하지 않은 칸은 충족으로 보지 않음(2026-10-05 안전성 점검)")
    for nm, ch in [("경남 창원시 마산회원구", {"homeSido": "경남", "homeSigun": "창원시 마산회원구"}), ("경남 마산회원구(구만)", {"homeSido": "경남", "homeSigun": "마산회원구"}),
                   ("경남 '창원'", {"homeSido": "경남", "homeSigun": "창원"}), ("경남 '경남 창원시'", {"homeSido": "경남", "homeSigun": "경남 창원시"}), ("경남 '김해'", {"homeSido": "경남", "homeSigun": "김해"})]:
        lh_add(E2, ["일반"], nm, ch, bE2 + " · 사는 시·군 입력 표기(구만 쓰면 판단 불가)")
    # ---------- 17-1) 계약금 비율 (기능 contract_from_notice, 2026-10-08 제보 '계약금 10% 고정') ----------
    # 공고문 공급금액 표 '계약금(5%) 중도금(60%) 잔금(35%)' (정답 tests/golden/notices.json pay_ratio). 계약금 = (분양가 + 확장비) × 계약금 비율, 준비 여부 = 현금 ≥ 계약금.
    # 공고 원자료는 docs/listings.json 의 그 주택형(2026-10-08 수집)에 공고문 비율만 붙인 것 — 스위치가 꺼지면 예전처럼 10%.
    from decimal import Decimal, ROUND_HALF_UP
    CF = ROOT / "tests/judge/contract_listings.json"   # 공고 원자료 고정본 (처음 한 번 docs/listings.json 에서 떠 둠 — 공고가 마감돼 빠져도 사례가 그대로)
    if not CF.exists():
        src = {x["id"].strip(): x for x in json.loads((ROOT / "docs/listings.json").read_text(encoding="utf-8"))}
        keep = [v for k, v in src.items() if k.startswith(("2026910256-084.9199A", "2026000463-107.9722A", "2026000468-074.9845", "2026000386-059.9671A", "2026000409-059.9200A"))]
        CF.write_text(json.dumps(keep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LST = {x["id"].strip(): x for x in json.loads(CF.read_text(encoding="utf-8"))}
    GN = json.loads((ROOT / "tests/golden/notices.json").read_text(encoding="utf-8"))
    def man(eok_): return int((Decimal(str(eok_)) * Decimal(10000)).quantize(Decimal(1), ROUND_HALF_UP))   # 억 → 만원 (반올림)
    # ---------- 17-0) 거주의무 '적용되지 않습니다'와 전세 (2026-11-13 밤 자동 개선 — 본문 문장을 못 읽어 '확인 필요'로 남던 것) ----------
    # 정답 tests/golden/notices.json residence_duty 0 (2026000530·532 본문 '본 주택은 … 시행령 제60조의2에 따라 거주의무기간이 적용되지 않습니다', 1쪽 표 '거주의무기간 없음').
    # 규칙: 거주의무를 모르면 전세 가능 여부 '확인 필요'(check). 거주의무가 없고 비규제지역(1쪽 표 '비규제지역')이면 실거주·전입 의무로 전세가 막히지 않아
    # 주변 전세 시세가 있으면 '가능'(ok), 전세 시세가 없거나 전세 수요가 약하면(보증금 입력·세입자 구하기가 남음) '조건부'(cond).
    # 공고 원자료는 docs/listings.json 의 그 주택형(2026-11-13 수집)을 떠 둔 것(전세 판단에 안 쓰는 칸은 뺌)에 정답 거주의무만 넣은 것.
    D0 = ROOT / "tests/judge/duty0_listings.json"
    if not D0.exists():
        src = {x["id"].strip(): x for x in json.loads((ROOT / "docs/listings.json").read_text(encoding="utf-8"))}
        drop = ("mkt_comps", "jeonse_comps", "area_comps", "nearby", "sp_competition", "area_sp", "competition", "notice_quotes", "notice_ai", "mkt_basis",
                "special_units", "schedule", "pub_limits", "checks", "notice_conflicts")
        keep = [{a: b for a, b in v.items() if a not in drop} for k, v in src.items() if k in ("2026000530-084.3473A", "2026000532-093.7413A")]
        D0.write_text(json.dumps(keep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    d0 = 0
    for raw0 in json.loads(D0.read_text(encoding="utf-8")):
        nid = raw0["id"].split("-")[0]
        gd = GN[nid]["fields"]["residence_duty"]
        assert gd == 0 and raw0["regulated"] is False, nid   # 이 사례는 거주의무 없음·비규제지역 공고만
        for nm, duty in [("공고문 '거주의무기간이 적용되지 않습니다'", gd), ("거주의무를 못 읽음(예전)", None)]:
            raw = {**raw0, "residence_duty": duty, "duty_from": None, "duty_silent": False}
            want = "check" if duty is None else ("ok" if raw["jeonse"] is not None and not raw["jeonse_weak"] else "cond")
            d0 += 1
            add(id=f"duty0-{d0:02d}", fn="duty", listing=None, raw=raw, profile={}, expect={"s": want},
                basis=f"{GN[nid]['verified_from']} · {nm} · 1쪽 표 '비규제지역' · 전세 시세 {'있음' if raw['jeonse'] is not None else '없음'}")
    ci = 0
    for lid, nid in [("2026910256-084.9199A", "2026910256"), ("2026000463-107.9722A", "2026000463"), ("2026000468-074.9845", "2026000468"), ("2026000386-059.9671A", "2026000386")]:
        raw = LST.get(lid) or next((v for k, v in LST.items() if k.startswith(nid)), None)
        if raw is None:
            continue
        pr = GN[nid]["fields"]["pay_ratio"]
        raw = {**{k: v for k, v in raw.items() if k not in ("pay_ratio", "contract_split")}, "pay_ratio": pr, "contract_split": GN[nid]["fields"].get("contract_split")}
        cbase = Decimal(str(raw["price"])) + Decimal(str(raw.get("ext") or 0))
        a_on = man(cbase * Decimal(str(pr["contract"])))
        a_off = man(cbase * Decimal(str(raw.get("contract_rate") or 0.1)))
        cb = f"{GN[nid]['verified_from']} — 계약금 {int(pr['contract'] * 100)}% · 중도금 {int(pr['mid'] * 100)}%"
        for nm, feat, cash, want_amt, mid in [("공고문 비율 · 현금 = 계약금", True, a_on, a_on, pr["mid"]), ("공고문 비율 · 현금 1만원 모자람", True, a_on - 1, a_on, pr["mid"]),
                                         ("스위치 꺼짐(예전 10%) · 같은 현금", False, a_on, a_off, raw.get("mid_rate") or 0)]:
            ci += 1
            add(id=f"contract-{ci:02d}", fn="contract", listing=None, raw=raw, feature=feat, profile={"cash": cash, "liquid": 0, "deposit": 0, "income": 5000, "_set": ["cash", "liquid", "deposit", "income"]},
                expect={"amt": want_amt, "ok": cash >= want_amt, "mid": mid}, basis=f"{cb} — {nm}")
    # 공고문에서 비율을 못 읽은 공고: 스위치를 켜도 수집값(10%) 그대로
    lh = next((v for k, v in LST.items() if k.startswith("2026000409")), None)
    if lh:
        raw = {k: v for k, v in lh.items() if k not in ("pay_ratio", "contract_split")}
        want_amt = man((Decimal(str(raw["price"])) + Decimal(str(raw.get("ext") or 0))) * Decimal(str(raw.get("contract_rate") or 0.1)))
        ci += 1
        add(id=f"contract-{ci:02d}", fn="contract", listing=None, raw=raw, feature=True, profile={"cash": want_amt, "liquid": 0, "deposit": 0, "income": 5000, "_set": ["cash", "liquid", "deposit", "income"]},
            expect={"amt": want_amt, "ok": True, "mid": raw.get("mid_rate") or 0}, basis="의정부우정 A2 2026000409 — LH 표('계약금10%' 괄호 없음)는 읽지 않음 → 수집값 10% 그대로")

    # ---------- 17-1b) 대출 조건 상세 — 스트레스 DSR · 기존 대출 · 받을 신용대출 (기능 dsr_detail, 2026-11-23 운영자 요청) ----------
    # 근거(evidence/dsr/2026-11-23-rules.md): 금융위 3단계 스트레스 DSR 시행방안(2025-05-20) 표3 — 변동형 100%, 혼합형·주기형은 고정기간(변동주기) ÷ 만기 비중
    #   30% 미만 / 30~50% / 50~70% 에 혼합형 80·60·40%, 주기형 40·30·20% (지방은 2단계 60·40·20%, 30·20·10%), 70% 이상·순수 고정 미적용.
    #   스트레스 금리: 수도권(서울·경기·인천)·규제지역 3.0% (대출수요 관리 방안 FAQ 2025-10-15), 지방 1.5% × 기본 50% = 0.75% (2026 하반기 2단계 유지).
    #   DSR 40%(은행), 신용대출·마이너스통장(한도 기준)은 원금 ÷ 5년 + 이자(가계부채 관리 강화방안 2021-10-26), 신용대출 합계는 연소득 이내(6·27 방안).
    #   금리를 넣지 않으면 4%·신용 5% 가정(이 서비스 가정). 소득 기준 한도 = 연 상환 여력을 심사 금리(대출 금리 + 스트레스)·만기로 받을 수 있는 원금.
    # 공고 원자료는 docs/listings.json 의 그 주택형(2026-11-23 수집)을 떠 둔 것(대출 계산에 안 쓰는 칸은 뺌).
    QF = ROOT / "tests/judge/dsr_listings.json"
    if not QF.exists():
        src = {x["id"].strip(): x for x in json.loads((ROOT / "docs/listings.json").read_text(encoding="utf-8"))}
        drop = ("mkt_comps", "jeonse_comps", "area_comps", "nearby", "sp_competition", "area_sp", "competition", "notice_quotes", "notice_ai", "mkt_basis",
                "special_units", "schedule", "pub_limits", "checks", "notice_conflicts")
        pick = [next(v for v in src.values() if v.get("price") and f(v)) for f in (lambda v: v.get("regulated"), lambda v: v.get("capital") and not v.get("regulated"), lambda v: not v.get("capital") and not v.get("regulated"))]
        QF.write_text(json.dumps([{a: b for a, b in v.items() if a not in drop} for v in pick], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    QL = json.loads(QF.read_text(encoding="utf-8"))
    Q_REG, Q_CAP, Q_LOC = QL[0], QL[1], QL[2]
    def q_stress(kind, years, capital):
        base = 3.0 if capital else 1.5 * 0.5
        if kind == "fix": return 0.0
        if kind == "var": return base
        share = 5 / years
        tbl = {("mix", True): (0.8, 0.6, 0.4), ("mix", False): (0.6, 0.4, 0.2), ("cyc", True): (0.4, 0.3, 0.2), ("cyc", False): (0.3, 0.2, 0.1)}[(kind, capital)]
        return 0.0 if share >= 0.7 else base * tbl[0 if share < 0.3 else 1 if share < 0.5 else 2]
    def q_principal(annual_man, pct, years, repay):   # 연 상환 여력(만원) → 원금(만원)
        if annual_man <= 0: return 0.0
        r, n = pct / 100 / 12, years * 12
        if repay == "prin": return annual_man / (1 / years + r * (n + 1) / 2 / years)   # 원금균등: 연 원리금 = 전체 기간 평균
        return annual_man / 12 * (1 - (1 + r) ** -n) / r
    def q_round(v): return int(math.floor(v + 0.5))
    def q_case(tag, raw, loan, basis, income=8000, monthly=0, married=False, sp_income=0, sp_loan=0, feature=True):
        capital = bool(raw.get("capital") or raw.get("regulated"))
        prof = {"cash": 30000, "liquid": 0, "deposit": 0, "income": income, "loanMonthly": monthly, "married": married, "spouseIncome": sp_income, "spouseLoan": sp_loan, "_set": ["cash", "liquid", "deposit", "income"]}
        inc = income + (sp_income if married else 0)
        other = (monthly + (sp_loan if married else 0)) * 12
        if not feature:   # 스위치를 끄면 예전 계산: 심사 금리 7% · 30년 원리금균등 · 기존 대출 월 상환액
            exp = {"st": None, "years": None, "dsr": q_round(q_principal(max(0, inc * 0.4 - other), 7.0, 30, "eq")), "exist": None, "fut": None}
        else:
            kind, repay = loan.get("type", "var"), loan.get("repay", "eq")
            years = loan.get("years", 30)
            years = min(years, 30) if capital else years
            rate, cr = loan.get("rate", 4.0), loan.get("creditRate", 5.0) / 100
            credit, minus = loan.get("credit", 0), loan.get("minus", 0)
            fut = min(loan.get("futCredit", 0), max(0, inc - credit - minus)) if inc > 0 else loan.get("futCredit", 0)
            exist = (credit + minus + fut) / 5 + (credit + minus + fut) * cr + other
            st = q_stress(kind, years, capital)
            exp = {"st": q_round(st * 1000), "years": years, "dsr": q_round(q_principal(max(0, inc * 0.4 - exist), rate + st, years, repay)), "exist": q_round(exist), "fut": q_round(fut)}
        add(id=f"dsr-{tag}", fn="dsr", listing=None, raw=raw, feature=feature, loan=loan, profile=prof, expect=exp, basis=basis)
    for nm, raw, capital in (("reg", Q_REG, True), ("cap", Q_CAP, True), ("loc", Q_LOC, False)):
        zone = "수도권·규제지역 3.0%" if capital else "지방 1.5% × 50%"
        for kind in ("var", "mix", "cyc", "fix"):
            q_case(f"{nm}-{kind}-30", raw, {"type": kind}, f"{zone} · {kind} 30년 — 3단계 스트레스 DSR 표3 ({raw['name']})")
        q_case(f"{nm}-mix-20", raw, {"type": "mix", "years": 20}, f"{zone} · 혼합형 5년 고정 ÷ 20년 = 25% (30% 미만 칸)")
        q_case(f"{nm}-mix-10", raw, {"type": "mix", "years": 10}, f"{zone} · 혼합형 5년 고정 ÷ 10년 = 50% (50~70% 칸 — 경계)")
        q_case(f"{nm}-cyc-10", raw, {"type": "cyc", "years": 10}, f"{zone} · 주기형 5년 ÷ 10년 = 50% (50~70% 칸)")
        q_case(f"{nm}-var-40", raw, {"type": "var", "years": 40}, f"{zone} · 만기 40년" + (" → 수도권·규제지역 주담대 만기 30년 이내(6·27)" if capital else " (지방은 그대로 40년)"))
        q_case(f"{nm}-prin", raw, {"type": "mix", "repay": "prin", "rate": 3.5}, f"{zone} · 원금균등 3.5% — 연 원리금은 전체 기간 평균")
        q_case(f"{nm}-off", raw, {"type": "fix", "rate": 3.0, "credit": 5000}, "스위치 끔 → 예전 계산(심사 금리 7% · 30년 · 월 상환액 40만)", monthly=40, feature=False)
    q_case("credit", Q_CAP, {"credit": 3000, "minus": 2000}, "신용대출 3,000만·마이너스통장 한도 2,000만: (5,000 ÷ 5년) + 5,000 × 5% = 연 1,250만")
    q_case("credit-rate", Q_CAP, {"credit": 3000, "creditRate": 6.5, "rate": 4.2, "type": "cyc"}, "신용대출 3,000만 금리 6.5%: 600 + 195 = 연 795만 · 주담대 4.2% 주기형")
    q_case("other-monthly", Q_LOC, {"type": "mix"}, "그 밖의 대출 월 50만 = 연 600만", monthly=50)
    q_case("spouse", Q_CAP, {"credit": 1000}, "부부 합산: 소득 8,000 + 4,000, 배우자 대출 월 20만 포함", married=True, sp_income=4000, sp_loan=20)
    q_case("fut-at", Q_CAP, {"credit": 3000, "futCredit": 5000}, "받을 신용대출 5,000만: 신용 합계 8,000만 = 연소득 8,000만 (이내 — 전액)")
    q_case("fut-over", Q_CAP, {"credit": 3000, "futCredit": 5001}, "받을 신용대출 5,001만: 연소득을 1만 넘음 → 5,000만까지만")
    q_case("fut-minus", Q_CAP, {"minus": 9000, "futCredit": 2000}, "마이너스통장 한도 9,000만이 이미 연소득 8,000만을 넘음 → 받을 신용대출 0")
    q_case("fut-noincome", Q_CAP, {"futCredit": 2000}, "소득 미입력(0): 소득 기준 한도 0, 받을 신용대출은 그대로 2,000만", income=0)
    q_case("room-zero", Q_LOC, {"credit": 20000}, "신용대출 2억: 연 상환 5,000만 > 소득 8,000만 × 40% → 소득 기준 한도 0")

    # ---------- 17-1c) 생애최초·서민·실수요자 LTV (기능 first_home_ltv, 2026-11-23) ----------
    # 근거: 금융위 「10.15 주택시장 안정화 대책 관련 FAQ」(2025-10-17, https://fsc.go.kr/po020201/85466) 표 — 규제지역 주택구입 주담대 LTV 일반 40%·생애최초 70%·서민·실수요자 60%,
    #   서민·실수요자 = ①부부합산 연소득 9천만원 이하 ②주택가격(시가) 8억원 이하 ③무주택세대주 모두 충족, 생애최초 = 세대 구성원 모두 과거에 주택을 소유한 사실이 없는 자.
    #   6·27 방안: 생애최초 LTV 수도권·규제지역 80 → 70%, 그 밖의 지역 80% 유지. 비규제지역 일반 70%.
    # 집값 기준 대출액 = 분양가·주변 시세(있으면) 중 낮은 값 × LTV (예전부터의 계산). '주택가격 8억 이하'는 분양가·주변 시세 중 높은 값으로 본다(보수적 — 이 서비스의 해석).
    LF = ROOT / "tests/judge/ltv_listings.json"
    if not LF.exists():
        src = {x["id"].strip(): x for x in json.loads((ROOT / "docs/listings.json").read_text(encoding="utf-8"))}
        drop = ("mkt_comps", "jeonse_comps", "area_comps", "nearby", "sp_competition", "area_sp", "competition", "notice_quotes", "notice_ai", "mkt_basis",
                "special_units", "schedule", "pub_limits", "checks", "notice_conflicts")
        LF.write_text(json.dumps([{a: b for a, b in src[k].items() if a not in drop} for k in ("2026000472-075.7770", "2026000472-084.6686", "2026000535-079.9780")], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LL = json.loads(LF.read_text(encoding="utf-8"))
    def l_case(tag, raw, want, basis, feature=True, **prof):
        base = {"cash": 30000, "liquid": 0, "deposit": 0, "income": 8000, "household": "head", "selfOwn": False, "married": False, "hhNeverOwned": False, "_set": ["cash", "liquid", "deposit", "income"]}
        base.update(prof)
        lo = min(Decimal(str(raw["price"])), Decimal(str(raw["mkt_base"]))) if raw.get("mkt_base") else Decimal(str(raw["price"]))
        add(id=f"ltv-{tag}", fn="ltv", listing=None, raw=raw, feature=feature, profile=base,
            expect={"ltv": want, "amt": man(lo * Decimal(want) / Decimal(100))}, basis=basis + f" — {raw['name']} 분양가 {raw['price']}억 · 주변 시세 {raw.get('mkt_base') or '없음'}")
    RA, RB, RC = LL[0], LL[1], LL[2]   # 규제지역: 분양가 6.958·시세 7.36 / 분양가 7.85·시세 8.16 / 분양가 8.227·시세 7.28
    assert max(RA["price"], RA["mkt_base"]) <= 8 < RB["mkt_base"] and RB["price"] <= 8 < RC["price"] and RC["mkt_base"] <= 8
    l_case("reg-first", RC, 70, "규제지역 생애최초 70% (집값 8억 넘어도)", hhNeverOwned=True)
    l_case("reg-first-off", RC, 40, "스위치 끔 → 예전처럼 규제지역 40%", feature=False, hhNeverOwned=True)
    l_case("reg-first-owns", RC, 40, "세대 이력 '없음'이라 답했어도 지금 본인 집이 있으면 생애최초 아님", hhNeverOwned=True, selfOwn=True)
    l_case("reg-real", RA, 60, "규제지역 서민·실수요자 60%: 소득 8,000만 · 분양가·시세 모두 8억 이하 · 무주택세대주")
    l_case("reg-real-off", RA, 40, "스위치 끔 → 40%", feature=False)
    l_case("reg-real-inc-at", RA, 60, "서민·실수요자 소득 경계: 9,000만 (이하)", income=9000)
    l_case("reg-real-inc-over", RA, 40, "서민·실수요자 소득 경계: 9,001만 (초과) → 일반 40%", income=9001)
    l_case("reg-real-couple", RA, 40, "부부합산 5,000 + 4,500 = 9,500만 → 일반 40%", income=5000, married=True, spouseIncome=4500, spouseOwn=False)
    l_case("reg-real-mkt-over", RB, 40, "분양가 8억 이하지만 주변 시세 8억 초과 → 일반 40% (보수적)")
    l_case("reg-real-price-over", RC, 40, "분양가 8억 초과 → 일반 40%")
    l_case("reg-real-member", RA, 40, "세대원(세대주 아님) → 서민·실수요자 아님, 일반 40%", household="parents")
    l_case("reg-real-noincome", RA, 40, "소득 미입력(0) → 우대 없이 일반 40%", income=0)
    l_case("reg-unknown", RC, 40, "주택 소유 이력 미입력 → 생애최초로 보지 않음", hhNeverOwned=None)
    l_case("cap-first", Q_CAP, 70, "수도권 비규제 생애최초 70% (일반과 같음)", hhNeverOwned=True)
    l_case("cap-normal", Q_CAP, 70, "수도권 비규제 일반 70%")
    l_case("loc-first", Q_LOC, 80, "지방 생애최초 80%", hhNeverOwned=True)
    l_case("loc-normal", Q_LOC, 70, "지방 일반 70%")
    l_case("loc-first-off", Q_LOC, 70, "스위치 끔 → 지방 70%", feature=False, hhNeverOwned=True)

    # ---------- 17-1d) 정책대출 — 디딤돌·신생아 특례·보금자리론 자격과 한도 (기능 policy_loan, 2026-11-24 운영자 '정책대출도 진행') ----------
    # 근거(evidence/dsr/2026-11-24-policy.md): 주택금융공사 디딤돌대출 상품소개(https://www.hf.go.kr/ko/sub01/sub01_02_01.do) — 소득 6천(생애최초·2자녀 7천, 신혼 8.5천),
    #   평가액 5억(신혼·2자녀 6억)·85㎡, 한도 2억(생애최초 2.4억, 신혼·2자녀 3.2억), LTV 70%(생애최초 80%, 수도권·규제지역 70%), DTI 60%, 만 30세 미만 단독세대주 제외,
    #   만 30세 이상 미혼 단독세대주 3억·60㎡·1.5억(생애최초 2억). 디딤돌대출 맞춤형 관리방안(2024-11-06 정책브리핑): 수도권 아파트 등기 전 잔금대출 제한, 예외 = 신생아 특례 · 연소득 4천 이하의 3억 이하 주택.
    #   신생아 특례: 2년 안 출산(2023-01-01 이후 출생), 1.3억(맞벌이 2억, 한 사람 1.3억 이하), 9억·85㎡, 한도 4억(금융위 10·15 FAQ).
    #   보금자리론 상품소개(https://www.hf.go.kr/ko/sub01/sub01_01_01.do): 소득 7천(신혼 8.5천, 자녀 1명 9천, 2명 이상 1억), 6억(시세·감정가·매매가 모두), 한도 3.6억(생애최초 4.2억),
    #   LTV 70%·DTI 60%, 규제지역 10%p 차감(생애최초·실수요자(연소득 7천 이하) 제외).
    # 대출액 = min(상품 한도, 분양가·시세 중 낮은 값 × LTV, DTI 로 받을 수 있는 원금). DTI 원금 = (연소득 × DTI − 다른 대출 이자)를 금리 4%(가정)·30년 원리금균등으로. 집값 요건은 분양가·시세 중 높은 값.
    P_ASOF = "2026-11-24"
    def p_case(tag, key, raw, basis, ok, cap=None, ltv=70, dti=60, **prof):
        base = {"cash": 30000, "liquid": 0, "deposit": 0, "income": 5000, "household": "head", "selfOwn": False, "married": False, "hhNeverOwned": False, "birth": "1985-01-01", "hhSize": 3,
                "kidsMinor": 0, "_set": ["cash", "liquid", "deposit", "income"]}
        base.update(prof)
        inc = base["income"] + (base.get("spouseIncome", 0) if base.get("married") else 0)
        lo = min(raw["price"], raw["mkt_base"]) if raw.get("mkt_base") else raw["price"]
        if ok:
            room = inc * dti / 100
            r, n = 4.0 / 100 / 12, 360
            dti_loan = room / 12 * (1 - (1 + r) ** -n) / r
            loan = min(cap * 10000, lo * 10000 * ltv / 100, dti_loan)
            exp = {"ok": True, "cap": q_round(cap * 10000), "ltv": ltv, "dti": dti, "loan": q_round(loan)}
        else:
            exp = {"ok": False, "cap": None, "ltv": None, "dti": None, "loan": 0}
        add(id=f"policy-{tag}", fn="policy", listing=None, raw=raw, key=key, asOf=P_ASOF, profile=base, expect=exp,
            basis=basis + f" — {raw['name']} 분양가 {raw['price']}억·시세 {raw.get('mkt_base') or '없음'}·전용 {raw.get('area')}㎡·{'규제지역' if raw.get('regulated') else '수도권' if raw.get('capital') else '지방'}, 기준일 {P_ASOF}")
    PLOC, PCAP, PREG = Q_LOC, Q_CAP, LL[0]    # 지방 4.244억 84.9㎡ / 수도권 5.5932억(시세 5.61) 59.99㎡ / 규제지역 6.958억(시세 7.36) 75.8㎡
    # 디딤돌 (지방)
    p_case("didim-loc", "didim", PLOC, "지방 일반: 소득 5,000만 · 한도 2억", True, cap=2)
    p_case("didim-inc-at", "didim", PLOC, "소득 경계 6,000만 (이하)", True, cap=2, income=6000)
    p_case("didim-inc-over", "didim", PLOC, "소득 6,001만 (초과)", False, income=6001)
    p_case("didim-first", "didim", PLOC, "생애최초: 소득 7,000만까지 · 한도 2.4억 · 지방 LTV 80%", True, cap=2.4, ltv=80, income=7000, hhNeverOwned=True)
    p_case("didim-first-over", "didim", PLOC, "생애최초 소득 7,001만", False, income=7001, hhNeverOwned=True)
    p_case("didim-newly", "didim", PLOC, "신혼(혼인 2025-06-01, 7년 이내): 부부합산 8,500만 · 한도 3.2억", True, cap=3.2, income=5000, married=True, spouseIncome=3500, spouseOwn=False, marriedOn="2025-06-01")
    p_case("didim-newly-7y", "didim", PLOC, "혼인 2019-11-24 = 꼭 7년 → 신혼 아님, 부부합산 8,500만은 6,000만 초과", False, income=5000, married=True, spouseIncome=3500, spouseOwn=False, marriedOn="2019-11-24")
    p_case("didim-newly-7y-1d", "didim", PLOC, "혼인 2019-11-25 = 7년 하루 전 → 신혼", True, cap=3.2, income=5000, married=True, spouseIncome=3500, spouseOwn=False, marriedOn="2019-11-25")
    p_case("didim-kids2", "didim", PLOC, "2자녀: 소득 7,000만 · 한도 3.2억", True, cap=3.2, income=7000, kidsMinor=2)
    p_case("didim-member", "didim", PLOC, "세대주 아님", False, household="parents")
    p_case("didim-owner", "didim", PLOC, "지금 집 있음", False, selfOwn=True)
    p_case("didim-single-29", "didim", PLOC, "미혼 단독세대주 만 29세(1997-11-25생)", False, hhSize=1, birth="1997-11-25")
    p_case("didim-single-30", "didim", PLOC, "미혼 단독세대주 만 30세(1996-11-24생)지만 집값 4.244억 > 3억", False, hhSize=1, birth="1996-11-24")
    p_case("didim-cap", "didim", PCAP, "수도권 새 아파트: 등기 전 잔금대출 제한(소득 5,000만)", False)
    p_case("didim-cap-low", "didim", PCAP, "수도권 · 소득 4,000만이어도 집값 5.61억 > 3억 → 예외 아님", False, income=4000)
    # 신생아 특례 (수도권·규제지역도 가능)
    p_case("baby-cap", "baby", PCAP, "수도권 · 막내 2025-12-01생 · 소득 1억: 한도 4억", True, cap=4, income=10000, youngestBirth="2025-12-01")
    p_case("baby-reg", "baby", PREG, "규제지역 6.958억 · 소득 1.3억 (이하)", True, cap=4, income=13000, youngestBirth="2025-12-01")
    p_case("baby-inc-over", "baby", PREG, "외벌이 1억 3,001만", False, income=13001, youngestBirth="2025-12-01")
    p_case("baby-dual", "baby", PREG, "맞벌이 1.2억 + 8,000만 = 2억 (이하, 한 사람 1.3억 이하)", True, cap=4, income=12000, married=True, spouseIncome=8000, spouseOwn=False, marriedOn="2015-01-01", youngestBirth="2025-12-01")
    p_case("baby-dual-over", "baby", PREG, "맞벌이 1.2억 + 8,001만 = 2억 1만 (초과)", False, income=12000, married=True, spouseIncome=8001, spouseOwn=False, marriedOn="2015-01-01", youngestBirth="2025-12-01")
    p_case("baby-dual-one-high", "baby", PREG, "맞벌이지만 한 사람이 1.4억 → 1.3억 기준, 합 1.5억 초과", False, income=14000, married=True, spouseIncome=1000, spouseOwn=False, marriedOn="2015-01-01", youngestBirth="2025-12-01")
    p_case("baby-2y", "baby", PCAP, "막내 2024-11-24생 = 꼭 2년 → 2년 안 아님", False, income=10000, youngestBirth="2024-11-24")
    p_case("baby-2y-1d", "baby", PCAP, "막내 2024-11-25생 = 2년 하루 전", True, cap=4, income=10000, youngestBirth="2024-11-25")
    p_case("baby-none", "baby", PCAP, "막내 생일 미입력", False, income=10000)
    p_case("baby-first-loc", "baby", PLOC, "지방 생애최초 LTV 80%", True, cap=4, ltv=80, income=10000, youngestBirth="2025-12-01", hhNeverOwned=True)
    # 보금자리론
    p_case("bogeum-cap", "bogeum", PCAP, "수도권 5.61억(6억 이하) · 소득 7,000만: 한도 3.6억", True, cap=3.6, income=7000)
    p_case("bogeum-inc-over", "bogeum", PCAP, "소득 7,001만", False, income=7001)
    p_case("bogeum-kid1", "bogeum", PCAP, "미성년 자녀 1명: 9,000만까지", True, cap=3.6, income=9000, kidsMinor=1)
    p_case("bogeum-kids2-over", "bogeum", PCAP, "자녀 2명: 1억 1만 (초과)", False, income=10001, kidsMinor=2)
    p_case("bogeum-first", "bogeum", PCAP, "생애최초 한도 4.2억", True, cap=4.2, income=7000, hhNeverOwned=True)
    p_case("bogeum-price", "bogeum", PREG, "규제지역 시세 7.36억 > 6억", False, income=7000)
    p_case("bogeum-member", "bogeum", PCAP, "세대주가 아니어도 무주택이면 가능", True, cap=3.6, income=7000, household="parents")
    p_case("bogeum-owner", "bogeum", PCAP, "지금 집 있음", False, income=7000, selfOwn=True)

    # ---------- 17-2) 실거주 의무와 전세 (2026-11-11 밤 자동 개선 — 제한사항 표 '거주의무 최초 입주가능일 5년' 을 못 읽어 '확인 필요'로 남던 것) ----------
    # 정답 tests/golden/notices.json residence_duty(원문 문장 직접 확인). 규칙(2026000528 본문 '■ 거주의무 안내 … 최초 입주가능일부터 3년 이내에 입주하여야 하고,
    # 해당 거주의무 개시일부터 5년 동안 계속 거주'): 거주의무 기간을 모르면 전세 가능 여부 '확인 필요'(check), 기간이 있고 최초 입주가능일 날짜가 없으면 3년 안에 들어가면 되니 전세 한 번만 '조건부'(cond).
    # 토지임대부(90일 안 입주)·지분적립형(거주의무기간 임대 금지)은 이 규칙이 아니라 사례에 넣지 않는다(다른 눈 검토 11-11 — 화면 판단은 운영자 판단 필요).
    # 공고 원자료는 docs/listings.json 의 그 주택형(2026-11-11 수집)을 떠 둔 것(전세 판단에 안 쓰는 시세 근거·경쟁률·근거 문장 칸은 뺌)에 정답 거주의무만 넣은 것.
    DF = ROOT / "tests/judge/duty_listings.json"
    if not DF.exists():
        src = {x["id"].strip(): x for x in json.loads((ROOT / "docs/listings.json").read_text(encoding="utf-8"))}
        drop = ("mkt_comps", "jeonse_comps", "area_comps", "nearby", "sp_competition", "area_sp", "competition", "notice_quotes", "notice_ai", "mkt_basis",
                "special_units", "schedule", "pub_limits", "checks", "notice_conflicts")
        keep = [{a: b for a, b in v.items() if a not in drop} for k, v in src.items() if k == "2026000528-084.7637A"]
        DF.write_text(json.dumps(keep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    di = 0
    for raw0 in json.loads(DF.read_text(encoding="utf-8")):
        nid = raw0["id"].split("-")[0]
        gd = GN[nid]["fields"]["residence_duty"]
        assert gd > 0, nid   # 이 사례는 거주의무가 있는 공고만 (없음 0 은 전세 다른 조건에 따라 달라 따로 두지 않음)
        for nm, duty in [(f"공고문 거주의무 {gd}년", gd), ("거주의무를 못 읽음(예전)", None)]:
            raw = {**raw0, "residence_duty": duty, "duty_from": None, "duty_silent": False}
            di += 1
            add(id=f"duty-{di:02d}", fn="duty", listing=None, raw=raw, profile={},
                expect={"s": "check" if duty is None else "cond"},
                basis=f"{GN[nid]['verified_from']} · 제한사항 표 '거주의무 최초 입주가능일 {gd}년' · 본문 '최초 입주가능일부터 3년 이내에 입주' — {nm}")

    # ---------- 17-3) 지역별 배정 비율 — 해당지역 30% · 경기 20% · 기타 50%, 50:50 (2026-12-21 밤 자동 개선 — 1쪽 표만 읽고 비율·경기 몫을 놓쳐 경기 6개월 이상 거주자를 '기타지역'으로 안내하던 것) ----------
    # 정답 tests/golden/notices.json residence(원문 직접 확인). 규칙(2026000640 <표1>): '① 해당 주택건설지역(평택시) 30% 공고일 현재 평택시 1년 이상 계속 거주자(25.12.17. 이전부터)
    #  ② 경기도 20% 공고일 현재 경기도 6개월 이상 계속 거주자(26.06.17. 이전부터) ③ 기타지역(전국) 50% 경기도(6개월 미만 거주자 포함), 전국' ·
    #  '평택시 1년 이상 거주자가 30% 우선공급에서 낙첨될 경우, 20% 물량의 경기도 6개월 이상 거주자와 다시 경쟁하며, 그래도 낙첨될 경우 나머지 50% 물량…' → 노릴 수 있는 몫: 해당 100 · 경기 20+50 · 기타 50.
    # 공고 원자료는 docs/listings.json 의 그 주택형(2026-12-21 수집)을 떠 둔 것(판정에 안 쓰는 칸은 뺌)에 정답 거주 요건만 넣은 것. few: 몫이 따로 있으므로 '경쟁이 있으면 기회가 적어요'라고 하지 않는다.
    RF = ROOT / "tests/judge/region_listings.json"
    rraw = {x["id"].split("-")[0]: x for x in json.loads(RF.read_text(encoding="utf-8"))}
    ri = 0
    for nid, sido, gun, asince, ssince, v, pct, why in [
        ("2026000640", "경기", "평택시", "2025-12-17", "2025-12-17", "해당지역", 100, "평택 1년(기준일 당일 전입) → 해당지역 30% 부터"),
        ("2026000640", "경기", "평택시", "2025-12-18", "2025-12-18", "기타경기", 70, "평택 1년에 하루 모자람 · 경기 6개월 이상 → 경기 몫 20% 부터"),
        ("2026000640", "경기", "평택시", "2026-06-18", "2026-06-18", "기타지역", 50, "평택·경기 모두 6개월에 하루 모자람 → 기타지역 50%"),
        ("2026000640", "경기", "수원시", "2026-06-17", "2026-06-17", "기타경기", 70, "경기 6개월(기준일 당일 전입) → 경기 몫"),
        ("2026000640", "경기", "수원시", "2026-06-18", "2026-06-18", "기타지역", 50, "경기 6개월에 하루 모자람 → 기타지역"),
        ("2026000640", "서울", "", "2015-01-01", "2015-01-01", "기타지역", 50, "서울 → 기타지역(전국)"),
        ("2026000628", "인천", "계양구", "2026-12-01", "2026-12-01", "해당지역", 100, "인천(거주기간 요건 없음) → 해당지역 50% 부터"),
        ("2026000628", "서울", "", "2015-01-01", "2015-01-01", "기타지역", 50, "서울 → '기타지역 거주자(서울특별시 및 경기도 거주자) 50%'"),
        ("2026000628", "경기", "수원시", "2015-01-01", "2015-01-01", "기타지역", 50, "경기 → 기타지역 50%"),
    ]:
        raw = {**rraw[nid], "residence": GN[nid]["fields"]["residence"]}
        ri += 1
        add(id=f"region-{ri:02d}", fn="region", listing=None, raw=raw,
            profile={"homeSido": sido, "homeSigun": gun, "areaSince": asince, "sidoOwnSince": ssince, "sidoSince": ssince},
            expect={"s": "ok", "v": v, "pct": pct, "few": False}, basis=f"{GN[nid]['verified_from']} — {why}")
    # 17-3b) 기타지역 몫 0% (2026-12-25 밤 자동 개선 — 몫이 0% 라 '노릴 수 있는 몫 0세대'로 보이던 것). 규칙(2026000621 <표1>): '① 해당 주택건설지역(의정부시) 100%
    #  ② 기타지역(수도권) 0% … 해당지역 거주자 신청 결과 미달된 물량은 기타지역(수도권) 거주자에게 공급' → 기타지역 거주자도 신청은 되지만(ok·'기회가 적어요') 몫이 없어
    #  남는 물량만 받는다: pct 0, 세대 수는 셀 수 없음(reach None — 신혼부부 특별공급 19세대 중 '0세대'가 아님). 해당지역 거주자는 전체(100).
    for nid, sido, gun, v, pct, few, reach, why in [
        ("2026000621", "경기", "의정부시", "해당지역", 100, False, 19, "의정부시 거주(거주기간 요건 없음) → 해당지역 100%, 신혼부부 19세대 전체"),
        ("2026000621", "경기", "수원시", "기타지역", 0, True, None, "경기 수원 → 기타지역 몫 0% — 해당지역 미달 물량만"),
        ("2026000621", "서울", "", "기타지역", 0, True, None, "서울 → 기타지역(수도권) 몫 0% — 해당지역 미달 물량만"),
    ]:
        raw = {**rraw[nid], "residence": GN[nid]["fields"]["residence"]}
        ri += 1
        add(id=f"region-{ri:02d}", fn="region", listing=None, raw=raw,
            profile={"homeSido": sido, "homeSigun": gun, "areaSince": "2015-01-01", "sidoOwnSince": "2015-01-01", "sidoSince": "2015-01-01"},
            expect={"s": "ok", "v": v, "pct": pct, "few": few, "reach": reach}, basis=f"{GN[nid]['verified_from']} — {why}")

    # ---------- 18) SH 임대 자격 (기능 sh_judge, 2026-10-06 SH 2단계) ----------
    # 공고 조건은 tests/judge/sh_notices.json — 정답 데이터(tests/golden/sh_rental.json terms, 공고문 원문을 직접 읽은 값)에서 만든 것(파서 결과 아님).
    # 같은 rentalJudge 규칙 + SH 공고문 규칙: 신혼·신생아 매입임대 Ⅰ(310650) 소득 70%(배우자 소득 있으면 90%)·2인 +10%p, 총자산 34,500만원(출산 1명 37,900·2명 41,300),
    # 자동차 4,542만원(4,996·5,451), 신생아가구 '24.10.1. 이후 출생·태아, 신혼 혼인신고일 '19.10.1.~, 6세 이하 자녀 '19.10.1. 이후 출생, 지원대상 한부모가족 소득·자산검증 불필요 /
    # Ⅱ(310653) 소득 130%(200%)·2인 +10%p, 총자산 36,200만원(39,600·43,100), 자동차 개별 기준 없음, 혼인가구 /
    # 청년 매입임대(310950) 만 19~39세(출생 1986.10.03.~2007.10.02.)·미혼·본인 무주택·세대 소득 100%(1인 120%·2인 110%)·세대 총자산 34,500만원·자동차 4,542만원, 출산 가산 없음.
    shg = json.loads((ROOT / "tests/golden/sh_rental.json").read_text(encoding="utf-8"))["notices"]
    SHN = {f"SH-{g['seq']}": {"id": f"SH-{g['seq']}", "org": "SH", "name": g["title"], "type": g["type"], "posted": g["posted"], "judge_type": True,
                              "terms": g["terms"]} for g in shg if g.get("terms")}
    (ROOT / "tests/judge/sh_notices.json").write_text(json.dumps(list(SHN.values()), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LHN.update(SHN)
    S1, S2, SY = "SH-310650", "SH-310653", "SH-310950"
    sh_nw = {"married": True, "marriedOn": "2022-05-01", "birth": "1993-03-01", "hhSize": 2, "income": 3000, "spouseIncome": 0, "hhIncomeYear": 4000,
             "kidsMinor": 0, "pregnant": False, "homeSido": "서울", "lhSingleParent": False}
    b1 = "SH 신혼·신생아 매입임대Ⅰ 2026980206 '2 신청자격'·'4 소득 및 자산 등 기준'(공고일 2026-09-30)"
    b2 = "SH 신혼·신생아 매입임대Ⅱ 2026980205 '2 신청자격'·'4 소득 및 자산 등 기준'(공고일 2026-09-30)"
    bY = "SH 청년 특화형 매입임대(금천구) '2. 자격요건'·소득 및 자산 기준(공고일 2026-10-02)"
    K1 = ["신생아가구", "지원대상한부모", "신혼부부·한부모"]
    kid1 = {"kidsMinor": 1, "youngestBirth": "2025-01-01", "lhBirthKids": 1, "hhSize": 3}
    kid2 = {"kidsMinor": 2, "youngestBirth": "2025-01-01", "lhBirthKids": 2, "hhSize": 4}
    for nm, ch in [("2인 외벌이 80% 이하", {"hhIncomeYear": yr(URB[2] * 0.8)}), ("2인 외벌이 80% 초과", {"hhIncomeYear": yr(URB[2] * 0.8) + 1}),
                   ("2인 맞벌이 100% 이하", {"spouseIncome": 2000, "hhIncomeYear": yr(URB[2] * 1.0)}), ("2인 맞벌이 100% 초과", {"spouseIncome": 2000, "hhIncomeYear": yr(URB[2] * 1.0) + 1}),
                   ("2인 맞벌이·배우자 소득 모름(빈칸) 80% 초과", {"spouseIncome": 0, "_set": ["cash", "deposit", "income", "liquid", "spouseOwn"], "hhIncomeYear": yr(URB[2] * 0.8) + 1}),
                   ("3인 70% 이하(자녀 '23.1.1 출생)", {"hhSize": 3, "kidsMinor": 1, "youngestBirth": "2023-01-01", "lhBirthKids": 0, "hhIncomeYear": yr(URB[3] * 0.7)}),
                   ("3인 70% 초과(출산가구여도 소득 가산 없음)", dict(kid1, hhIncomeYear=yr(URB[3] * 0.7) + 1)),
                   ("혼인신고 2019-10-01(공고문 하한)", {"marriedOn": "2019-10-01"}), ("혼인신고 2019-09-30(하루 전)", {"marriedOn": "2019-09-30"}),
                   ("혼인 2015·6세 이하 자녀 2019-10-01 출생", {"marriedOn": "2015-01-01", "hhSize": 3, "kidsMinor": 1, "youngestBirth": "2019-10-01", "lhBirthKids": 0}),
                   ("혼인 2015·자녀 2019-09-30 출생", {"marriedOn": "2015-01-01", "hhSize": 3, "kidsMinor": 1, "youngestBirth": "2019-09-30", "lhBirthKids": 0}),
                   ("신생아 2024-10-01 출생", {"married": False, "marriedOn": "", "kidsMinor": 1, "youngestBirth": "2024-10-01", "lhBirthKids": 1}),
                   ("신생아 2024-09-30 출생(하루 전)", {"married": False, "marriedOn": "", "kidsMinor": 1, "youngestBirth": "2024-09-30", "lhBirthKids": 1}),
                   ("미혼 임신 중(태아)", {"married": False, "marriedOn": "", "pregnant": True, "lhBirthKids": 1}),
                   ("미혼·자녀 없음·임신 여부 모름", {"married": False, "marriedOn": "", "pregnant": None, "hhSize": 1}),
                   ("미혼 1인·자녀 없음", {"married": False, "marriedOn": "", "hhSize": 1, "lhPreWed": False}),
                   ("예비신혼부부 예", {"married": False, "marriedOn": "", "lhPreWed": True, "spouseOwn": False}),
                   ("지원대상 한부모 예·소득 높음(검증 면제)", {"married": False, "marriedOn": "", "kidsMinor": 1, "youngestBirth": "2015-01-01", "lhBirthKids": 0, "shSupportSingle": True, "lhSingleParent": None, "hhIncomeYear": 20000, "realEstate": 60000}),
                   ("지원대상 한부모 모름", {"married": False, "marriedOn": "", "kidsMinor": 1, "youngestBirth": "2015-01-01", "lhBirthKids": 0, "lhSingleParent": None}),
                   ("지원대상 한부모 아니요·6세 이하 자녀 한부모", {"married": False, "marriedOn": "", "kidsMinor": 1, "youngestBirth": "2021-01-01", "lhBirthKids": 0, "shSupportSingle": False, "lhSingleParent": True}),
                   ("총자산 34,500만", {"realEstate": 34500 - 3000}), ("총자산 34,501만(출산 없음)", {"realEstate": 34500 - 3000 + 1}),
                   ("총자산 37,900만·출산 1명", dict(kid1, realEstate=37900 - 3000, hhIncomeYear=4000)), ("총자산 37,901만·출산 1명", dict(kid1, realEstate=37900 - 3000 + 1, hhIncomeYear=4000)),
                   ("총자산 41,300만·출산 2명", dict(kid2, realEstate=41300 - 3000, hhIncomeYear=4000)), ("총자산 41,301만·출산 2명", dict(kid2, realEstate=41300 - 3000 + 1, hhIncomeYear=4000)),
                   ("총자산 36,000만·출산 자녀 수 모름", {"realEstate": 33000, "kidsMinor": 1, "youngestBirth": "2025-01-01", "hhSize": 3}),
                   ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만", {"carValue": 4543}),
                   ("자동차 4,996만·출산 1명", dict(kid1, carValue=4996)), ("자동차 4,997만·출산 1명", dict(kid1, carValue=4997)),
                   ("자동차 5,451만·출산 2명", dict(kid2, carValue=5451)), ("자동차 5,452만·출산 2명", dict(kid2, carValue=5452)),
                   ("세대에 집", {"selfOwn": True}), ("가구원 수 모름", {"hhSize": None})]:
        lh_add(S1, K1, nm, dict(sh_nw, **ch), b1)
    K2 = K1 + ["혼인가구"]
    for nm, ch in [("혼인 2010·자녀 없음(혼인가구)", {"marriedOn": "2010-01-01"}), ("2인 외벌이 140% 이하", {"hhIncomeYear": yr(URB[2] * 1.4)}), ("2인 외벌이 140% 초과", {"hhIncomeYear": yr(URB[2] * 1.4) + 1}),
                   ("2인 맞벌이 210% 이하", {"spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 2.1)}), ("2인 맞벌이 210% 초과", {"spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 2.1) + 1}),
                   ("3인 130% 이하", {"hhSize": 3, "kidsMinor": 1, "youngestBirth": "2022-01-01", "lhBirthKids": 0, "hhIncomeYear": yr(URB[3] * 1.3)}),
                   ("3인 맞벌이 200% 초과", {"hhSize": 3, "kidsMinor": 1, "youngestBirth": "2022-01-01", "lhBirthKids": 0, "spouseIncome": 3000, "hhIncomeYear": yr(URB[3] * 2.0) + 1}),
                   ("자동차 9,000만(개별 기준 없음)", {"carValue": 9000}), ("총자산 36,200만", {"realEstate": 36200 - 3000}), ("총자산 36,201만", {"realEstate": 36200 - 3000 + 1}),
                   ("총자산 39,600만·출산 1명", dict(kid1, realEstate=39600 - 3000)), ("총자산 39,601만·출산 1명", dict(kid1, realEstate=39600 - 3000 + 1)),
                   ("미혼(혼인가구 아님)", {"married": False, "marriedOn": "", "lhPreWed": False}), ("혼인 여부 모름", {"married": None})]:
        lh_add(S2, K2, nm, dict(sh_nw, **ch), b2)
    sh_y = {"married": False, "birth": "1996-05-01", "hhSize": 1, "income": 3000, "hhIncomeYear": 3000, "homeSido": "서울"}
    for nm, ch in [("만 39세(1986-10-03 출생)", {"birth": "1986-10-03"}), ("만 40세(1986-10-02 출생)", {"birth": "1986-10-02"}),
                   ("만 19세(2007-10-02 출생)", {"birth": "2007-10-02"}), ("만 18세(2007-10-03 출생)", {"birth": "2007-10-03"}),
                   ("혼인 중", {"married": True, "marriedOn": "2024-01-01"}), ("1인 120% 이하", {"hhIncomeYear": yr(URB[1] * 1.2), "income": yr(URB[1] * 1.2)}),
                   ("1인 120% 초과", {"hhIncomeYear": yr(URB[1] * 1.2) + 1, "income": yr(URB[1] * 1.2) + 1}),
                   ("부모님 세대 3인 100% 이하(세대 소득)·부모님 집 없음", {"household": "parents", "parentsOwn": False, "hhHomes": "0", "hhSize": 3, "income": 2000, "hhIncomeYear": yr(URB[3] * 1.0)}),
                   ("부모님 세대·부모님 집 있음(세대 전원 조회라 확인)", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3, "income": 2000, "hhIncomeYear": yr(URB[3] * 1.0)}),
                   ("부모님 세대·부모님 집 모름", {"household": "parents", "parentsOwn": None, "hhHomes": "", "hhSize": 3, "income": 2000, "hhIncomeYear": yr(URB[3] * 1.0)}),
                   ("부모님 세대 3인 100% 초과(본인 소득은 낮음)", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3, "income": 2000, "hhIncomeYear": yr(URB[3] * 1.0) + 1}),
                   ("본인 집 있음", {"selfOwn": True}), ("세대 총자산 34,500만", {"realEstate": 34500 - 3000}), ("세대 총자산 34,501만", {"realEstate": 34500 - 3000 + 1}),
                   ("총자산 34,501만·출산 자녀 있음(가산 없음)", {"realEstate": 34500 - 3000 + 1, "kidsMinor": 1, "youngestBirth": "2025-01-01", "lhBirthKids": 1, "hhSize": 2}),
                   ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만", {"carValue": 4543}), ("생일 모름", {"birth": ""})]:
        lh_add(SY, ["청년"], nm, dict(sh_y, **ch), bY)
    # 장기전세 (기능 sh_jeonse, 2026-10-07): 제51차 공고문 4. 신청자격 — 서울 거주 성년 무주택세대구성원, 소득 60㎡ 이하 105%(맞벌이 140%)·60㎡ 초과 150%(맞벌이 200%),
    # 출산가구 +10/20%p(맞벌이와 중복 없음), 총자산 66,200만원(72,800·79,400), 자동차 4,542만원(4,996·5,451), 상계장암지구는 의정부시 거주자 포함
    SJ = "SH-309467"
    bJ = "SH 제51차 장기전세주택(2026000432·430) '4. 신청자격' 20~24쪽·소득표(공고일 2026-08-31)"
    KJ = ["일반·60이하", "일반·60초과"]
    sh_j = {"married": True, "marriedOn": "2018-01-01", "birth": "1988-01-01", "hhSize": 3, "kidsMinor": 1, "youngestBirth": "2020-01-01", "lhBirthKids": 0, "pregnant": False,
            "income": 5000, "spouseIncome": 0, "hhIncomeYear": yr(URB[3] * 1.0), "homeSido": "서울", "homeSigun": "", "spouseOwn": False}
    jk1 = {"youngestBirth": "2024-01-01", "lhBirthKids": 1, "kidsMinor": 1}
    jk2 = {"youngestBirth": "2024-01-01", "lhBirthKids": 2, "kidsMinor": 2, "hhSize": 4}
    for nm, ch in [("3인 외벌이 105% 이하", {"hhIncomeYear": yr(URB[3] * 1.05)}), ("3인 외벌이 105% 초과", {"hhIncomeYear": yr(URB[3] * 1.05) + 1}),
                   ("3인 외벌이 150% 이하", {"hhIncomeYear": yr(URB[3] * 1.5)}), ("3인 외벌이 150% 초과", {"hhIncomeYear": yr(URB[3] * 1.5) + 1}),
                   ("3인 맞벌이 140% 이하", {"spouseIncome": 3000, "hhIncomeYear": yr(URB[3] * 1.4)}), ("3인 맞벌이 140% 초과", {"spouseIncome": 3000, "hhIncomeYear": yr(URB[3] * 1.4) + 1}),
                   ("3인 맞벌이 200% 이하", {"spouseIncome": 3000, "hhIncomeYear": yr(URB[3] * 2.0)}), ("3인 맞벌이 200% 초과", {"spouseIncome": 3000, "hhIncomeYear": yr(URB[3] * 2.0) + 1}),
                   ("3인 맞벌이·배우자 소득 빈칸 140% 이하", {"spouseIncome": 0, "_set": ["cash", "deposit", "income", "liquid", "spouseOwn"], "hhIncomeYear": yr(URB[3] * 1.4)}),
                   ("출산 1명 3인 115% 이하", dict(jk1, hhIncomeYear=yr(URB[3] * 1.15))), ("출산 1명 3인 115% 초과", dict(jk1, hhIncomeYear=yr(URB[3] * 1.15) + 1)),
                   ("출산 2명 4인 125% 이하", dict(jk2, hhIncomeYear=yr(URB[4] * 1.25))), ("출산 2명 4인 125% 초과", dict(jk2, hhIncomeYear=yr(URB[4] * 1.25) + 1)),
                   ("출산 1명+그 전 자녀 4인 125% 이하", {"youngestBirth": "2024-01-01", "lhBirthKids": 1, "kidsMinor": 2, "hhSize": 4, "hhIncomeYear": yr(URB[4] * 1.25)}),
                   ("출산 자녀 수 모름 3인 110%", {"youngestBirth": "2024-01-01", "lhBirthKids": None, "hhIncomeYear": yr(URB[3] * 1.1)}),
                   ("출산 2명·맞벌이 4인 141%(가산 중복 없음)", dict(jk2, spouseIncome=3000, hhIncomeYear=yr(URB[4] * 1.41))),
                   ("출산 2명·맞벌이 4인 170%(60초과: 맞벌이 200% 이내)", dict(jk2, spouseIncome=3000, hhIncomeYear=yr(URB[4] * 1.7))),
                   ("1인 미혼 105% 이하", {"married": False, "marriedOn": "", "hhSize": 1, "kidsMinor": 0, "youngestBirth": "", "income": yr(URB[1] * 1.05), "hhIncomeYear": yr(URB[1] * 1.05)}),
                   ("1인 미혼 105% 초과", {"married": False, "marriedOn": "", "hhSize": 1, "kidsMinor": 0, "youngestBirth": "", "income": yr(URB[1] * 1.05) + 1, "hhIncomeYear": yr(URB[1] * 1.05) + 1}),
                   ("경기 의정부시 거주(상계장암지구만)", {"homeSido": "경기", "homeSigun": "의정부시"}), ("경기 수원시 거주", {"homeSido": "경기", "homeSigun": "수원시"}),
                   ("경기 사는 시·군 모름", {"homeSido": "경기", "homeSigun": ""}), ("부산 거주", {"homeSido": "부산"}), ("사는 곳 모름", {"homeSido": ""}),
                   ("총자산 66,200만", {"realEstate": 66200 - 3000}), ("총자산 66,201만", {"realEstate": 66200 - 3000 + 1}),
                   ("총자산 72,800만·출산 1명", dict(jk1, realEstate=72800 - 3000)), ("총자산 72,801만·출산 1명", dict(jk1, realEstate=72800 - 3000 + 1)),
                   ("총자산 79,400만·출산 2명", dict(jk2, realEstate=79400 - 3000, hhIncomeYear=yr(URB[4] * 1.0))), ("총자산 79,401만·출산 2명", dict(jk2, realEstate=79400 - 3000 + 1, hhIncomeYear=yr(URB[4] * 1.0))),
                   ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만", {"carValue": 4543}),
                   ("자동차 4,996만·출산 1명", dict(jk1, carValue=4996)), ("자동차 4,997만·출산 1명", dict(jk1, carValue=4997)),
                   ("자동차 5,451만·출산 2명", dict(jk2, carValue=5451, hhIncomeYear=yr(URB[4] * 1.0))), ("자동차 5,452만·출산 2명", dict(jk2, carValue=5452, hhIncomeYear=yr(URB[4] * 1.0))),
                   ("세대에 집", {"selfOwn": True}), ("배우자 집", {"spouseOwn": True}), ("만 18세 세대원", {"birth": "2008-09-01", "married": False, "marriedOn": "", "household": "parents", "hhSize": 3}),
                   ("가구원 수 모름", {"hhSize": None})]:
        lh_add(SJ, KJ, nm, dict(sh_j, **ch), bJ)
    # 사회주택 (기능 sh_social, 2026-10-07): 공고문에서 확실히 읽힌 기준만 — 함께주택4호(310037, 공고일 2026-09-04 · 게시 09-09) 서울 거주(비거주자도 전입 조건)·무주택(청년은 본인, 그 밖 세대)·
    # 세대 소득 120%·총자산 청년 25,100만·신혼부부·1인가구 34,500만·자동차 4,542만·신혼 혼인 7년·예비신혼 / 망우(310672) 소득·무주택·청년 자산은 공고문 오기·불명확이라 판정 안 함,
    # 신혼부부·1인가구 33,700만·자동차 4,563만·청년 미혼 / 쌍문생활(310575) 청년 본인 무주택·총자산 25,400만·자동차 3,803만(소득은 지난해 표라 판정 안 함)
    SC1, SC2, SC3 = "SH-310037", "SH-310672", "SH-310575"
    bS1 = "SH 토지지원 사회주택 함께주택4호 '6 신청자격'(모집 공고일 2026-09-04)"
    bS2 = "SH 토지지원 사회주택 유니버설디자인하우스_망우 '02 입주신청 자격'(공고일 2026-09-28)"
    bS3 = "SH 토지임대부 사회주택 쌍문생활 '입주 신청 자격'·Q&A·소득기준 '전년도 도시근로자 … 120% 이하' 표 1인 4,317천원·2인 6,582천원·3인 9,152천원(공고일 2026-09-21)"
    KS = ["청년", "신혼부부", "1인가구"]
    sh_s = {"married": False, "marriedOn": "", "birth": "1996-05-01", "hhSize": 1, "income": 3000, "hhIncomeYear": 3000, "homeSido": "서울", "household": "head",
            "realEstate": 0, "carValue": 0, "cash": 3000, "lhPreWed": False}
    for nm, ch in [("1인 120% 이하", {"income": yr(URB[1] * 1.2), "hhIncomeYear": yr(URB[1] * 1.2)}), ("1인 120% 초과", {"income": yr(URB[1] * 1.2) + 1, "hhIncomeYear": yr(URB[1] * 1.2) + 1}),
                   ("만 39세(1986-09-05 출생, 공고일 09-04)", {"birth": "1986-09-05"}), ("만 40세(1986-09-04 출생)", {"birth": "1986-09-04"}),
                   ("부모님 세대 3인·부모님 집 있음(청년은 본인 무주택)", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3, "income": 2000, "hhIncomeYear": yr(URB[3] * 1.2)}),
                   ("부모님 세대 3인 120% 초과", {"household": "parents", "parentsOwn": False, "hhSize": 3, "income": 2000, "hhIncomeYear": yr(URB[3] * 1.2) + 1}),
                   ("신혼 2인 혼인 2019-09-04(7년 경계)", {"married": True, "marriedOn": "2019-09-04", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000}),
                   ("신혼 2인 혼인 2019-09-03(7년 초과)", {"married": True, "marriedOn": "2019-09-03", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000}),
                   ("신혼 2인 120% 초과", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": yr(URB[2] * 1.2) + 1}),
                   ("예비신혼부부 예", {"lhPreWed": True}), ("예비신혼부부 모름", {"lhPreWed": None}),
                   ("총자산 25,100만", {"realEstate": 25100 - 3000}), ("총자산 25,101만", {"realEstate": 25100 - 3000 + 1}),
                   ("총자산 34,500만", {"realEstate": 34500 - 3000}), ("총자산 34,501만", {"realEstate": 34500 - 3000 + 1}),
                   ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만", {"carValue": 4543}),
                   ("경기 거주(서울 직장 조건)", {"homeSido": "경기", "homeSigun": "성남시"}), ("본인 집 있음", {"selfOwn": True}),
                   ("2인 가구 미혼(1인가구 아님)", {"hhSize": 2, "household": "head", "kidsMinor": 1, "kidsOnDeed": 1, "hhIncomeYear": 4000}), ("가구원 수 모름", {"hhSize": None})]:
        lh_add(SC1, KS, nm, dict(sh_s, **ch), bS1)
    for nm, ch in [("미혼 1인(소득 3,000만)", {}), ("혼인 중 청년", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseOwn": False, "hhIncomeYear": 5000}),
                   ("총자산 33,700만", {"realEstate": 33700 - 3000}), ("총자산 33,701만", {"realEstate": 33700 - 3000 + 1}),
                   ("자동차 4,563만", {"carValue": 4563}), ("자동차 4,564만", {"carValue": 4564}), ("부산 거주(예비서울시민 가능)", {"homeSido": "부산"})]:
        lh_add(SC2, KS, nm, dict(sh_s, **ch), bS2)
    for nm, ch in [("기본", {}), ("1인 공고문 표 4,317천원 이하", {"income": yr(4317000), "hhIncomeYear": yr(4317000)}),
                   ("1인 표 초과·120% 계산 이하(확인)", {"income": yr(4317000) + 1, "hhIncomeYear": yr(4317000) + 1}),
                   ("1인 120% 계산 초과", {"income": yr(URB[1] * 1.2) + 1, "hhIncomeYear": yr(URB[1] * 1.2) + 1}),
                   ("3인 표 9,152천원 이하", {"hhSize": 3, "household": "parents", "parentsOwn": False, "hhIncomeYear": yr(9152000)}),
                   ("4인(표에 없음) 120% 계산 이하", {"hhSize": 4, "household": "parents", "parentsOwn": False, "hhIncomeYear": 5000}),
                   ("4인 120% 계산 초과", {"hhSize": 4, "household": "parents", "parentsOwn": False, "hhIncomeYear": yr(URB[4] * 1.2) + 1}),
                   ("부모님 집 있음(본인 무주택)", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3}),
                   ("본인 집", {"selfOwn": True}), ("혼인 중(미혼 요건 없음)", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseOwn": False}),
                   ("총자산 25,400만", {"realEstate": 25400 - 3000}), ("총자산 25,401만", {"realEstate": 25400 - 3000 + 1}),
                   ("자동차 3,803만", {"carValue": 3803}), ("자동차 3,804만", {"carValue": 3804}), ("만 40세", {"birth": "1986-09-20"})]:
        lh_add(SC3, ["청년"], nm, dict(sh_s, **ch), bS3)

    # 행복주택 (기능 sh_happy, 2026-10-08): SH 2026년 2차 행복주택(309337, 공고일 2026-08-28) — LH 행복주택과 같은 법령 기준.
    # 청년 만 19~39세(1986.8.29.~2007.8.28. 출생, 사회초년생은 나이 무관)·미혼·본인 무주택·해당 세대(세대원이면 본인) 소득 100%(1인 120·2인 110)·총자산 25,100만·자동차 4,542만 /
    # (예비)신혼부부·한부모 무주택세대구성원·혼인 7년 이내 또는 6세 이하 자녀·소득 100%(2인 110), 맞벌이 120%(2인 130)·34,500만·4,542만 / 고령자 만 65세 이상(1961.8.28. 이전 출생)·34,500만·4,542만 /
    # 대학생 본인+부모 소득·본인 총자산 10,800만·자동차 소유 불가
    HP = "SH-309337"
    bH = "SH 2026년 2차 행복주택(주택관리번호 2026-000428) '4. 신청자격 및 입주자 선정 방법' 4-1~4-6(공고일 2026-08-28)"
    sh_h = dict(sh_s, birth="1996-05-01")
    for nm, ch in [("청년 1인 120% 이하", {"income": yr(URB[1] * 1.2), "hhIncomeYear": yr(URB[1] * 1.2)}), ("청년 1인 120% 초과", {"income": yr(URB[1] * 1.2) + 1, "hhIncomeYear": yr(URB[1] * 1.2) + 1}),
                   ("만 39세(1986-08-29 출생)", {"birth": "1986-08-29"}), ("만 40세(1986-08-28 출생 · 사회초년생이면 가능)", {"birth": "1986-08-28"}),
                   ("만 18세(2007-08-29 출생 · 사회초년생이면 가능)", {"birth": "2007-08-29"}),
                   ("부모님 세대원 청년 본인 소득 1인 120% 이하", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3, "income": yr(URB[1] * 1.2), "hhIncomeYear": 9000, "youthAsset": 3000}),
                   ("부모님 세대원 청년 본인 소득 1인 120% 초과", {"household": "parents", "parentsOwn": False, "hhSize": 3, "income": yr(URB[1] * 1.2) + 1, "youthAsset": 3000}),
                   ("부모님 세대원 청년 본인 총자산 25,100만", {"household": "parents", "parentsOwn": False, "hhSize": 3, "youthAsset": 25100}),
                   ("부모님 세대원 청년 본인 총자산 25,101만", {"household": "parents", "parentsOwn": False, "hhSize": 3, "youthAsset": 25101}),
                   ("청년 총자산 25,100만", {"realEstate": 25100 - 3000}), ("청년 총자산 25,101만", {"realEstate": 25100 - 3000 + 1}),
                   ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만", {"carValue": 4543}),
                   ("청약통장 없음(입주 전 가입)", {"acctType": "none"}),
                   ("신혼 2인 외벌이 110% 이하", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": yr(URB[2] * 1.1)}),
                   ("신혼 2인 외벌이 110% 초과", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": yr(URB[2] * 1.1) + 1}),
                   ("신혼 2인 맞벌이 130% 이하", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "spouseOwn": False, "hhIncomeYear": yr(URB[2] * 1.3)}),
                   ("신혼 2인 맞벌이 130% 초과", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "spouseOwn": False, "hhIncomeYear": yr(URB[2] * 1.3) + 1}),
                   ("신혼 혼인 2019-08-28(7년 경계)", {"married": True, "marriedOn": "2019-08-28", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000, "kidsMinor": 0}),
                   ("신혼 혼인 2019-08-27(7년 초과·자녀 없음)", {"married": True, "marriedOn": "2019-08-27", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000, "kidsMinor": 0}),
                   ("신혼 총자산 34,500만", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000, "realEstate": 34500 - 3000}),
                   ("신혼 총자산 34,501만", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000, "realEstate": 34500 - 3000 + 1}),
                   ("예비신혼부부 예", {"lhPreWed": True, "hhSize": 2, "hhIncomeYear": 5000}),
                   ("고령자 만 65세(1961-08-28 출생)", {"birth": "1961-08-28"}), ("고령자 만 64세(1961-08-29 출생)", {"birth": "1961-08-29"}),
                   ("대학생 예·자동차 없음", {"lhStudent": True, "lhStudentIncome": True, "youthAsset": 5000, "carValue": 0}),
                   ("대학생 예·자동차 있음", {"lhStudent": True, "lhStudentIncome": True, "youthAsset": 5000, "carValue": 500}),
                   ("대학생 본인 총자산 10,801만", {"lhStudent": True, "lhStudentIncome": True, "youthAsset": 10801, "carValue": 0})]:
        lh_add(HP, ["청년", "신혼부부·한부모", "고령자", "대학생"], nm, dict(sh_h, **ch), bH)

    # 청년안심주택 (기능 sh_youth_safe, 2026-10-08): SH 2026년 2차 청년안심주택(공공임대)(309925, 공고일 2026-07-31) — 신청자 만 19~39세(1986.8.1.~2007.7.31. 출생).
    # 청년: 미혼·본인 무주택, 3순위 본인 소득 1인 120%(100% +20%p)·본인 총자산 25,100만·자동차 4,542만 — 넘으면 2순위(본인+부모 100%·34,500만)·1순위(수급자 등)라 확인, 본인 총자산 34,500만 초과·자동차 초과는 미충족.
    # 신혼부부: Ⅱ 기준 130%(2인 140%), 배우자 소득 있으면 200%(2인 210%)·총자산 36,200만(출산 1명 39,600·2명 43,100)·자동차 총자산 합산, 신생아 2024.8.1. 이후, 혼인 2019.8.1. 이후, 6세 이하 2019.8.1. 이후 출생
    YS = "SH-309925"
    bYS = "SH 2026년 2차 청년안심주택(공공임대) '5 신청자격 및 입주자 선정 방법' 5-1 청년·5-2 신혼부부Ⅰ·Ⅱ(공고일 2026-07-31)"
    sh_y = dict(sh_s, birth="1996-05-01", youthAsset=3000)
    nw = {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "spouseIncome": 0, "spouseOwn": False, "hhIncomeYear": 5000}
    for nm, ch in [("청년 본인 소득 1인 120% 이하", {"income": yr(URB[1] * 1.2), "hhIncomeYear": yr(URB[1] * 1.2)}),
                   ("청년 본인 소득 1인 120% 초과(2·1순위면 가능 — 확인)", {"income": yr(URB[1] * 1.2) + 1, "hhIncomeYear": yr(URB[1] * 1.2) + 1}),
                   ("부모님 세대원 3인 · 본인 소득 1인 120% 이하", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3, "income": yr(URB[1] * 1.2), "hhIncomeYear": 12000}),
                   ("세대주 3인(형제) · 본인 소득으로 판정", {"hhSize": 3, "kidsOnDeed": 0, "income": yr(URB[1] * 1.2), "hhIncomeYear": 15000}),
                   ("본인 총자산 25,100만", {"youthAsset": 25100}), ("본인 총자산 25,101만(2순위면 가능 — 확인)", {"youthAsset": 25101}),
                   ("본인 총자산 34,500만(확인)", {"youthAsset": 34500}), ("본인 총자산 34,501만(미충족)", {"youthAsset": 34501}),
                   ("본인 총자산 26,000만 · 자녀 정보 모름(청년은 출산 가산 없음)", {"youthAsset": 26000, "pregnant": None}),
                   ("자동차 4,542만", {"carValue": 4542}), ("자동차 4,543만(모든 순위 미충족)", {"carValue": 4543}),
                   ("미혼 부모 · 2023년 이후 출생 자녀 2명 · 자동차 5,000만(청년은 출산 가산 없음 → 미충족)", {"carValue": 5000, "kidsMinor": 2, "lhBirthKids": 2, "youngestBirth": "2025-03-01", "hhSize": 3, "kidsOnDeed": 2, "lhSingleParent": True}),
                   ("만 39세(1986-08-01 출생)", {"birth": "1986-08-01"}), ("만 40세(1986-07-31 출생)", {"birth": "1986-07-31"}),
                   ("본인 집 있음", {"selfOwn": True}),
                   ("신혼 2인 외벌이 140% 이하", dict(nw, hhIncomeYear=yr(URB[2] * 1.4))), ("신혼 2인 외벌이 140% 초과", dict(nw, hhIncomeYear=yr(URB[2] * 1.4) + 1)),
                   ("신혼 2인 맞벌이 210% 이하", dict(nw, income=4000, spouseIncome=4000, hhIncomeYear=yr(URB[2] * 2.1))),
                   ("신혼 2인 맞벌이 210% 초과", dict(nw, income=4000, spouseIncome=4000, hhIncomeYear=yr(URB[2] * 2.1) + 1)),
                   ("신혼 신청자 만 40세(1986-07-31 출생)", dict(nw, birth="1986-07-31")), ("신혼 신청자 만 39세(1986-08-01 출생)", dict(nw, birth="1986-08-01")),
                   ("혼인 2019-08-01(경계)", dict(nw, marriedOn="2019-08-01", kidsMinor=0)), ("혼인 2019-07-31 · 자녀 없음(혼인가구로 가능)", dict(nw, marriedOn="2019-07-31", kidsMinor=0)),
                   ("신생아 2024-08-01 출생 3인", dict(nw, kidsMinor=1, youngestBirth="2024-08-01", lhBirthKids=1, hhSize=3, kidsOnDeed=1)),
                   ("신혼 총자산 36,200만", dict(nw, realEstate=36200 - 3000)), ("신혼 총자산 36,201만", dict(nw, realEstate=36200 - 3000 + 1)),
                   ("신혼 출산 1명 총자산 39,600만", dict(nw, kidsMinor=1, youngestBirth="2025-02-01", lhBirthKids=1, hhSize=3, kidsOnDeed=1, realEstate=39600 - 3000)),
                   ("신혼 출산 1명 총자산 39,601만", dict(nw, kidsMinor=1, youngestBirth="2025-02-01", lhBirthKids=1, hhSize=3, kidsOnDeed=1, realEstate=39600 - 3000 + 1)),
                   ("신혼 자동차 6,000만(총자산에만 합산)", dict(nw, carValue=6000)), ("예비신혼부부 예", {"lhPreWed": True, "hhSize": 2, "hhIncomeYear": 5000})]:
        lh_add(YS, ["청년", "신생아가구", "신혼부부·한부모", "혼인가구"], nm, dict(sh_y, **ch), bYS)
    # 청년안심주택 3차(315688, 공고일 2026-12-28): 신혼부부Ⅱ 기타사항 '수급자(생계·의료·주거·교육급여), 지원대상 한부모가족, 차상위계층은 소득·자산검증 불필요'
    # — 지원대상 한부모가족(증명서)은 소득·자산을 보지 않음(소득이 높아도 소득 칸으로 막지 않음), 혼인 중이거나 미성년 자녀가 없으면 해당 없음 (2026-12-29 아침 자동 고치기)
    YS3 = "SH-315688"
    bYS3 = "SH 2026년 3차 청년안심주택(공공임대) 신혼부부Ⅱ 신청자격 '지원대상 한부모가족'·기타사항 '… 지원대상 한부모가족, 차상위계층은 소득·자산검증 불필요'(공고일 2026-12-28)"
    sp1 = dict(sh_s, birth="1993-05-01", married=False, kidsMinor=1, youngestBirth="2020-03-01", hhSize=2, kidsOnDeed=1, lhSingleParent=True, shSupportSingle=True)
    for nm, ch in [("지원대상 한부모 2인 · 소득 낮음", {"hhIncomeYear": 3000, "income": 3000}),
                   ("지원대상 한부모 2인 · 소득 2인 140% 초과(검증 면제)", {"hhIncomeYear": yr(URB[2] * 1.4) + 1, "income": yr(URB[2] * 1.4) + 1}),
                   ("지원대상 한부모 · 총자산 50,000만(검증 면제)", {"realEstate": 50000}),
                   ("한부모가족 증명서 없음(지원대상 아님)", {"shSupportSingle": False}),
                   ("혼인 중", {"married": True, "marriedOn": "2024-01-01", "shSupportSingle": None})]:
        lh_add(YS3, ["지원대상한부모"], nm, dict(sp1, **ch), bYS3)

    # 공고문을 잘못 읽은 경우 모의(tests/judge/lh_synthetic.json — 정답 공고를 복사해 기준 칸을 비우거나 '미적용'으로 바꾼 것. 실제 공고 아님)
    import copy
    syn = []
    sx = copy.deepcopy(LHN[K]); sx["id"] = "LH-SYN-EXCL"; sx["name"] = "모의: 원주태장4(740) 소득·자산·자동차를 '미적용'으로 잘못 읽음(완화 공고 아님)"
    for g in sx["terms"]["groups"]: g["income_pct"] = g["asset_manwon"] = g["car_manwon"] = "excluded"
    sn = copy.deepcopy(LHN[H]); sn["id"] = "LH-SYN-NULL"; sn["name"] = "모의: 부산문현2(806) 기준을 못 읽음(나이·무주택 범위·소득·맞벌이 가산·예비신혼부부) + 모르는 계층"
    for g in sn["terms"]["groups"]:
        g["income_pct"] = None if g["key"] != "대학생" else g["income_pct"]; g.pop("dual_add", None); g["homeless"] = None
        if "age_min" in g: g["age_min"] = g["age_max"] = None
    sn["terms"].pop("prewed_ok", None)
    sn["terms"]["groups"].append({"key": "산업단지 근로자", "name": "산업단지 근로자", "homeless": "household", "income_pct": {"1": 120, "2": 110, "3+": 100}, "asset_manwon": 34500, "car_manwon": 4542})
    sn["terms"]["unknown_groups"] = ["산업단지 근로자"]
    sd = copy.deepcopy(LHN[H]); sd["id"] = "LH-SYN-NODUAL"; sd["name"] = "모의: 부산문현2(806) 신혼 맞벌이 가산·청년 나이 상한을 못 읽음"
    for g in sd["terms"]["groups"]:
        g.pop("dual_add", None)
        if g["key"] == "청년": g["age_max"] = None
    sl = copy.deepcopy(LHN[E]); sl["id"] = "LH-SYN-LOCAL"; sl["name"] = "모의: 부산 영구임대(818) 거주 요건 문장은 있는데 지역을 못 읽음"
    sl["terms"]["local"] = None; sl["terms"]["local_unread"] = "현재 부산시에 거주하는 성년자"
    sp = copy.deepcopy(LHN["LH-2015122300020765"]); sp["id"] = "LH-SYN-PUBLIC"; sp["name"] = "모의: 마산삼계2 공공임대(765) 거주지역·청약통장 요건을 못 읽음"
    sp["terms"]["regions"] = None; sp["terms"]["account"] = None
    sa = copy.deepcopy(LHN["LH-2015122300020765"]); sa["id"] = "LH-SYN-ACCOUNT"; sa["name"] = "모의: 마산삼계2 공공임대(765) 청약통장 요건만 못 읽음"
    sa["terms"]["account"] = None
    su = copy.deepcopy(LHN[E]); su["id"] = "LH-SYN-UNCLEAR"; su["name"] = "모의: 부산 영구임대(818) 무주택 요건이 '무주택자로서'뿐(세대원 범위 없음, SH 사회주택 311375 모양)"
    for g in su["terms"]["groups"]: g["homeless"] = "self_unclear"
    syn += [sx, sn, sd, sl, sp, sa, su]
    (ROOT / "tests/judge/lh_synthetic.json").write_text(json.dumps(syn, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    LHN.update({x["id"]: x for x in syn})
    for nm, ch in [("부산 거주", {}), ("서울 거주", {"homeSido": "서울"})]:
        lh_add("LH-SYN-LOCAL", ["일반"], nm, ch, "모의 공고: 거주 요건 문장을 못 읽으면 거주 요건을 '확인'으로(요건 없음으로 보지 않음)")
    for nm, ch in [("경남·청약통장 있음", {"homeSido": "경남", "acctSince": "2020-01-01", "acctCount": 30}), ("통장 없음", {"homeSido": "경남", "acctType": "none"})]:
        lh_add("LH-SYN-PUBLIC", ["일반"], nm, ch, "모의 공고: 공공임대 거주지역·청약통장 요건을 못 읽으면 확인")
    for nm, ch in [("본인 집 있음(어느 쪽으로 읽어도 불가)", {"selfOwn": True}), ("세대 전체 0채(어느 쪽으로 읽어도 가능)", {}),
                   ("본인 무주택·부모님(같은 등본) 집 있음 → 확인", {"household": "parents", "parentsOwn": True, "hhHomes": "1", "hhSize": 3}),
                   ("본인 무주택·세대 주택 1채 → 확인", {"hhHomes": "1", "hhSize": 2}), ("본인 무주택·세대 주택 수 모름 → 확인", {"hhHomes": "", "hhSize": 2}),
                   ("본인 집 모름 → 확인", {"selfOwn": None, "hhHomes": ""})]:
        lh_add("LH-SYN-UNCLEAR", ["일반"], nm, ch, "모의 공고: 무주택 요건이 '무주택자로서'뿐이면 본인 집은 불가, 세대 0채는 가능, 그 사이는 확인 (SH 유니버설디자인하우스_장안 311375 '서울시에 거주하는 무주택자로서')")
    lh_add("LH-SYN-ACCOUNT", ["일반"], "경남·통장 없음", {"homeSido": "경남", "acctType": "none"}, "모의 공고: 공공임대 청약통장 요건만 못 읽어도 확인")
    for nm, ch in [("소득·자산 낮음", {}), ("소득·자산 높음", {"hhIncomeYear": 30000, "realEstate": 90000, "carValue": 9000})]:
        lh_add("LH-SYN-EXCL", ["일반"], nm, ch, "모의 공고: 완화 공고가 아닌데 기준을 '미적용'으로 읽으면 판정하지 않음(확인)")
    for nm, ch in [("기본", {}), ("혼인 중·맞벌이", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 1.3)}),
                   ("65세", {"birth": "1950-01-01"}), ("예비신혼부부 예", {"lhPreWed": True, "hhSize": 2})]:
        lh_add("LH-SYN-NULL", ["청년", "신혼부부·한부모", "고령자", "산업단지 근로자"], nm, ch, "모의 공고: 기준을 못 읽은 칸·모르는 계층은 '가능'이 될 수 없음")
    for nm, ch in [("31세 미혼(상한 못 읽음)", {}), ("맞벌이 2인 110% 초과 140% 이하(가산 못 읽음)", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 3000, "hhIncomeYear": yr(URB[2] * 1.3)}),
                   ("외벌이 2인 110% 이하", {"married": True, "marriedOn": "2024-01-01", "hhSize": 2, "income": 3000, "spouseIncome": 0, "hhIncomeYear": yr(URB[2] * 1.1)})]:
        lh_add("LH-SYN-NODUAL", ["청년", "신혼부부·한부모"], nm, ch, "모의 공고: 맞벌이 가산을 못 읽으면 가산 없이 판정하고 가산이 있어야 되는 구간은 확인 · 나이 한쪽 기준만 읽으면 확인")
    for nm, ch in [("총자산 1만원 초과·출산 여부 모름", {"realEstate": 24500 - 3000 + 1, "pregnant": None, "kidsMinor": None}), ("혼인 여부 빈 글자", {"married": ""})]:
        lh_add(E, ["일반"], nm, ch, bE + " · 모르는 칸")
    lh_add(H, ["대학생", "청년"], "혼인 여부 빈 글자·대학생 예", {"married": "", "lhStudent": True, "lhStudentIncome": True, "carValue": 0}, bH + " · 모르는 칸")

    # ---------- 19) 비워 둔 기본값 0 칸 (2026-10-06 사용자 '예치금 빈칸 0원' 제보 뒤 전부 점검, tools/qa/zero_default.cjs) ----------
    # 원칙(CLAUDE.md 4 · 2026-10-05 안전성 점검과 같음): 넣지 않은 칸은 '0원·없음'으로 단정하지 않는다. 넣은 값에 따라 결과가 달라지면 '확인 필요'.
    #  ① 혼인 중·배우자 명의 주택을 답하지 않음 → 무주택 세대 확인 (규칙 제2조제4호 무주택세대구성원 = 배우자(분리 배우자 포함) 포함)
    #  ② 혼인 중·배우자 소득을 넣지 않음 → 외벌이 기준으로 '불가'여도 맞벌이 기준(2026000414 신혼부부 200%·공공 일반 200%, 2026820010 신혼희망타운 200%) 안이면 확인.
    #     세대 소득도 넣지 않았으면 소득 자체를 모름 → 확인
    #  ③ 현금·예금·주식·전세보증금을 하나도 넣지 않음 → 총자산(신혼희망타운 '부동산+금융자산+기타자산+자동차−부채') 확인
    byid = {c["id"]: c for c in cases}
    def zv(src, cid, ch, unset, exp, basis):
        c = byid[src]; pr = dict(c["profile"], **ch); pr["_set"] = [k for k in ZERO_ALL if k not in unset]
        add(**{k: v for k, v in c.items() if k not in ("id", "profile", "expect", "basis")}, id=cid, profile=pr, expect=exp, basis=basis)
    zv("home-00", "zero-00", {}, ["spouseOwn"], {"s": "warn"}, "① 혼인 중·배우자 명의 주택을 답하지 않음 → 무주택 세대 확인 필요")
    zv("home-00", "zero-01", {}, [], {"s": "ok"}, "① 대조: 배우자 명의 주택 '없어요'라고 답함 → 무주택 충족")
    zv("home-00", "zero-02", {"spouseOwn": True, "hhHomes": "1"}, [], {"s": "fail"}, "① 대조: 배우자 명의 주택 '있어요' → 무주택 아님")
    zv("pub-009", "zero-03", {}, ["spouseIncome"], {"s": "warn"}, "② 2026000414 신혼부부 외벌이 140%(+출산 10%p) 초과 · 배우자 소득을 넣지 않음 → 맞벌이 200% 안이면 확인")
    zv("pub-009", "zero-04", {}, [], {"s": "fail"}, "② 대조: 배우자 소득 0원이라고 넣음(외벌이) → 기준 초과")
    zv("pub-009", "zero-05", {"hhIncomeYear": None}, ["spouseIncome"], {"s": "warn"}, "② 세대 소득·배우자 소득 모두 넣지 않음 → 세대 소득을 모름(본인 소득만으로 추정하지 않음)")
    zv("pub-006", "zero-10", {"hhIncomeYear": None}, ["spouseIncome"], {"s": "warn"}, "② 세대 소득·배우자 소득을 넣지 않음 · 본인 소득만으로는 100% 이하 → 세대 소득을 모르니 '가능'으로 단정하지 않음")
    zv("pubgen-01", "zero-06", {}, ["spouseIncome"], {"소득": "warn"}, "② 2026000414 공공 일반공급(60㎡ 이하) 100% 초과 · 배우자 소득을 넣지 않음 → 맞벌이 200% 안이면 확인")
    zv("pubgen-01", "zero-07", {}, [], {"소득": "fail"}, "② 대조: 배우자 소득 0원이라고 넣음 → 기준 초과")
    # 민영 특별공급의 청약통장 요건(6개월·지역별 예치금, 규칙 제40조 등) — 예치금을 넣지 않으면 '확인' (넣은 1,500만이면 원래 사례대로)
    for src, cid in [(next(c["id"] for c in cases if c["fn"] == "sp" and c["listing"].startswith("2026000453") and c.get("type") == tp and c["expect"].get("s") == "ok"), f"zero-sp-{tp}") for tp in ("newlywed", "newborn", "first", "elder")]:
        zv(src, cid, {"acctAmount": 0}, ["acctAmount"], {"s": "warn"} if byid[src]["expect"].get("stage") is None else {"s": "warn", "stage": byid[src]["expect"]["stage"]},
           "민영 특별공급 청약통장 요건(예치금) · 예치금을 넣지 않음 → 확인 필요 (" + src + " 조건에서 예치금만 비움)")
    tz = [c for c in cases if c["id"].startswith("town-") and c["expect"].get("총자산") == "ok"][0]["id"]
    zv(tz, "zero-08", {"cash": 0, "liquid": 0, "deposit": 0}, ["cash", "liquid", "deposit"], {"총자산": "warn"}, "③ 2026820010 신혼희망타운 총자산 · 현금·예금·주식·보증금을 하나도 넣지 않음 → 총자산 확인")
    zv(tz, "zero-09", {"cash": 0, "liquid": 0, "deposit": 0}, [], {"총자산": "ok"}, "③ 대조: 현금 등 0원이라고 넣음 → 총자산 충족")

    # ---------- 지분적립형 일반공급 소득은 면적과 관계없이 (2026-12-31 아침 자동 고치기, 2026000655 고양창릉 S-2) ----------
    # 공고문 '다자녀가구ㆍ신혼부부ㆍ생애최초ㆍ노부모부양ㆍ신생아 특별공급 및 일반공급은 아래 <표5> … 기준을 충족하여야 합니다'(면적 조건 없음, 공공주택 특별법 시행규칙 별표 6의5),
    # <표5> 일반공급 추첨공급(20%) '도시근로자 가구당 월평균소득액의 100% 7,533,763'(3인 이하, 원) — 금액은 원문에서 이 파일에 따로 옮겨 적는다.
    # 84㎡ 주택형도 소득 기준이 있다: 기준을 못 읽으면(-NOLIM) 공공분양처럼 '60㎡ 초과는 기준 없음'으로 넘기지 않고 확인 필요.
    EQ, EQ_INC3 = "2026000655-084.9800A", 7533763
    eq = dict(pub_base, homeSido="경기", homeSigun="고양시", acctSince="2014-01-01", acctCount=30, spouseIncome=0, income=0, hhSize=3)
    eq["_set"] = list(ZERO_ALL)
    for y in (9040, 9041):
        add(id=f"equity-{y}", fn="pubgen", listing=EQ, profile=dict(eq, hhIncomeYear=y), expect={"소득": "ok" if y * 10000 / 12 <= EQ_INC3 else "fail"},
            basis=f"2026000655 <표5> 일반공급 추첨공급 100% 3인 이하 월 7,533,763원 · 외벌이 3인 세대 연 {y}만원(월 {y * 10000 / 12:,.0f}원) · 84㎡도 적용(면적 조건 없음)")
    add(id="equity-nolim", fn="pubgen", listing=EQ + "-NOLIM", profile=dict(eq, hhIncomeYear=9040), expect={"소득": "warn"},
        basis="2026000655 지분적립형 일반공급 소득·총자산 기준은 면적과 관계없이 적용 — 공고문에서 기준을 못 읽으면 84㎡도 확인 필요('기준 없음'으로 넘기지 않음)")

    OUT.write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(cases)}건 → {OUT}")


if __name__ == "__main__":
    main()
