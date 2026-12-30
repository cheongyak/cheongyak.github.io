"""LH 임대 공고문에서 입주 자격 조건을 읽는다 (기능 lh_rental, 2026-10-05).

기존 분양 공고문 읽기(app/notice_pdf.py)와 따로 둔다 — 분양 판정에 영향이 없게.
읽는 것: 자격 완화 여부, 계층(대학생·청년·신혼부부·한부모·고령자·주거급여수급자·일반)별
무주택 범위, 소득 기준(퍼센트 또는 '배제'), 총자산·자동차 한도(만원 또는 '배제'), 소득 100% 금액표.
못 읽은 값은 None — 화면은 '공고문 확인'으로 보여주고 추측하지 않는다.
정답 데이터: tests/golden/lh_rental.json (공고문 원문을 읽어 확인한 값), 시험: tests/test_lh_terms.py.

근거 법령: 공공주택 특별법 시행규칙 별표 3(영구임대)·4(국민임대)·5(행복주택)·5의2(통합공공임대) —
법령 표는 퍼센트만 정하고 금액(총자산·자동차·소득 금액)은 공고문에 있다(evidence/law/public/)."""
from __future__ import annotations

import re
from typing import Optional

# 2025년 도시근로자 가구원수별 월평균소득 100% (1~8인, 원) — 화면 RENT_URBAN_2025 와 같아야 한다(tests/test_lh_terms.py). 수집이 공고문 표와 대조해 다르면 기록한다.
URBAN_2025 = {1: 3813363, 2: 5866270, 3: 8168429, 4: 8802202, 5: 9326985, 6: 9906263, 7: 10485541, 8: 11064819}
# 2026년 기준 중위소득 100% (보건복지부 고시 제2025-135호, 1~8인, 원/월) — 통합공공임대 공고문 '가구원수별 기준 중위소득' 표 ~100% 열(855·742 원문 확인).
# 8인 초과는 1인마다 959,198원 (공고문 표 아래 문장). 수집이 공고문 표와 대조해 다르면 '[검증·공고문 불일치]' (2026-10-05: 숫자가 붙어 칸이 밀려 110%·120% 열을 읽던 오류를 이것으로 잡는다)
MEDIAN_2026 = {1: 2564238, 2: 4199292, 3: 5359036, 4: 6494738, 5: 7556719, 6: 8555952, 7: 9515150, 8: 10474348}
MEDIAN_ADD_2026 = 959198

GROUP_KEYS = ("대학생", "청년", "신혼부부·한부모", "고령자", "주거급여수급자", "일반")


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text or "")


def _int(s: str) -> int:
    return int(s.replace(",", ""))


def _manwon(num: str, unit: str) -> int:
    v = _int(num)
    return v * 100 if unit.startswith("백만") else v // 10000 if unit == "원" else v


def _q(t: str, m, before=40, after=80) -> str:
    return t[max(0, m.start() - before): m.end() + after].strip()


def is_relaxed(t: str, name: str = "") -> bool:
    # '■ 입주자격 완화요건(금회 모집에 한하여 한시적 적용' (포항블루밸리 2015122300020963, 2026-10-31) — '완화요건' 뒤에 '(금회 모집' 이 있을 때만
    return bool(re.search(r"자격\s?완화|입주자격완화", name)) or bool(re.search(r"입주자격\s?완화\s?(주요내용|모집|조건|등)|【완화조건】|요건을 아래와 같이 완화|입주자격 요건\([^)]*\)을 완화|입주자격\s?완화\s?요건\s?\(금회\s?모집", t))


# ── 국민임대·영구임대 (계층 하나 '일반') ─────────────────────────────────────────

def _base_section(t: str) -> str:
    m = re.search(r"■\s?소득\s?및\s?자산\s?보유\s?기준", t) or re.search(r"소득\s?및\s?자산\s?보유\s?기준\s?■\s?구분", t)
    # 제목에 '(총자산가액, 자동차가액)'이 낀 꼴 '■ 소득 및 자산보유(총자산가액, 자동차가액) 기준 – 적용배제' (충주시 국민(매입)임대 자격완화 2015122300021229, 2026-12-19 아침 자동 고치기)
    m = m or re.search(r"■\s?소득\s?및\s?자산\s?보유\s?\(\s?총자산가액\s?,\s?자동차가액\s?\)\s?기준", t)
    return t[m.start(): m.start() + 2600] if m else ""


def _relax_section(t: str) -> str:
    m = re.search(r"입주자격\s?완화\s?(주요내용|내용)|완화조건|소득·총자산 배제|소득기준을 완화", t)
    return t[m.start(): m.start() + 900] if m else ""


def _base_excluded(sec: str):
    # 공주시 국민임대 자격완화 공고(2015122300020962, 2026-11-03 아침 자동 고치기): 기준 표 칸에 금액 대신 '배제'만 적은 꼴
    # '■ 소득 및 자산보유 기준(금회공고 한) 구분 소득 및 자산보유 기준 소득 배제 자산 총자산가액 배제 자동차가액 …( 4,542 )만원 이하'
    # (pdfplumber 는 '소득 배제 총자산가액 배제 자산' 순서). 표 머리 '구분 소득 및 자산보유 기준' 바로 뒤에 소득·총자산 '배제'가 둘 다 있을 때만 본다
    return re.search(r"구분\s?소득\s?및\s?자산\s?보유\s?기준\s?소득\s?배제\s?(?:자산\s?)?총자산가액\s?배제", sec)


def _general_terms(t: str, kind: str) -> tuple[dict, dict]:
    sec, rel = _base_section(t), _relax_section(t)
    both = rel + " " + sec
    q: dict = {}
    # 소득
    income = None
    m = (re.search(r"소득\s?(?:\(금회 배제\)|금회\s?소득배제|•\s?적용배제|•?\s?소득\s?기준\s?적용하지\s?아니함)", sec)
         or re.search(r"소득\s?기준\s?:\s?[^.]{0,40}요건\s?배제", sec)
         or re.search(r"소득\s?기준\s?가구원수별\s?소득기준\s?적용\s?(?:→|☞)\s?적용\s?배제", rel)
         or re.search(r"소득\s?요건\s?소득\s?요건\s?배제", rel)   # '소득 요건 소득요건 배제' (익산한스빌 2015122300020893, 2026-10-12 사용자 제보)
         # 기준 표의 '기존 | 완화' 두 열: '가구원수 기존 완화 소득기준 금액 … 1인가구 90% 3,432,027원이하 소득기준 적용 배제 2인가구 80%' (대구신서·경산삼주봉황 2015122300021018, 2026-11-12)
         or re.search(r"가구원수\s?기존\s?완화\s?소득\s?기준[^.]{0,60}?원\s?이하\s?소득\s?기준\s?적용\s?배제", sec)
         # 기준 표 머리가 '- 소득 기준(적용배제) 가구원수 본래조건 완화조건' — 본래·완화 두 열 (증평 송산5 2015122300021078, 2026-11-16)
         or re.search(r"소득\s?기준\s?\(\s?적용\s?배제\s?\)\s?가구원수\s?본래\s?조건\s?완화\s?조건", sec)
         # 기준 표 칸이 '소득 소득요건 제한 없음' (통영안정 국민임대 자격완화 2015122300021063, 2026-11-16)
         or re.search(r"소득\s?및\s?자산보유\s?기준\s?소득\s?소득\s?요건\s?제한\s?없음\s?총자산", sec)
         # 기준 표 칸이 '소득 소득기준 배제 자산 총자산가액 총자산가액 배제' (대전 유성타워·주은반석 국민임대 매입형 자격완화 2015122300021075, 2026-11-16)
         or re.search(r"소득\s?및\s?자산보유\s?기준\s?소득\s?소득\s?기준\s?배제\s?자산", sec)
         # 소득·자산을 한 칸에 묶은 꼴 '소득 및 자산 금번 공고에서는 별도의 소득 및 자산 기준을 적용하지 아니함 (단, 자동차 가액 기준은 충족하여야 함)' (양산시 국민임대 완화 2015122300021069·21094, 2026-11-17)
         or re.search(r"소득\s?및\s?자산\s?금번\s?공고에서는\s?별도의\s?소득\s?및\s?자산\s?기준을\s?적용하지\s?아니함", sec)
         or _base_excluded(sec))
    if m:
        # 새 제목 꼴(2015122300021229)은 근거 문장을 찾은 글(sec)에서 자른다 — both(rel + sec)에서 sec 위치로 자르면 rel 길이만큼 어긋나 계약 일정 표가 근거로 잡힘
        # (2026-12-19 아침 자동 고치기). 다른 공고도 같은 어긋남이 있을 수 있으나 근거 문장이 바뀌므로 운영자 확인 뒤 넓힌다
        if re.match(r"■\s?소득\s?및\s?자산\s?보유\s?\(", sec) and m.string is sec:
            income, q["income"] = "excluded", _q(sec, m)
        else:
            income, q["income"] = "excluded", _q(both, m) if m.re.pattern.find("→") < 0 else _q(rel, m)
    else:
        m = (re.search(r"(?:월평균\s?소득의?|월평균)\s?150%\s?이하", both) or re.search(r"소득완화\s?조건[^.]{0,120}?150%", both)
             or re.search(r"월평균소득\s?70%\s?이하\s?☞\s?전년도\s?월평균소득의\s?150%\s?이하", both))
        if m:
            income, q["income"] = {"1": 150, "2": 150, "3+": 150}, _q(both, m)
        # 국민임대로 올라온 고령자복지주택이 영구임대 기준(시행규칙 별표3 신분별 소득)을 쓰는 공고: '1. 신분별 입주소득 기준(공공주택 특별법 시행규칙 별표3) …
        #   - 월평균 소득 50%(1인 70%, 2인 60%)이하 : 차목(일반입주자)' (인제서화 고령자복지주택 2015122300021033, 2026-11-11) — 별표3 을 적은 공고문일 때만
        # '월평균 소득 50%(단, 가구원수가 1인인 경우 70%, 2인인 경우 60%)이하 : 차목(일반입주자)' — 괄호 안을 풀어 쓴 꼴 (밀양가곡1 영구임대 2015122300021041, 2026-11-13 아침 자동 고치기)
        elif (kind == "영구임대" or (kind == "국민임대" and re.search(r"시행규칙\s?별표\s?3\)", sec))) and (m := re.search(r"월평균\s?소득\s?50%(?:\s?\(1인\s?70%,\s?2인\s?60%\)|\s?\(단,\s?가구원수가\s?1인인\s?경우\s?70%,\s?2인인\s?경우\s?60%\))?\s?이하\s?:\s?차목", sec)):
            if re.search(r"1인\s?(?:가구\s?)?20%p?,?\s?2인\s?(?:가구\s?)?10%p?", sec) or "1인 70%, 2인 60%" in m.group(0) or re.search(r"1인인\s?경우\s?70%,\s?2인인\s?경우\s?60%", m.group(0)):
                income, q["income"] = {"1": 70, "2": 60, "3+": 50}, _q(sec, m, 10, 120)
        elif kind == "국민임대" and (m := re.search(r"월평균\s?소득\s?(?:\(원\)|원\s?2025\s?\(\s?\))\s?70%\s?80%\s?90%", sec)):
            if (m2 := re.search(r"1인\s?가구\s?20%p?\s?가산,\s?2인\s?가구\s?10%p?\s?가산", sec)):
                income, q["income"] = {"1": 90, "2": 80, "3+": 70}, _q(sec, m, 10, 10) + " … " + m2.group(0)
            else:
                # 표 머리글이 70%·80%·90% 뿐이고 가산 문장이 없는 공고문(태백철암1 735): 가장 낮은 열 70% 가 기준이고
                # 1인 +20%p·2인 +10%p 는 공공주택 특별법 시행규칙 [별표 4] 제1호 표('가구원 수가 1명인 경우에는 90퍼센트, 2명인 경우에는 80퍼센트')
                income, q["income"] = {"1": 90, "2": 80, "3+": 70}, _q(sec, m, 10, 10) + " … (1인·2인 가산: 시행규칙 [별표 4])"
    # 총자산
    asset = None
    m = (re.search(r"총자산가액\s?(?:\(금회 배제\)|금회\s?자산배제|•\s?자산\s?기준\s?적용하지\s?아니함)", sec)
         or re.search(r"총자산\s?기준\s?\(총자산\s?배제\)", sec)
         or re.search(r"총자산\s?기준\s?[\d,]+만원\s?이하\s?(?:→|☞)\s?적용\s?배제", rel)
         or re.search(r"총자산\s?요건\s?총자산\s?요건\s?배제", rel)
         or re.search(r"소득\s?및\s?총자산\s?완화\s?입주자", sec)
         # '총자산가액 기존 … 합산기준 ( 345 )백만원 이하 완화 자산기준 적용 배제' — 기존·완화 두 열 (2015122300021018, 2026-11-12)
         or re.search(r"총\s?자산가액\s?기존[^.]{0,80}?만원\s?이하\s?완화\s?자산\s?기준\s?적용\s?배제", sec)
         # '자산 총자산가액 적용 배제 자동차가액 세대구성원 전원이 …' — 총자산 칸이 통째로 '적용 배제' (증평 송산5 2015122300021078, 2026-11-16)
         # '자 산 총자산가액 적용 배제 자동차가액' — 표 왼쪽 칸 '자산'이 글자마다 줄바꿈된 꼴 (2015122300021229, 2026-12-19 아침 자동 고치기)
         or re.search(r"자\s?산\s?총\s?자산가액\s?적용\s?배제\s?자동차가액", sec)
         # '총자산 자산요건 제한 없음 자동차 세대구성원 전원이 …' (통영안정 2015122300021063, 2026-11-16)
         or re.search(r"총자산\s?자산\s?요건\s?제한\s?없음\s?자동차", sec)
         # '총자산가액 총자산가액 배제 자동차가액 …' (2015122300021075, 2026-11-16)
         or re.search(r"총\s?자산가액\s?총\s?자산가액\s?배제\s?자동차가액", sec)
         or re.search(r"소득\s?및\s?자산\s?금번\s?공고에서는\s?별도의\s?소득\s?및\s?자산\s?기준을\s?적용하지\s?아니함", sec)   # 2015122300021069 (2026-11-17)
         or _base_excluded(sec))
    if m:
        asset, q["asset"] = "excluded", _q(sec if m.string is sec else rel, m)
    # '기 준' — 줄이 '합산 기' 에서 바뀐 공고문(영암남풍 고령자복지주택 2015122300021181 '가액 합산 기\n준 24,500만원 이하', 2026-12-10)
    elif (m := re.search(r"총\s?자산(?:가액)?[^.]{0,80}?합\s?산\s?기\s?준\s?\(?\s?([\d,]+)\s?\)?\s?(백만원|만원)\s?이하", sec)) or \
            (m := re.search(r"총자산가액\s?합산기준\s?([\d,]+)(만원)\s?이하", sec)):
        asset, q["asset"] = _manwon(m.group(1), m.group(2)), _q(sec, m, 10, 10)
    elif (m := re.search(r"총자산가액\s?합산기준\s?(백만원|만원)\s?이하\s?\(\s?([\d,]+)\s?\)", sec)):   # PDF 글 순서가 뒤집힌 표 (태백철암1)
        asset, q["asset"] = _manwon(m.group(2), m.group(1)), _q(sec, m, 10, 10)
    # 자동차
    car = None
    m = (re.search(r"개별\s?자동차가액(?:\s?중\s?높은\s?차량가액이)?\s?\(?\s?([\d,]+)\s?\)?\s?만원\s?이하", sec)
         or re.search(r"개별\s?자동차가액\s?만원\s?이하\s?\(\s?([\d,]+)\s?\)", sec)
         or re.search(r"자동차가액\s?(?:\(금회 적용\))?\s?•\s?([\d,]+)만원\s?이하", sec))
    if m:
        car, q["car"] = _int(m.group(1)), _q(sec, m, 10, 10)
    elif (m := re.search(r"자동차\s?기준\s?([\d,]+)만원\s?이하\s?(?:→|☞)\s?([\d,]+)만원\s?이하", rel)):
        car, q["car"] = _int(m.group(2)), _q(rel, m, 5, 10)
    g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": income, "asset_manwon": asset, "car_manwon": car,
         "age_min": None, "age_max": None}
    if kind == "국민임대" and re.search(r"고령자|효도주택|주거약자", t[:3000]) and (re.search(r"만\s?65세\s?이상", _relax_section(t) + sec) or re.search(r"65세\s?이상\s?주거약자용\s?효도주택", t)):
        g.update(key="고령자", name="고령자(만65세 이상)", age_min=65)
    return g, q


# ── 행복주택 (계층별 절 '3-1. 대학생 계층' …) ──────────────────────────────────────

_HH = [("대학생", r"대학생"), ("청년", r"청년(?:\s?창업인)?"), ("신혼부부·한부모", r"신혼부부\s?[·ㆍ]\s?한부모가족"), ("고령자", r"고령자"), ("주거급여수급자", r"주거급여\s?수급자")]


# 행복주택 계층 절 제목 중 이 서비스가 읽지 못하는 계층 (예: '3-6. 산업단지 근로자 계층') — 판정하지 않고 화면에 '일부 계층 판정 못 함'으로 알린다.
_HH_SPECIAL = r"산업단지\s?근로자|산단\s?근로자|예술인|소상공인|장애인|국가유공자|북한이탈주민|창업인"


def unknown_happy_groups(t: str) -> list[str]:
    known = "|".join(p for _, p in _HH)
    out = []
    for m in re.finditer(r"\b\d-\d\.\s?([가-힣ㆍ·\s]{2,20}?)\s?계층", t):
        nm = re.sub(r"\s+", " ", m.group(1)).strip()
        if not re.fullmatch(r"(?:" + known + r")(?:\s?[ㆍ·]\s?\S+)?", nm) and nm not in out:
            out.append(nm)
    for m in re.finditer(r"\b\d-\d\.\s?(" + _HH_SPECIAL + r")", t):
        nm = re.sub(r"\s+", " ", m.group(1)).strip()
        if nm not in out and not re.search(r"청년\s?창업인", t[max(0, m.start() - 6): m.end()]):
            out.append(nm)
    if re.search(r"\b\d-\d\.\s?청년\s?창업인", t) and re.search(r"\b\d-\d\.\s?청년\s?계층", t) and "청년 창업인" not in out:
        out.append("청년 창업인")   # 청년 계층과 따로 있는 창업인 절(919)은 창업 요건을 묻지 않아 판정하지 않는다
    return out


_RLX = r"(\d{2,3})\s?%\s?(?:이하\s?)?\(\s?【완화조건】\s?(\d{2,3})\s?%\s?(?:이하\s?)?\(\s?2순위\s?\)\s?,\s?(\d{2,3})\s?%\s?(?:이하\s?)?\(\s?3순위\s?\)\s?\)"
_RLX_D = r"(\d{2,3})\s?%\s?\(\s?【완화조건】\s?(\d{2,3})\s?%\s?\(\s?2순위\s?\)\s?,\s?(\d{2,3})\s?%\s?\(\s?3순위\s?\)\s?이하\s?\)"   # 맞벌이 괄호 '…150%(3순위)이하)' (2015122300021130)


def _relaxed_happy_table(s: str, key: str):
    """문장에는 일반조건만 있고 금액표에 '일반조건(1순위) 완화조건(2순위) 완화조건(3순위)' 세 칸이 있는 경우(의령동동 910 대학생).
    3순위 칸 금액 ÷ 도시근로자 2025 100% 가 1·2·3인 모두 같은 정수 %(원 단위 반올림 안)일 때만 그 %를 상한으로 받는다."""
    if key == "신혼부부·한부모":
        return None
    m = re.search(r"일반조건\s?\(1순위\)\s?완화조건\s?\(2순위\)\s?완화조건\s?\(3순위\)\s?((?:[123]인\s?(?:[\d,]+원\s?이하\s?(?:\d{2,3}%\s?)?){3}){3})", s)
    if not m:
        return None
    pct = {}
    for n in (1, 2, 3):
        r = re.search(rf"{n}인\s?((?:[\d,]+원\s?이하\s?(?:\d{{2,3}}%\s?)?){{3}})", m.group(1))
        amts = [_int(x) for x in re.findall(r"([\d,]+)원", r.group(1))] if r else []
        if len(amts) != 3:
            return None
        p3 = round(amts[2] / URBAN_2025[n] * 100)
        if abs(amts[2] - URBAN_2025[n] * p3 / 100) >= 2 or not (amts[0] <= amts[1] <= amts[2]):
            return None
        pct[n] = p3
    if len(set(pct.values())) != 1:
        return None
    return {"1": pct[1], "2": pct[2], "3+": pct[3]}, _q(s, m, 0, 0)[:160] + " (신청 상한 = 3순위 칸)", None, None


def _relaxed_happy_income(seg: str, key: str):
    """입주자격 완화 행복주택의 소득 문장 — '월평균소득의 100% (【완화조건】 120%(2순위), 150%(3순위)) 이하 ※ 단, 가구원수가 1인인 경우 120% (【완화조건】 140%(2순위), 150%(3순위)) …'
    (광주우산 887·의령동동 910). 신청할 수 있는 상한은 가장 넓은 3순위 비율(1순위 일반조건 → 2순위 → 3순위 순으로 뽑음).
    1인(신혼부부는 빼고)·2인·3인 이상 세 문장을 모두 찾고 비율이 일반 ≤ 2순위 ≤ 3순위일 때만 받는다. → (income_pct, 근거, 맞벌이 가산, 근거)"""
    s = seg.replace("퍼센트", "%")
    ok = lambda m: m and int(m.group(1)) <= int(m.group(2)) <= int(m.group(3))
    m3 = re.search(r"월평균소득의\s?" + _RLX, s)
    m2 = re.search(r"2인인\s?경우(?:에는)?\s?" + _RLX, s)
    m1 = re.search(r"1인인\s?경우(?:에는)?\s?" + _RLX, s) if key != "신혼부부·한부모" else None
    if not (ok(m3) and ok(m2) and (key == "신혼부부·한부모" or ok(m1))):
        return _relaxed_happy_table(s, key)
    pct = {"1": int(m1.group(3)) if m1 else None, "2": int(m2.group(3)), "3+": int(m3.group(3))}
    quote = _q(s, m3, 10, 0) + " … " + (m1.group(0) + " · " if m1 else "") + m2.group(0)
    dual = dq = None
    if key == "신혼부부·한부모" and ok(md := re.search(r"맞\s?벌\s?이\s?(?:부부|신혼부부)\s?(?:는\s?)?" + _RLX, s)):
        dual, dq = int(md.group(3)) - pct["3+"], md.group(0)
    elif key == "신혼부부·한부모" and ok(md := re.search(r"맞\s?벌\s?이\s?(?:부부|신혼부부)\s?(?:는\s?)?" + _RLX_D, s)):
        # '(맞벌이 부부 120%(【완화조건】130%(2순위),150%(3순위)이하)일 것' — 닫는 괄호 앞에 '이하'가 낀 꼴 (수원 호매실21·고등2 행복 자격완화 2015122300021130,
        # 2026-11-24 아침 자동 고치기: 이 꼴을 몰라 아래 일반 문장 규칙이 일반조건 120% − 3순위 150% = −30 으로 읽었음).
        # '맞벌이 2인가구의 경우 130% (【완화조건】 140%(2순위), 150%(3순위))' 문장이 있으면 그 3순위 − 2인 상한이 같은 가산일 때만 받는다
        d = int(md.group(3)) - pct["3+"]
        m2d = re.search(r"맞\s?벌\s?이\s?2인\s?가구(?:의|인)?\s?경우(?:에는)?\s?" + _RLX, s)
        if not m2d or (ok(m2d) and int(m2d.group(3)) - pct["2"] == d):
            dual, dq = d, md.group(0)
    return pct, quote + " (신청 상한 = 3순위 비율)", dual, dq


def _happy_groups(t: str) -> tuple[list[dict], dict]:
    heads = []
    for key, pat in _HH:
        for m in re.finditer(r"\b\d-\d\.\s?(?:" + pat + r")(?:\s?계층)?\s", t):
            # 괄호 안 '(3-4. 고령자 ■주거약자용 주택 참고)' 는 절 제목이 아니라 다른 절을 가리키는 말 — 첫 제목으로 잡으면 그 뒤 글을 고령자 절로 읽어
            # 소득·총자산·자동차를 못 읽었다 (서울공릉·양원S1BL 행복 예비입주자 2015122300021142, 2026-12-24 아침 자동 고치기). 앞이 '(' 이고 같은 줄에서 '참고)' 로 닫힐 때만 건너뛴다
            if t[max(0, m.start() - 1):m.start()] == "(" and re.match(r"[^\n()]{0,40}참고\s?\)", t[m.end():m.end() + 45]):
                continue
            heads.append((m.start(), key))
    # '3-1. 청년 창업인'과 '3-3. 청년 계층'이 따로 있으면 청년 계층 절만 청년으로 읽는다 (광주첨단 919: 창업인 절의 총자산 34,500만원을 청년 기준으로 읽던 것, 2026-10-20)
    cy = {p for p, k in heads if k == "청년" and re.match(r"\d-\d\.\s?청년\s?창업인", t[p:p + 20])}
    if cy and any(k == "청년" and p not in cy for p, k in heads):
        heads = [(p, k) for p, k in heads if p not in cy]
    heads.sort()
    bounds = sorted(m.start() for m in re.finditer(r"\b\d-\d\.\s", t))
    groups, quotes = [], {}
    seen = set()
    for i, (pos, key) in enumerate(heads):
        if key in seen:
            continue
        seen.add(key)
        end = next((b for b in bounds if b > pos), pos + 9000)
        seg = re.sub(r"월\s?평\s?균\s?소\s?득", "월평균소득", t[pos:end])   # PDF 글 '월평 균소득'(광주첨단 919 신혼부부)
        seg_main = re.sub(r"\(\s?일\s?반\s?요건\s?:[^)]*\)", " ", seg)     # 완화 공고의 '(일반요건: …)' 괄호는 원래 기준이라 뺀다
        g = {"key": key, "name": key, "homeless": "self" if key in ("대학생", "청년") else "household",
             "income_pct": None, "asset_manwon": None, "car_manwon": None,
             "age_min": 19 if key == "청년" else 65 if key == "고령자" else None, "age_max": 39 if key == "청년" else None}
        q = {}
        if key == "주거급여수급자":
            groups.append(g); quotes[key] = q
            continue
        if (m := re.search(r"소득\s?(?:요건|기준)\s?배제", seg_main)):
            g["income_pct"], q["income"] = "excluded", _q(seg_main, m, 20, 10)
        elif (m := re.search(r"월평균소득의\s?(\d{2,3})\s?퍼센트\s?이하[^.]{0,30}?1인인\s?경우에는\s?(\d{2,3})\s?퍼센트,\s?2인인\s?경우에는\s?(\d{2,3})\s?퍼센트", seg_main)):
            g["income_pct"], q["income"] = {"1": int(m.group(2)), "2": int(m.group(3)), "3+": int(m.group(1))}, _q(seg_main, m, 10, 10)
        elif key == "신혼부부·한부모" and (m := re.search(r"월평균소득의\s?(\d{2,3})\s?퍼센트[^.]{0,80}?가구원\s?수가\s?2인인\s?경우에는\s?(\d{2,3})\s?퍼센트", seg_main)):
            g["income_pct"], q["income"] = {"1": None, "2": int(m.group(2)), "3+": int(m.group(1))}, _q(seg_main, m, 10, 10)
        if (g["income_pct"] is None or (isinstance(g["income_pct"], dict) and "【완화조건】" not in seg_main and re.search(r"완화조건\s?\(3순위\)", seg_main))) \
                and (ri := _relaxed_happy_income(seg_main, key)):
            g["income_pct"], q["income"] = ri[0], ri[1]
            if ri[2] is not None:
                g["dual_add"], q["dual"] = ri[2], ri[3]
        # PDF 글 순서가 섞여 대학생 ④(본인 자산·차량)가 청년 절 뒤에 오는 공고문이 있다(익산제3일반산단) — 대학생 문구는 '신청자 본인'으로 가려 문서 전체에서 찾는다
        whole = re.sub(r"\(\s?일\s?반\s?요건\s?:[^)]*\)", " ", t) if key == "대학생" else seg_main
        if key == "대학생":
            seg_main = re.sub(r"신청자\s?본인이\s?자동차가액\s?산출대상[^.]{0,30}", " ", seg_main)
            m = re.search(r"총\s?자산\s?(?:가액\s?요건|가액|요건)(?:은|을)?\s?배제(?:\s?\(단,|하나,)\s?신청자\s?본인이", whole) or re.search(r"신청자\s?본인의\s?총\s?자산가액\s?합산기준이\s?([\d,]+)\s?만원\s?이하", whole)
            if m:
                g["asset_manwon"], q["asset"] = ("excluded" if "배제" in m.group(0) else _int(m.group(1))), _q(whole, m, 20, 10)
        else:
            seg_main = re.sub(r"총\s?자산요건\s?배제\s?\(단,\s?신청자\s?본인이[^)]*\)", " ", seg_main)
        if g["asset_manwon"] is not None:
            pass
        elif (m := re.search(r"총\s?자산\s?(?:가액\s?요건|가액|요건)(?:은|을)?\s?배제", seg_main)):   # '총 자산요건을 배제하나'(양산 909)
            # '④ 【완화조건】 해당 세대의 총자산가액 요건은 배제하나, …'·대학생 '총자산가액 요건은 배제하나, 신청자 본인이 …' — '가액 요건' 두 낱말 (수원당수 1, 2단지 행복 자격완화 2015122300021108, 2026-11-20 아침 자동 고치기)
            g["asset_manwon"], q["asset"] = "excluded", _q(seg_main, m, 20, 10)
        elif (m := re.search(r"총\s?자산\s?(?:합산)?가액(?:\s?합산\s?기준)?이?\s?([\d,]+)\s?만원\s?이\s?하", seg_main)):
            # '이 하' — PDF 줄바꿈이 '이하'를 가른 꼴 '총 자산가액 합산기준 34,500만원 이 ⏎ 하이고' (인천 남동구 행복 자격완화 신혼부부·한부모 2015122300021099, 2026-11-21 아침 자동 고치기)
            g["asset_manwon"], q["asset"] = _int(m.group(1)), _q(seg_main, m, 30, 10)
        elif (m := re.search(r"【완화조건】\s?자산\s?요건\s?배제(?:하되,|\s?\(단,)", seg_main)):
            # 화성 동탄 행복주택 완화 공고(2015122300020958, 2026-10-28 아침 자동 고치기): 계층 절 '④ 【완화조건】 자산요건 배제하되, 해당 세대의 총 자산 중
            # 자동차가액이 4,542만원이하일 것'(청년·신혼부부·고령자) · '④ 【완화조건】 자산요건 배제(단, 신청자 본인이 자동차가액 산출대상 자동차를 소유하고 있지 않을 것)'(대학생).
            # '총' 없이 '자산요건' 만 적은 꼴 — 【완화조건】 표시와 단서(하되, / (단,)가 함께 있을 때만 배제로 본다. 자동차 한도는 아래 자동차 규칙이 따로 읽는다
            mq = re.search(r"【완화조건】\s?자산\s?요건\s?배제[^④⑤⑥■]{0,80}?것\)?", seg)   # 근거 문장은 지우기 전 원문(seg)에서 '…것' 까지
            g["asset_manwon"], q["asset"] = "excluded", (mq.group(0).strip() if mq else _q(seg_main, m, 0, 0))
        if key != "대학생" and (m := re.search(r"자동차\s?가액[이은]?\s?([\d,]+)\s?만원\s?이하", seg_main)):
            if _int(m.group(1)) <= 10_000:
                g["car_manwon"], q["car"] = _int(m.group(1)), _q(seg_main, m, 20, 10)
            else:   # 의령동동 2015122300020910·920 고령자 '자동차가액이 45,420만원 이하' — 공고문 오기(4,542만원으로 보임)
                q["car_typo"] = _q(seg_main, m, 20, 10)
                # 같은 절의 '출생자녀 수에 따른 가산' 표 첫 줄(출생자녀 0인)이 '총자산 345,000,000원 · 자동차 45,420,000원'이고
                # 총자산이 문장 값과 같고 자동차가 오기 값의 1/10 이면 표 값을 쓴다 (표와 문장이 서로 확인될 때만 — 2026-10-20 임대 못 읽음 전수검사)
                mt = re.search(r"0인\s?\d{2,3}%\s?([\d,]{11})원\s?([\d,]{9,10})원", seg_main)
                if mt and isinstance(g["asset_manwon"], int) and _int(mt.group(1)) == g["asset_manwon"] * 10000 \
                        and _int(mt.group(2)) % 10000 == 0 and _int(mt.group(2)) // 10000 * 10 == _int(m.group(1)):
                    g["car_manwon"], q["car"] = _int(mt.group(2)) // 10000, _q(seg_main, mt, 10, 0)
        elif key != "대학생" and re.search(r"자동차\s?가액이\s?아래의\s?금액\s?이하일\s?것", seg_main) and \
                (m := re.search(r"자동차\s?가액\s?기준\s?[^\d]{0,30}?(?:[1-3]인\s?)?0인\s?([\d,]{9,10})원\s?(?:[1-3]인\s?(?:이상\s?)?0인\s?[\d,]{9,10}원\s?)?1인\s?([\d,]{9,10})원", seg_main)) \
                and _int(m.group(1)) % 10000 == 0 and round(_int(m.group(1)) * 1.1 / 10000) * 10000 == _int(m.group(2)):
            # 포항블루밸리 행복주택 완화 공고(2015122300020963, 2026-10-31): '④ 금회 모집의 경우 총자산 요건 배제. 단, 자동차가액이 아래의 금액 이하일 것' +
            # 표 '자동차가액 기준 세대주인 청년 (세대기준) 1인 0인 45,420,000원 2인 0인 45,420,000원 1인 49,960,000원 …' — 출생자녀 0인 칸이 기본 기준.
            # 출생자녀 1인 칸이 기본 × 1.1 일 때만 받는다(화면의 출산가구 가산 +10~20%p 와 같은 표인지 확인)
            g["car_manwon"], q["car"] = _int(m.group(1)) // 10000, _q(seg_main, m, 0, 0)
        elif key == "대학생" and (m := re.search(r"자동차가액\s?산출대상\s?자동[차자]를\s?소유하고\s?있지\s?않을\s?것", whole)):   # '자동자'(양산 909 오기)
            g["car_manwon"], q["car"] = 0, _q(whole, m, 20, 0)
        if re.search(r"입주\s?전까지[^.]{0,40}주택청약종합저\s?축", seg_main):   # PDF 줄바꿈 '주택청약종합저 축'(포항블루밸리 963·과천 S12 960 신혼부부, 2026-10-31)
            g["account_by_movein"] = True   # 본인(또는 배우자) 입주 전까지 주택청약종합저축(청약저축 포함) 가입사실 증명
        if key == "신혼부부·한부모" and "dual_add" not in g and isinstance(g["income_pct"], dict) and g["income_pct"].get("3+") and \
                (md := re.search(r"맞\s?벌\s?이\s?(?:부부|신혼부부)\s?(?:는\s?)?(\d{3})\s?(?:퍼센트|%)(?!\s?\(\s?【완화조건】)", seg_main)):
            # 뒤에 '(【완화조건】 …)'이 붙은 숫자는 일반조건(1순위) 비율이라 3순위 상한과 빼면 안 된다 — 완화 꼴은 위 _relaxed_happy_income 이 읽는다 (2015122300021130)
            g["dual_add"] = int(md.group(1)) - g["income_pct"]["3+"]   # '(맞벌이 부부 120퍼센트 이하)' — 공고문에서 읽은 가산 (못 읽으면 화면은 가산 없이 판정하고 가산 구간은 확인)
            q["dual"] = _q(seg_main, md, 20, 20)
        groups.append(g); quotes[key] = q
    # 입주자격 완화 공고의 '■ 입주자격완화 내용(금회 모집에 한하여 적용)' 표는 모든 계층에 적용된다 — PDF 글 순서가 섞여 계층 절에서 못 읽은 값을 채운다(익산인화 870 고령자)
    mr = (re.search(r"(?:입주자격\s?완화\s?내용|완\s?화\s?내\s?용)[^■]{0,40}소득\s?요건\s?·?\s?소득요건\s?배제[^■]{0,80}?자산\s?요건\s?·?\s?자산요건\s?배제\s?\(단,\s?자산\s?중\s?자동차가액은\s?([\d,]+)만원\s?이하", t)   # 양산 909 '구분 완 화 내 용 소득 요건 소득요건 배제* 단, …'
          or re.search(r"입주자격\s?완화\s?주요\s?내용[^■]{0,300}?①\s?소득기준\s?소득기준\s?적용배제\s?②\s?총자산\s?기준\s?자산기준\s?적용배제\s?③\s?자동차\s?기준\s?([\d,]+)만원\s?이하", t))   # 천안·아산 888
    if mr:
        for g in groups:
            if g["key"] == "주거급여수급자":
                continue
            q = quotes.setdefault(g["key"], {})
            if g["income_pct"] is None:
                g["income_pct"], q["income"] = "excluded", _q(t, mr, 0, 0)[:200]
            if g["asset_manwon"] is None:
                g["asset_manwon"], q["asset"] = "excluded", _q(t, mr, 0, 0)[:200]
            if g["car_manwon"] is None:
                g["car_manwon"], q["car"] = (0 if g["key"] == "대학생" else _int(mr.group(1))), _q(t, mr, 0, 0)[:200]
    if not groups and (mc := re.search(r"창업지원\(행복\)주택\s?입주자격", t)):
        seg = t[mc.start(): mc.start() + 6000]
        g = {"key": "청년", "name": "청년 창업인", "homeless": "self_or_household", "income_pct": None, "asset_manwon": None, "car_manwon": None,
             "age_min": None, "age_max": None, "notes": [], "married_ok": True}   # 창업지원주택 청년은 혼인 중이어도 신청 가능(무주택 범위만 달라짐)
        q = {}
        if (ma := re.search(r"만\s?(\d{2})세\s?이상\s?만\s?(\d{2})세\s?이하", seg)):
            g["age_min"], g["age_max"] = int(ma.group(1)), int(ma.group(2))
        if (mi := re.search(r"월평균소득\s?의\s?(\d{2,3})%\s?이\s?하[^※]{0,40}※\s?단,\s?가구원수가\s?1인인\s?경우에는\s?(\d{2,3})%,\s?2인인\s?경우에는\s?(\d{2,3})%", seg)):
            g["income_pct"], q["income"] = {"1": int(mi.group(2)), "2": int(mi.group(3)), "3+": int(mi.group(1))}, _q(seg, mi, 10, 10)
        if (mt := re.search(r"총\s?자산가액\s?합산기준\s?([\d,]+)만원\s?이하,\s?총\s?자산\s?중\s?자동차가액이\s?([\d,]+)만원\s?이하", seg)):
            g["asset_manwon"], g["car_manwon"] = _int(mt.group(1)), _int(mt.group(2))
            q["asset"] = q["car"] = _q(seg, mt, 10, 10)
        if re.search(r"입주\s?전까지[^.]{0,40}주택청약종합저\s?축", seg):
            g["account_by_movein"] = True
        if re.search(r"맞\s?벌\s?이\s?부\s?부\s?는\s?120%", seg):
            g["dual_add"] = 20        # '맞벌이 부부는 120% 이하 … 맞벌이 2인가구인 경우에는 130%'
        if (mk := re.search(r"(\S{1,6})의\s?창업인\s?추천자격", seg)):
            g["notes"].append(f"{mk.group(1)} 창업인(예비창업인) 추천 자격이 필요해요 — 공고문 확인")
        groups.append(g); quotes["청년"] = q
    return groups, quotes


# ── 통합공공임대 (● 청년 / ● 신혼부부ㆍ한부모가족 / ● 고령자 / ● 일반) ───────────────────

def _plain_group_head(t: str, start: int, key: str) -> Optional[int]:
    """표시(●·❶) 없이 계층 이름만 적은 꼴 — 평창장평 2015122300020992·993 (2026-10-31): '■ 세부 신청자격 청년 【유의사항】 … 신혼부부ㆍ한부모가족 • …
    고령자 【유의사항】 … 일반 • 무주택세대구성원…'. 일반공급 절 뒤 '■ 세부 신청자격' 안에서, 계층 이름 바로 뒤에 •·【유의사항】이 올 때만 그 자리"""
    ms = re.search(r"■\s?세부\s?신청자격", t[start:])
    if not ms:
        return None
    base = start + ms.start()
    pat = {"청년": r"세부\s?신청자격\s?청년\s?\W{0,3}\s?(?=【유의사항】|•)", "신혼부부·한부모": r"신혼부부\s?[ㆍ·]\s?한부모가족\s?(?=【유의사항】|•)",
           "고령자": r"(?<![가-힣])고령자\s?(?=【유의사항】|•)", "일반": r"(?<![가-힣])일반\s?(?=•\s?무주택세대구성원)"}[key]
    m = re.search(pat, t[base: base + 6000])
    return base + m.start() if m else None


def _integrated_groups(t: str) -> tuple[list[dict], dict]:
    groups, quotes = [], {}
    asset = car = None
    qa = {}
    if (m := re.search(r"자산기준\s?:\s?총자산\s?([\d,]+)원\s?및\s?자동차\s?([\d,]+)원\s?이하", t)) or \
            (m := re.search(r"총자산가액\s?([\d,]+)원\s?이하\s?[\d,]+원\s?이하\s?[\d,]+원\s?이하\s?자동차가액\s?([\d,]+)원\s?이하", t)):
        asset, car = _int(m.group(1)) // 10000, _int(m.group(2)) // 10000
        qa = {"asset": _q(t, m, 10, 10), "car": _q(t, m, 10, 10)}
    # 담양삼만 일자리연계형(2015122300020905, 2026-10-31): 머리가 '■ 신분요건 (※ 다음 ❶∼❹ 중 어느 하나에 해당하여야 함)' — 같은 표(❶ 청년 ❷ 신혼부부 ❸ 한부모 ❹ 장기종사자)
    if (mb := re.search(r"■\s?신분기준\s?구분\s?신분기준|■\s?신분요건\s?\(※\s?다음\s?❶", t)) and (mi := re.search(r"1인\s?\(\+20%p\)\s?(\d{3})%[^가-힣]{0,20}2인\s?\(\+10%p\)\s?(\d{3})%[^가-힣]{0,20}3인\s?이상\s?\(\+0%p\)\s?(\d{3})%", t)):
        # 일자리연계형 지원주택(전주동서학 742): 직업기준 + 신분기준 ❶ 청년 ❷ 신혼부부 ❸ 한부모가족 ❹ 장기종사자, 자산·소득기준은 공통
        seg = t[mb.start(): mb.start() + 2500]
        pct = {"1": int(mi.group(1)), "2": int(mi.group(2)), "3+": int(mi.group(3))}
        note = ["직업기준(지역전략산업 종사자 등) 충족이 필요해요 — 공고문 확인"] if re.search(r"■\s?직업기준", t) else \
            ["직업요건(사업소득 또는 근로소득이 있는 사람) 충족이 필요해요 — 공고문 확인"] if re.search(r"■\s?직업요건\s?사업\s?·?\s?근로소득자", t) else []   # 담양삼만 905
        mj = re.search(r"■\s?직업기준", t)
        job_regions = sorted(set(re.findall(r"모집공고일\s?기준\s?([가-힣]{2,10})에\s?주민등록이\s?되어\s?있는\s?사람", t[mj.start(): mj.start() + 3000]))) if mj else []
        qi = _q(t, mi, 10, 10)
        for key, pat in (("청년", r"❶\s?청년"), ("신혼부부·한부모", r"❷\s?신혼부부"), ("장기종사자", r"❹\s?장기종사자")):
            if not re.search(pat, seg):
                continue
            g = {"key": key, "name": {"신혼부부·한부모": "신혼부부·한부모가족"}.get(key, key), "homeless": "self" if key == "청년" else "household",
                 "income_pct": dict(pct), "asset_manwon": asset, "car_manwon": car,
                 "age_min": None, "age_max": None, "notes": list(note) + (["장기 종사 요건 — 공고문 확인"] if key == "장기종사자" else [])}
            if key == "장기종사자":
                g["min_family"] = 3       # 미성년자녀 1명 이상을 포함한 3명 이상으로 구성된 세대의 세대구성원
            if key == "신혼부부·한부모" and (md := re.search(r"모두가\s?소득[^.]{0,60}?상기\s?비율에\s?(\d{2})\s?%p를?\s?추가", t)):
                g["dual_add"] = int(md.group(1))   # '(예비)신혼부부 … 신청자 및 배우자 모두가 소득이 있는 경우에는 상기 비율에 30%p를 추가 우대' (742 — pypdf 글에는 이 문장이 빠져 다른 도구 글에서 읽힘)
            if job_regions:
                g["job_regions"] = job_regions     # 직업기준의 주민등록 요건 (예: 무형유산 종사자 '전북특별자치도', 예술인 '전주시') — 둘 중 하나
            if key == "청년" and (ma := re.search(r"❶\s?청년\s?(\d{2})세\s?이상\s?(\d{2})세\s?이하", seg)):
                g["age_min"], g["age_max"] = int(ma.group(1)), int(ma.group(2))
            groups.append(g); quotes[key] = dict(qa, income=qi)
        return groups, quotes
    m0 = re.search(r"일반공급\s?■\s?신청가능\s?소득ㆍ?·?자산기준", t)
    start = m0.start() if m0 else 0
    for key, pat in (("청년", r"청년"), ("신혼부부·한부모", r"신혼부부\s?[ㆍ·]\s?한부모가족"), ("고령자", r"고령자"), ("일반", r"일반")):
        m = re.search(r"(?:●|[❶❷❸❹❺])\s?" + pat + r"\s", t[start:])   # 부산모라 2015122300020912 '❶ 청년 ❷ 신혼부부ㆍ한부모가족 ❸ 고령자 ❹ 일반' (2026-10-17)
        pos = start + m.start() if m else _plain_group_head(t, start, key) if m0 else None
        if pos is None:
            continue
        seg = t[pos: pos + 900]
        g = {"key": key, "name": key, "homeless": "self" if key == "청년" else "household", "income_pct": None,
             "asset_manwon": asset, "car_manwon": car, "age_min": 18 if key == "청년" else 65 if key == "고령자" else None,
             "age_max": 39 if key == "청년" else None}
        q = dict(qa)
        if (mi := re.search(r"기준\s?중위소득의\s?(\d{2,3})\s?퍼센트", seg)):
            base = int(mi.group(1))
            if key == "신혼부부·한부모":
                g["income_pct"] = {"1": None, "2": base + 10, "3+": base}
            else:
                g["income_pct"] = {"1": base + 20, "2": base + 10, "3+": base}
            q["income"] = _q(seg, mi, 30, 60)
            if not re.search(r"1~2인\s?가구|2인\s?가구", seg[mi.start(): mi.start() + 120]):
                g["income_pct"] = None   # 가산 문장을 확인하지 못하면 퍼센트를 만들지 않는다
        if key == "청년" and (ma := re.search(r"(\d{2})세\s?이상\s?(\d{2})세\s?이하", seg)):
            g["age_min"], g["age_max"] = int(ma.group(1)), int(ma.group(2))
        if key == "고령자" and re.search(r"혼인\s?중이\s?아닌\s?경우로서\s?단독세대주로\s?입주하려는\s?사람의\s?경우에는\s?무주택자", seg):
            g["homeless"] = "household_or_single_self"   # '무주택세대구성원(혼인 중이 아닌 경우로서 단독세대주로 입주하려는 사람의 경우에는 무주택자)' (855, 3차 블라인드 감사)
            q["homeless"] = "무주택세대구성원(혼인 중이 아닌 경우로서 단독세대주로 입주하려는 사람의 경우에는 무주택자)"
        if key == "신혼부부·한부모" and (md := re.search(r"신혼부부\s?맞벌이\s?우대비율\s?:\s?(\d{2})\s?%p\s?가산", t)):
            g["dual_add"] = int(md.group(1))   # '① 신혼부부 맞벌이 우대비율 : 30%p 가산' (855)
            q["dual"] = _q(t, md, 0, 20)
        groups.append(g); quotes[key] = q
    if not groups and (me := re.search(r"입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?공급신청자가\s?①\s?65세\s?이상인\s?무주택세대구성원\s?\(단,\s?혼인\s?중이\s?아닌\s?경우로서\s?"
                                     r"단독세대주로\s?입주하려는\s?사람은\s?무주택자\)\s?으로서\s?②\s?자산\s?[・·]\s?소득\s?기준을\s?충족한\s?자", t)) and asset and car and \
            (mi := re.search(r"1인\s?\(\+20%p\)\s?(\d{3})%[^가-힣]{0,20}2인\s?\(\+10%p\)\s?(\d{3})%[^가-힣]{0,20}3인\s?이상\s?\(\+0%p\)\s?(\d{3})%", t)):
        # 고령자복지주택만 모집(평창장평 고령자복지형 2015122300020993, 2026-10-31): '4. 입주자격 … 공급신청자가 ①65세 이상인 무주택세대구성원(단, 혼인중이 아닌 경우로서
        # 단독세대주로 입주하려는 사람은 무주택자)으로서 ②자산・소득 기준을 충족한 자' + 소득기준 표 '1인 (+20%p) 170% … 2인 (+10%p) 160% … 3인 이상 (+0%p) 150%' + 자산기준 표.
        # 세 가지가 모두 있을 때만 고령자 계층 하나로 읽는다
        g = {"key": "고령자", "name": "고령자", "homeless": "household_or_single_self", "income_pct": {"1": int(mi.group(1)), "2": int(mi.group(2)), "3+": int(mi.group(3))},
             "asset_manwon": asset, "car_manwon": car, "age_min": 65, "age_max": None}
        groups.append(g)
        quotes["고령자"] = dict(qa, income=_q(t, mi, 10, 10), homeless=_q(t, me, 0, 0))
    return groups, quotes


def income_table(t: str) -> Optional[dict]:
    """소득 100% 금액표 (월, 원). 행복주택 '가구원수 … 100% 110% 120%' 표, 통합공공임대 기준 중위소득 '~100%' 열."""
    out = {}
    for m in re.finditer(r"([3-6])인\s?([\d,]{9,10})원\s?이하\s?100%", t):
        out.setdefault(m.group(1), _int(m.group(2)))
    if out:
        return out
    m = re.search(r"소득구간\s?~30%\s?~50%\s?~70%\s?~100%", t)
    if m:
        # 2026-10-05: PDF 글에서 앞 칸 숫자가 붙어 나옴('2인 1,259,7882,099,646 …') → 공백으로 나누면 칸이 밀려 110%·120% 열을 읽었다(742·855).
        # 천 단위 쉼표 규칙(\d{1,3}(,\d{3})+)으로 숫자를 하나씩 떼고, 4번째(~100%) 칸을 쓴다. 30% 칸 ÷ 0.3 과 1% 안에서 같아야 받는다.
        seg = t[m.end(): m.end() + 1500]
        for n in range(1, 9):
            # 2026-10-07 대구연호(2015122300020878): PDF 글에서 행 이름이 '인1 769,271 …'처럼 '인'이 숫자 앞에 나옴 → 두 순서를 다 받는다
            r = re.search(rf"(?:(?<![\d,]){n}인|(?<![가-힣])인{n}(?!\d))\s?([\d, ]+)", seg)
            if not r:
                continue
            nums = [_int(x) for x in re.findall(r"\d{1,3}(?:,\d{3})+", r.group(1))]
            if len(nums) >= 4 and abs(nums[0] / 0.3 - nums[3]) <= nums[3] * 0.01:
                out[str(n)] = nums[3]
        return out or None
    return None


def income_add_per(t: str) -> Optional[int]:
    """기준 중위소득 표의 8인 초과 가구: '8인을 초과하는 가구의 기준 중위소득(100%)은 1인 증가 시마다, 959,198원씩 증가'"""
    m = re.search(r"8인을\s?초과하는\s?가구의\s?기준\s?중위소득\s?\(100%\)\s?은\s?1인\s?증가\s?시마다,?\s?([\d,]+)\s?원", t)
    if m:
        return _int(m.group(1))
    # '8인을 초과하는 가구의 기준소득은 1인 증가 시마다, 959,198원씩 증가' (2026-12-04 고흥도양 고령자복지주택 2015122300021116) —
    # '중위'·'(100%)' 가 빠져 어느 열인지 문장만으로는 모르므로, 같은 공고문 100% 열의 8인 − 7인 차이와 같을 때만 받는다
    m = re.search(r"8인을\s?초과하는\s?가구의\s?기준\s?소득\s?은\s?1인\s?증가\s?시마다,?\s?([\d,]+)\s?원", t)
    tb = income_table(t) if m else None
    if m and tb and tb.get("8") and tb.get("7") and tb["8"] - tb["7"] == _int(m.group(1)):
        return _int(m.group(1))
    return None


SIDO_SHORT = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주", "대전광역시": "대전", "울산광역시": "울산",
              "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원", "강원도": "강원", "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북",
              "전라북도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남", "제주특별자치도": "제주"}


_RANK_ROW = re.compile(r"(?:([12])순위\s?)?입주자\s?저축\s?\(주택청약종합저축,\s?청약저축\)에\s?가입하여\s?(\d+)\s?(년|개월|월)이\s?경과된\s?분으로서\s?"
                       r"매월\s?약정\s?납입일에\s?(?:([12])순위\s?)?월\s?납입금을\s?(\d+)\s?회\s?이상\s?납입한\s?자")


def _rank_account(t: str):
    """'구분 순위별 자격요건' 표 — '1순위 입주자저축(주택청약종합저축, 청약저축)에 가입하여 2년이 경과된 분으로서 매월 약정납입일에 월 납입금을 24회 이상 납입한 자
    2순위 … 6월이 경과된 … 6회 이상 납입한 자' (구리갈매 S1 0000061190). pdfplumber 는 '1순위' 칸이 문장 가운데('약정납입일에 1순위 월 납입금을')에 끼어 나와 두 자리를 다 본다.
    두 줄이 꼭 1순위·2순위 순서로 하나씩 있고, 1순위 기준이 2순위보다 높을 때만 받는다(아니면 None — 화면은 '청약통장 요건 공고문 확인')."""
    rows = list(_RANK_ROW.finditer(t))
    if len(rows) != 2:
        return None, None
    got = []
    for r in rows:
        lab = r.group(1) or r.group(4)
        mon = int(r.group(2)) * (12 if r.group(3) == "년" else 1)
        got.append((lab, mon, int(r.group(5))))
    (l1, m1, c1), (l2, m2, c2) = got
    if (l1, l2) != ("1", "2") or m1 < m2 or c1 < c2 or not (m2 and c2):
        return None, None
    quote = re.sub(r"\s+", " ", t[rows[0].start(): rows[1].end()]).strip()
    return {"months": m1, "count": c1, "rank2_any": False, "rank2": {"months": m2, "count": c2}}, quote


def _public_terms_capital(t: str) -> tuple[list[dict], dict, dict]:
    """10년 공공임대 예비입주자(구리갈매 S1블록 0000061190, 2026-10-23 아침 자동 고치기):
    '신청자격 ▌예비입주자모집공고일(2026.10.22) 현재 수도권(서울특별시, 경기도, 인천광역시)에 거주(주민등록표등본 기준)하는 성년자(만19세 이상)인 무주택세대구성원'
    + '금회 모집공고는 예비입주자 모집으로 신청자의 소득기준 및 자산기준 충족 여부는 불문합니다' + 순위별 자격요건 표(1순위 2년·24회, 2순위 6월·6회).
    세 문장이 모두 있고 괄호 안 시·도 이름을 읽었을 때만 받는다. 순위 표를 못 읽으면 청약통장은 비워 둔다(화면 '공고문 확인')."""
    mr = re.search(r"신청\s?자격\s?▌?\s?(?:예비\s?)?입주자\s?모집\s?공고일\s?\([\d.\s]+\)\s?현재\s?[가-힣]{1,6}\s?\(([^)]{1,60})\)에\s?거주\s?\(주민등록표\s?등본\s?기준\)\s?하는\s?"
                   r"성년자\s?\(만\s?19세\s?이상\)인\s?무주택\s?세대구성원", t)
    nf = re.search(r"신청자의\s?소득\s?기준\s?및\s?자산\s?기준\s?충족\s?여부는\s?불문", t)
    if not (mr and nf):
        return [], {}, {}
    names = re.sub(r"\s", "", mr.group(1))
    parts = [p for p in names.split(",") if p]
    sidos = sorted({v for k, v in SIDO_SHORT.items() if k in parts})
    if not sidos or len(sidos) != len(parts):   # 괄호 안이 모두 시·도 이름일 때만 (시·군이 섞이면 거주지역을 시·도로 넓히지 않는다)
        return [], {}, {}
    quote = _q(t, mr, 0, 0)
    acc, aq = _rank_account(t)
    q = {"region": quote, "homeless": quote, "income": _q(t, nf, 0, 5), "asset": _q(t, nf, 0, 5)}
    if aq:
        q["account"] = aq
    g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
    return [g], {"일반": q}, {"regions": sidos, "account": acc}


def _public_terms(t: str) -> tuple[list[dict], dict, dict]:
    """공공임대(50년 공공임대·10년 분양전환 공공임대 예비입주자) — 신청자격 절에서 무주택·거주지역·청약통장 순위·소득자산 기준 유무를 읽는다."""
    # '입주자 모집공고일' 띄어 쓴 꼴도 같은 문장 (제천장락1 50년 공공임대 2015122300020975, 2026-11-10 아침 자동 고치기)
    m = re.search(r"\d\.\s?신청자격\s?(?:■\s?)?입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재", t)   # '(26. 10. 12.)' 띄어 쓴 날짜 (익산부송3 2015122300020895)
    if not m:
        # 10년 공공임대 리츠 예비입주자(대구 대곡·옥포·테크노4 0000061187, 2026-10-22): '신청자격 ■ 입주자 모집공고일(…) 현재 해당 주택건설지역(대구광역시 및 경상북도)의
        # 무주택세대구성원인 성년자 … ※ 청약저축 가입여부·세대주 여부·과거 당첨사실여부·소득기준 및 자산기준 충족여부는 불문' — 거주지역은 읽고, 통장·소득·자산은 묻지 않음.
        # 불문 문장은 글자 사이가 띄어 나오는 도구가 있어(pypdf '청 약 저 축') 공백을 빼고 본다. 다섯 낱말이 모두 있을 때만 배제로 본다
        mr = re.search(r"신청\s?자격\s?■\s?입주자\s?모집\s?공고일\s?\([\d.\s]+\)\s?현재\s?해당\s?주택\s?건설\s?지역\s?\(([^)]{1,60})\)의?\s?무주택\s?세대구성원인\s?성년자", t)
        tail = re.sub(r"\s", "", t[mr.end(): mr.end() + 400]) if mr else ""
        nf = re.search(r"청약저축가입여부·?세대주여부·?과거당첨사실여부·?소득기준및자산기준충족여부는불문", tail)
        if mr and nf:
            names = re.sub(r"\s", "", mr.group(1))
            sidos = sorted({v for k, v in SIDO_SHORT.items() if re.sub(r"\s", "", k) in names})
            if sidos:
                quote = _q(t, mr, 0, 0)
                raw = t[mr.end(): mr.end() + 400]
                k = raw.find("불문")
                nfq = re.sub(r"\s+", " ", raw[: k + 2]).strip() if k >= 0 else quote   # 원문 그대로(띄어 쓴 글자도 그대로)
                q = {"region": quote, "homeless": quote, "account": nfq, "income": nfq, "asset": nfq}
                g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
                return [g], {"일반": q}, {"regions": sidos, "account": "none"}
        # 10년 공공임대 리츠 예비입주자(광주선운 3BL 0000061188, 2026-10-29): '신청자격 ▌입주자모집공고일(‘26.10.27.) 현재 전남광주통합특별시 (통합전 광주광역시 및 전라남도)에
        # 거주(주민등록표등본 기준)하는 성년자(만 19세 이상)인 무주택세대구성원' + '입주자저축 가입여부, 과거당첨 사실여부, 소득 및 자산기준 충족여부에 관계없이 신청 가능'.
        # 거주지역은 공고문이 괄호에 적은 통합 전 시·도(광주·전남)로 읽는다. 두 문장이 모두 있을 때만
        mg = re.search(r"신청\s?자격\s?▌?\s?입주자\s?모집\s?공고일\s?\([^)]{4,16}\)\s?현재\s?[가-힣]+통합특별시\s?\(통합\s?전\s?([^)]{2,40})\)에\s?거주(?:\([^)]{0,20}\))?하는\s?성년자(?:\([^)]{0,12}\))?인\s?무주택\s?세대구성원", t)
        mn2 = mg and re.search(r"입주자저축\s?가입\s?여부,\s?과거\s?당첨\s?사실\s?여부,\s?소득\s?및\s?자산\s?기준\s?충족\s?여부에\s?관계\s?없이\s?신청\s?가능", t[mg.end(): mg.end() + 2500])
        if mg and mn2:
            names = re.sub(r"\s", "", mg.group(1))
            sidos = sorted({v for k, v in SIDO_SHORT.items() if re.sub(r"\s", "", k) in names})
            if sidos:
                quote, nfq = _q(t, mg, 0, 0), mn2.group(0)
                q = {"region": quote, "homeless": quote, "account": nfq, "income": nfq, "asset": nfq}
                g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
                return [g], {"일반": q}, {"regions": sidos, "account": "none"}
        # 10년 공공임대 리츠 예비입주자(울산 송정하우스디 B3 0000061193, 2026-10-30 아침 자동 고치기): '신청자격 ■ 입주자모집공고일(2026.10.29.) 현재 울산광역시에
        # 거주중인 만 19세 이상인 성년자인 무주택 세대구성원' + '■ 입주자저축 가입여부, 과거당첨사실여부, 소득 및 자산기준 충족여부와 관계없이 신청가능'.
        # 거주지역은 시·도 정식 이름 하나가 적혔을 때만(SIDO_SHORT 에 있는 이름), 두 문장이 모두 있을 때만 받는다
        mk = re.search(r"신청\s?자격\s?■\s?입주자\s?모집\s?공고일\s?\([\d.\s]+\)\s?현재\s?([가-힣]{2,10})에\s?거주\s?중인\s?만\s?19세\s?이상인\s?성년자인\s?무주택\s?세대\s?구성원", t)
        mn3 = mk and re.search(r"입주자저축\s?가입\s?여부,\s?과거\s?당첨\s?사실\s?여부,\s?소득\s?및\s?자산\s?기준\s?충족\s?여부와\s?관계\s?없이\s?신청\s?가능", t[mk.end(): mk.end() + 2500])
        if mk and mn3 and mk.group(1) in SIDO_SHORT:
            quote, nfq = _q(t, mk, 0, 0), mn3.group(0)
            q = {"region": quote, "homeless": quote, "account": nfq, "income": nfq, "asset": nfq}
            g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
            return [g], {"일반": q}, {"regions": [SIDO_SHORT[mk.group(1)]], "account": "none"}
        # 10년 공공임대 리츠 예비입주자(평택·안성 0000061201, 2026-11-06 아침 자동 고치기): '신청자격 ■ 입주자모집공고일(2026.11.05) 현재 수도권(서울특별시,
        # 인천광역시 및 경기도)에 거주(주민등록표등본 기준)하는 성년자 (만19세이상)인 무주택세대구성원' + '본인 및 세대구성원이 청약통장가입여부, 소득기준 및
        # 자산기준 충족여부 등에 관계없이 신청 가능'. 거주지역은 괄호 안 시·도 정식 이름으로 읽고(셋 다 시·도 이름일 때만), 두 문장이 모두 있을 때만 받는다
        mc = re.search(r"신청\s?자격\s?■\s?입주자\s?모집\s?공고일\s?\([\d.\s]+\)\s?현재\s?수도권\s?\(([^)]{4,40})\)에\s?거주(?:\([^)]{0,20}\))?하는\s?성년자\s?(?:\([^)]{0,12}\))?인\s?무주택\s?세대구성원", t)
        mn4 = mc and re.search(r"청약통장\s?가입\s?여부,\s?소득\s?기준\s?및\s?자산\s?기준\s?충족\s?여부\s?등에\s?관계\s?없이\s?신청\s?가능", t[mc.end(): mc.end() + 2500])
        if mc and mn4:
            parts = [p for p in re.split(r",|및", re.sub(r"\s", "", mc.group(1))) if p]
            if parts and all(p in SIDO_SHORT for p in parts):
                quote, nfq = _q(t, mc, 0, 0), mn4.group(0)
                q = {"region": quote, "homeless": quote, "account": nfq, "income": nfq, "asset": nfq}
                g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
                return [g], {"일반": q}, {"regions": sorted({SIDO_SHORT[p] for p in parts}), "account": "none"}
        # 10년 공공임대 리츠 무순위 예비입주자(파주운정 A20·A4 0000061210·0000061212, 2026-11-17): 'Ⅱ 신청자격 … ■ 공급신청 자격자 (무주택 세대구성원만 신청가능)
        # • 모집공고일 기준 수도권에 거주(주민등록표등본 기준)하는 무주택세대구성원인 만19세 이상의 성년자' + '※ 청약저축 가입여부, 소득 및 자산기준 충족여부와는 상관없이 신청 가능합니다'.
        # 공고문이 시·도 이름을 괄호로 적지 않고 '수도권'이라고만 적음 — 수도권은 수도권정비계획법 제2조제1호(서울특별시·인천광역시·경기도). 두 문장이 모두 있을 때만 받는다
        mp = re.search(r"공급\s?신청\s?자격자\s?\(무주택\s?세대\s?구성원만\s?신청\s?가능\)\s?•?\s?모집\s?공고일\s?기준\s?수도권에\s?거주\s?\(주민등록표\s?등본\s?기준\)\s?하는\s?무주택\s?세대구성원인\s?만\s?19세\s?이상의\s?성년자", t)
        mn5 = mp and re.search(r"청약저축\s?가입\s?여부,\s?소득\s?및\s?자산\s?기준\s?충족\s?여부와는\s?상관\s?없이\s?신청\s?가능", t[mp.end(): mp.end() + 800])
        if mp and mn5:
            quote, nfq = _q(t, mp, 0, 0), mn5.group(0)
            q = {"region": quote, "homeless": quote, "account": nfq, "income": nfq, "asset": nfq}
            g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
            return [g], {"일반": q}, {"regions": ["경기", "서울", "인천"], "account": "none"}
        # 무순위 예비입주자(충북혁신4 0000061184): '1. 신청 자격 ■ 입주자저축 가입 여부, 과거당첨사실여부, 당해주택 건설지역 거주여부, 소득 및 자산기준충족여부 등과
        # 관계없이 신청 가능 … ■ 입주자 모집공고일(…) 현재 무주택세대구성원인 성년자' — 거주지역·청약통장·소득·자산 모두 묻지 않음
        mu = re.search(r"신청\s?자격\s?■\s?(?:입주자저축|청약저축)\s?가입\s?여부,\s?과거\s?당첨\s?사실\s?여부,\s?당해\s?주택\s?건설\s?지역\s?거주\s?여부,\s?"
                       r"소득\s?및\s?자산\s?기준\s?충족\s?여부\s?등과\s?관계\s?없이\s?신청\s?가능", t)
        mh = mu and re.search(r"입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?무주택세대구성원인\s?성년자", t[mu.end(): mu.end() + 800])
        if not (mu and mh):
            return _public_terms_capital(t)
        q = {"income": _q(t, mu, 0, 0), "asset": _q(t, mu, 0, 0), "region": _q(t, mu, 0, 0), "account": _q(t, mu, 0, 0), "homeless": mh.group(0)}
        g = {"key": "일반", "name": "일반", "homeless": "household", "income_pct": "excluded", "asset_manwon": "excluded", "car_manwon": "excluded", "age_min": None, "age_max": None}
        return [g], {"일반": q}, {"regions": [], "account": "none"}
    sec = t[m.start(): m.start() + 6000]
    end = re.search(r"\d\.\s?모집일정|\d\.\s?신청\s?방법|\d\.\s?공급일정", sec)
    sec = sec[: end.start()] if end else sec
    extra, q = {}, {}
    if (mr := re.search(r"주택건설지역\(([^)]*(?:\([^)]*\))?[^)]*)\)(?:에\s?거주하는)?\s?무주택세대구성원", sec)):
        names = re.sub(r"\s", "", mr.group(1))
        sidos = sorted({v for k, v in SIDO_SHORT.items() if re.sub(r"\s", "", k) in names})
        q["region"] = _q(sec, mr, 0, 10)
        if sidos:
            extra["regions"] = sidos
        elif re.fullmatch(r"[가-힣]{1,8}(?:시|군)", names):
            # 시·군 하나만 적힘('주택건설지역(익산시)') — 시·도는 공고의 시·도로 parse_lh_terms 가 정한다. 시·도 이름이 없다고 '어디서나'(빈 목록)로 보지 않는다
            extra["_local_sigun"] = names
            if (mo := re.search(r"남은\s?주택이\s?있을\s?경우\s?다른\s?지역\s?\(([^)]{1,40})\)\s?거주자에게\s?공급", t)):
                extra["_local_others"] = re.sub(r"(시|군)외", r"\1 외 ", re.sub(r"\s", "", mo.group(1)))
    elif re.search(r"주택건설지역\s?\(\s?주택공급에\s?관한\s?규칙\s?제4조제3항\s?각\s?호\s?해당지역\s?기재\s?\)\s?에\s?거\s?주하는\s?무주택세대구성원", sec) and \
            (mp := re.search(r"해당\s?주택건설지역\s?\(([가-힣]{1,8}(?:시|군))\)\s?의\s?거주자에게\s?우선\s?공급하고,\s?남은\s?주택이\s?있을\s?경우\s?다른\s?지역\s?\(([^)]{1,40})\)\s?거주자에게\s?공급", t)):
        # 익산어양4단지 50년 공공임대(2015122300021129, 2026-11-25): 신청자격 첫 문장의 지역 칸이 서식 안내글 그대로
        # '주택건설지역(주택공급에 관한 규칙 제4조제3항 각 호 해당지역 기재)에 거주하는 무주택세대구성원' — 지역 이름은 순위 결정기준
        # '해당 주택건설지역(익산시)의 거주자에게 우선 공급하고, 남은주택이 있을 경우 다른지역(익산시외 전북특별자치도) 거주자에게 공급' 에서만 읽는다
        extra["_local_sigun"] = mp.group(1)
        extra["_local_others"] = re.sub(r"(시|군)외", r"\1 외 ", re.sub(r"\s", "", mp.group(2)))
        q["region"] = _q(t, mp, 0, 0)
    elif re.search(r"현재\s?당해\s?주택\s?건설\s?지역에\s?거주하는\s?무주택세대구성원", sec) and \
            (mp := re.search(r"해당\s?주택건설지역\s?\(([가-힣]{1,8}(?:시|군))\)\s?의\s?거주자에게\s?우선\s?공급하고,\s?남은\s?주택이\s?있을\s?경우\s?다른\s?지역\s?\(([^)]{1,40})\)\s?거주자에게\s?공급", t)):
        # 구미인의 50년 공공임대(2015122300021164, 2026-12-05 아침 자동 고치기): 신청자격 첫 문장이 지역 이름 없이
        # '입주자모집공고일(2026.12.04.) 현재 당해 주택건설지역에 거주하는 무주택세대구성원' — 지역 이름은 익산어양4 처럼 순위 결정기준
        # '해당 주택건설지역(구미시)의 거주자에게 우선 공급하고, 남은주택이 있을 경우 다른지역 (구미시외 경상북도 및 대구광역시)거주자에게 공급' 에서만 읽는다.
        # 다른 시·도(대구광역시)가 적히면 parse_lh_terms 가 그 시·도도 신청 가능 지역에 넣고 '확인'으로 둔다(불가로 보지 않음)
        extra["_local_sigun"] = mp.group(1)
        extra["_local_others"] = re.sub(r"및", " 및 ", re.sub(r"(시|군)외", r"\1 외 ", re.sub(r"\s", "", mp.group(2))))
        q["region"] = _q(t, mp, 0, 0)
    elif re.search(r"국내에\s?거주하는\s?성년자인\s?무주택세대구성원", sec):
        extra["regions"] = []
    if (ma := re.search(r"청약저축\s?포함\)에\s?가입하여\s?(\d+)개월이\s?지난\s?자로서[^.]{0,40}?(\d+)회\s?이상\s?납입한\s?자", sec)):
        extra["account"] = {"months": int(ma.group(1)), "count": int(ma.group(2)), "rank2_any": bool(re.search(r"2순위[^■]{0,120}?가입되어\s?있고", sec))}
        q["account"] = _q(sec, ma, 30, 10)
    elif (ma := re.search(r"1순위\s?(?:예비)?입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?주택청약종합저축\s?\(청약저축\s?포함\)에\s?가입하여\s{0,2}(\d)년이\s?지난\s?자로서[^.]{0,40}?(\d+)회\s?이상\s?납입한\s?자", sec)):
        # 가입 기간이 '개월'이 아니라 '년'으로 적힌 꼴 (문산당동1 50년 공공임대 2015122300021232, 2026-12-30 아침 자동 고치기):
        # '1순위 예비입주자 모집공고일(2026.12.29) 현재 주택청약종합저축(청약저축 포함)에 가입하여 1년이 지난 자로서 매월 약정납입일에 월납입금을 12회 이상 납입한 자'
        # '2순위 … 가입되어 있고 1순위에 해당되지 아니하는 자'. 1년 = 12개월로 옮긴다. 1순위 줄 머리('1순위 … 모집공고일(…) 현재')가 붙어 있을 때만
        extra["account"] = {"months": int(ma.group(1)) * 12, "count": int(ma.group(2)), "rank2_any": bool(re.search(r"2순위[^■]{0,120}?가입되어\s?있고\s?1순위에\s?해당되지\s?아니하는\s?자", sec))}
        q["account"] = _q(sec, ma, 0, 0)
    elif (ms := re.search(r"\d\.\s?선정기준(.{0,4000}?)(?:\d\.\s?신청서류|$)", t[m.end():])) and (mk := re.search(r"■\s?순위\s?결정\s?기준", ms.group(1))):
        # 순위(청약통장) 표가 신청자격 절이 아니라 뒤의 '7. 선정기준 ■ 순위 결정기준' 표에 있는 꼴 (제천장락1 2015122300020975, 2026-11-10):
        # '1순위 예비입주자 모집공고일(…) 현재 주택청약종합저축(청약저축 포함)에 가입하여 6개월이 지난 자로서 … 6회 이상 납입한 자'
        # '2순위 … 가입되어 있고 1순위에 해당되지 아니하는 자'. 선정기준 절의 '순위 결정기준' 제목 뒤 1순위 줄에서만 읽는다
        rk = ms.group(1)[mk.end(): mk.end() + 1500]
        if (ma := re.search(r"1순위\s?(?:예비)?입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?주택청약종합저축\s?\(청약저축\s?포함\)에\s?가입하여\s?(\d+)개월이\s?지난\s?자로서[^.]{0,40}?(\d+)회\s?이상\s?납입한\s?자", rk)):
            extra["account"] = {"months": int(ma.group(1)), "count": int(ma.group(2)), "rank2_any": bool(re.search(r"2순위[^■]{0,120}?가입되어\s?있고\s?1순위에\s?해당되지\s?아니하는\s?자", rk))}
            q["account"] = _q(rk, ma, 0, 0)
    if (mn := re.search(r"청약저축\s?가입여부,\s?과거당첨사실여부,\s?소득\s?및\s?자산요건\s?충족\s?여부와\s?관계없이", t)):
        extra["account"] = "none"
        inc = asset = car = "excluded"
        q["income"] = q["asset"] = _q(t, mn, 10, 20)
    elif not re.search(r"소득|자산", sec) and re.search(r"무주택세대구성원", sec) and (extra.get("regions") is not None or extra.get("_local_sigun")) and extra.get("account"):
        # 신청자격 절에 소득·자산 기준이 없음 (50년 공공임대). '글자가 없다'는 추론이라, 그 절을 제대로 찾았다는 근거(무주택·거주지역·청약통장 문장)가
        # 모두 있을 때만 배제로 본다 — 절 경계를 잘못 잡아 글자를 못 찾으면 소득·자산을 보지 않고 '가능'이 될 수 있어서 (2026-10-05 안전성 점검)
        inc = asset = car = "excluded"
        q["income"] = q["asset"] = "신청자격 절에 소득·자산 기준 없음: " + sec[:160]
    else:
        inc = asset = car = None
    g = {"key": "일반", "name": "일반", "homeless": "household" if re.search(r"무주택세대구성원", sec) else None,
         "income_pct": inc, "asset_manwon": asset, "car_manwon": car, "age_min": None, "age_max": None}
    return [g], {"일반": q}, extra


GWANGJU_GU = ("광산구", "동구", "서구", "남구", "북구")   # 통합 전 광주광역시 자치구 전부 (전남광주통합특별시, 2026-10-29 운영자: 이 다섯 구 = 광주)
METRO = {"서울": "서울", "부산": "부산", "대구": "대구", "인천": "인천", "광주": "광주", "대전": "대전", "울산": "울산", "세종": "세종"}


_LOCAL_HINT = re.compile(r"현재\s?[^.\n]{0,40}?(?:에|에서)\s?거주하(?:는|고\s?있는)[^.\n]{0,30}?(?:성년자|무주택\s?세대구성원)")


_SIDO_PRE = "|".join(sorted(set(SIDO_SHORT) | set(SIDO_SHORT.values()), key=len, reverse=True))


def parse_local(t: str, region: Optional[str]) -> Optional[dict]:
    """신청자격 첫 문장의 거주 요건 — '입주자 모집공고일(…) 현재 부산시에 거주하는 성년자인 무주택세대구성원'(영구임대 등).
    순위(1순위 해당 시 거주)는 자격이 아니라 읽지 않는다. region = 공고의 시·도(API CNP_CD_NM)."""
    # '현재 주민등록상 홍성군에'(홍성 903) · '현재 충남 아산시에'(아산읍내 868, 시·도 앞머리) 도 같은 문장 (2026-10-20 임대 못 읽음 전수검사)
    # 2026-07 출범한 전남광주통합특별시: '현재 전남광주통합특별시 광산구, 동구, 서구, 남구, 북구에 거주하는 성년자인 무주택세대구성원'(광주 영구임대 2015122300020966 등).
    # 다섯 구 = 통합 전 광주광역시 전체 → 시·도 '광주'로 판정 (2026-10-29 운영자 결정). 다섯 구가 다 적힌 때만 — 일부 구만 적히면 지금처럼 '확인'
    mg = re.search(r"신청자격\s?입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?전남광주통합특별시\s?((?:[가-힣]{1,3}구,?\s?){1,5})에\s?거주하는\s?성년자인\s?무주택세대구성원", t)
    if mg and set(re.findall(r"[가-힣]{1,3}구", mg.group(1))) == set(GWANGJU_GU):
        return {"name": "광주(통합특별시 " + "·".join(g[:-1] for g in GWANGJU_GU) + "구)", "sido": "광주", "sigun": None, "quote": _q(t, mg, 0, 0)}
    # '현재 전남광주통합특별시 나주시에 거주하는 성년자인 무주택세대구성원'(나주용산1 영구임대 2015122300021159, 2026-11-30): 통합특별시 아래의 시·군은
    # 통합 전 전라남도의 시·군이다(통합 전 광주광역시에는 자치구뿐) → 시·도 '전남', 시·군 그대로. 구 이름이면 위 규칙(다섯 구)이 아닌 한 읽지 않는다
    mj = re.search(r"신\s?청\s?자\s?격\s?입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?전남광주통합특별시\s?([가-힣]{1,4}(?:시|군))에\s?거주하는\s?성년자인\s?무주택세대구성원", t)
    if mj and (region or "전남광주통합특별시") in ("전남광주통합특별시", "전라남도"):
        return {"name": mj.group(1), "sido": "전남", "sigun": mj.group(1), "quote": _q(t, mj, 0, 0)}
    # '3. 신 청 자 격 입주자 모집공고일(2026.11.19.) 현재 서울특별시에 거주하는 성년자인 무주택세대구성원' — 제목 글자 사이 띄어쓰기 (서울 영구임대 2015122300021109, 2026-11-20 아침 자동 고치기)
    m = re.search(r"신\s?청\s?자\s?격\s?입주자\s?모집공고일\s?\([\d.\s]+\)\s?현재\s?(?:주민등록상\s?)?(?:(" + _SIDO_PRE + r")\s)?([가-힣]{1,10}?)(?:에\s?거주하는|에\s?주민등록이\s?등재된)\s?성년자인\s?무주택세대구성원", t)
    if not m:
        return None
    pre, nm = m.group(1), m.group(2)
    base = re.sub(r"(광역시|특별시|특별자치시|시)$", "", nm)
    if base in METRO and not pre:
        return {"name": nm, "sido": METRO[base], "sigun": None, "quote": _q(t, m, 0, 0)}
    sido = SIDO_SHORT.get(region or "") if region else None
    if pre:
        ps = SIDO_SHORT.get(pre) or (pre if pre in SIDO_SHORT.values() else None)
        if sido and ps != sido:   # 앞머리 시·도와 공고 시·도가 다르면 추측하지 않음 → 거주 요건 '확인'
            return None
        sido = ps
    return {"name": nm, "sido": sido, "sigun": nm, "quote": _q(t, m, 0, 0)}


def parse_lh_terms(text: str, kind: str, name: str = "", region: Optional[str] = None) -> dict:
    t = flat(text)
    res = {"relaxed": is_relaxed(t, name), "homeless_relaxed": bool(re.search(r"(?:연접|해당)\s?지역에\s?주택(?:이|을)?\s?(?:없|소유하지)|무주택\s?여부\s?[가-힣]{2,6}(?:시|군)에만\s?주택이\s?없으면\s?허용", t)),   # 양산 21069 '무주택 여부 양산시에만 주택이 없으면 허용'(2026-11-17) ·   # 포항블루밸리 963 '무주택 요건 해당지역에 주택이 없을 경우 허용'(2026-10-31)
           "homeless_max1": bool(re.search(r"2호\s?(?:또는\s?2세대\s?)?이상의\s?주택\s?또는\s?분양권을\s?소유하고\s?있는\s?사람은\s?제외", t)),   # 무주택 완화여도 2호 이상은 제외(삼척도계 581)
           "income_basis": None, "groups": [], "quotes": {}, "income_table_100": None}
    if kind in ("국민임대", "영구임대"):
        g, q = _general_terms(t, kind)
        # 고령자복지주택: 신청자격 첫 문장에 나이 요건 — '4. 신청자격 입주자 모집공고일(2026.11.11.) 현재 만 65세 이상으로서 무주택세대구성원 요건을 만족하고'
        # → 계층 '고령자'(만 65세 이상). 나이를 안 보면 65세 미만도 '가능'으로 보인다 (인제서화 2015122300021033, 2026-11-11)
        ma = re.search(r"신청\s?자격\s?입주자\s?모집\s?공고일\s?\([\d.\s]+\)\s?현재\s?만\s?65\s?세\s?이상으로서\s?무주택세대구성원", t)
        if ma:
            g.update(key="고령자", name="고령자", age_min=65)
            q["age"] = _q(t, ma)
        res["groups"], res["quotes"] = [g], {g["key"]: q}
        res["income_basis"] = "도시근로자 월평균소득"
    elif kind == "행복주택":
        res["groups"], res["quotes"] = _happy_groups(t)
        res["income_basis"] = "도시근로자 월평균소득"
        res["income_table_100"] = income_table(t)
    elif kind == "통합공공임대":
        res["groups"], res["quotes"] = _integrated_groups(t)
        res["income_basis"] = "기준 중위소득"
        res["income_table_100"] = income_table(t)
        res["income_add_per"] = income_add_per(t)   # 8인 초과 1인당 (공고문 표 아래 문장)
    if any(g.get("key") == "신혼부부·한부모" for g in res["groups"]):
        res["prewed_ok"] = bool(re.search(r"예비\s?신혼부부", t))   # 신혼부부 계층에 예비신혼부부 포함 — 공고문에 있을 때만 화면이 묻는다
    if kind == "행복주택":
        res["unknown_groups"] = unknown_happy_groups(t)
    elif kind == "공공임대":
        res["groups"], res["quotes"], extra = _public_terms(t)
        nm, oth = extra.pop("_local_sigun", None), extra.pop("_local_others", None)
        res.update(extra)
        sido = SIDO_SHORT.get(region or "")
        if nm and sido:   # '주택건설지역(익산시)에 거주하는' → 전북 · 익산시 (공고 시·도를 모르면 regions 를 비워 둬 화면은 확인 필요)
            res["regions"] = [sido]
            res["local"] = {"name": nm, "sido": sido, "sigun": nm, "quote": res["quotes"].get("일반", {}).get("region")}
            if oth:   # 공고문 선정순서 '남은 주택이 있을 경우 다른지역(익산시 외 전북특별자치도) 거주자에게 공급' → 같은 시·도 다른 시·군은 '불가'가 아니라 확인
                res["local"]["sigun_others_check"] = f"남은 주택이 있으면 다른 지역({oth}) 거주자에게도 공급한다고 해요(후순위)"
                # 다른 지역에 공고 시·도 밖의 시·도 정식 이름이 있으면('구미시외 경상북도 및 대구광역시', 구미인의 2015122300021164) 그 시·도 거주자도
                # 불가가 아니라 확인 — 신청 가능 지역에 넣고 local.others_check 로 둔다. 시·도 정식 이름(SIDO_SHORT 열쇠)만 본다
                more = sorted({v for k, v in SIDO_SHORT.items() if k in re.sub(r"\s", "", oth)} - {sido})
                if more:
                    res["regions"] = [sido] + more
                    res["local"]["others_check"] = res["local"]["sigun_others_check"]
    loc = parse_local(t, region)
    if loc:
        res["local"] = loc
    elif "local" in res:
        pass
    elif kind == "공공임대" and res.get("regions") and (ml := _LOCAL_HINT.search(t)) and re.search(r"주택건설지역\(", ml.group(0)):
        pass   # 공공임대 '주택건설지역(음성군 또는 충청북도)에 거주하는' 은 신청 가능 거주지역(regions)으로 이미 읽음 (음성금왕1 879)
    elif (ml := _LOCAL_HINT.search(t)) and not re.search(r"국내", ml.group(0)):
        # 신청자격에 '공고일 현재 ○○에 거주하는 성년자' 같은 거주 요건 문장이 보이는데 어디인지 읽지 못함 → 화면은 거주 요건을 '확인'으로
        # (요건 문장을 못 찾으면 요건이 없는 것으로 판정되는 경로를 막는다, 2026-10-06 안전성 점검 후속)
        res["local_unread"] = ml.group(0)[:80]
    for g in res["groups"]:          # 직업기준 주민등록 요건 → 시·도 (시·군 이름이면 공고의 시·도)
        if g.get("job_regions"):
            g["job_sidos"] = sorted({SIDO_SHORT.get(n) or SIDO_SHORT.get(region or "") for n in g["job_regions"]} - {None})
    return res


# ── 임대조건 (보증금·월 임대료) ─────────────────────────────────────────────
# LH API 는 보증금·월세를 '공고문 참조'로만 준다. 공고문 임대조건 표의 한 줄은 '임대보증금 계 · 계약금 · 잔금 · 월 임대료' 순서라
# 계 = 계약금 + 잔금 이 맞는 네 숫자만 받는다(맞지 않으면 버림 — 추측하지 않음). 계약금 칸이 합쳐진 표(익산제3일반산단)는 앞줄 계약금으로 같은 검사를 한다.
_NUM = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")


def _norm_type(s: str) -> str:
    return re.sub(r"\s|형|㎡", "", s or "")


def _rent_group(lbl: str) -> Optional[str]:
    l = re.sub(r"\s", "", lbl)
    for pat, name in ((r"「?가」?군", "가군"), (r"「?나」?군", "나군")):
        if re.search(pat, l):
            return name
    if (m := re.findall(r"(\d)구간", l)):
        # 맨 뒤(금액 바로 앞) 구간 — 앞 줄이 계 ≠ 계약금 + 잔금이라 버려지면 그 줄 이름도 글에 남는다
        # (2026-12-04 고흥도양 2015122300021116 41AS '2구간 10,208,000 510,400 9,767,600' 원문 오타로 버려지고 3구간 금액이 '2구간'으로 읽힘)
        return f"{m[-1]}구간"
    if re.search(r"청년\(?소득(?:無|X|없)", l):
        return "대학생·청년(소득 없음)" if "대학생" in l else "청년(소득 없음)"
    if re.search(r"소득\)?\s?(?:有|O|있)", l):
        return "청년(소득 있음)"
    if re.search(r"소득\)?\s?(?:無|X|없)", l):
        return "청년(소득 없음)"
    for pat, name in ((r"신혼부부", "신혼부부·한부모"), (r"주거급여", "주거급여수급자"), (r"고령자", "고령자"), (r"대학생", "대학생"), (r"청년", "청년")):
        if re.search(pat, l):
            return name
    return None


def parse_lh_rents(text: str, unit_types: list[str]) -> list[dict]:
    t = flat(text)
    types = sorted({_norm_type(u) for u in unit_types if u}, key=len, reverse=True)
    toks = [(m.start(), m.end(), int(m.group(0).replace(",", ""))) for m in _NUM.finditer(t)]
    rows, seen = [], set()
    cur_type, cur_complex, last_end, last_quad, last_contract = None, None, 0, None, None
    i = 0
    while i < len(toks) - 2:
        s0, e0, a = toks[i]
        found = None
        if i + 3 < len(toks):
            b, c, d = toks[i + 1][2], toks[i + 2][2], toks[i + 3][2]
            if a == b + c and b > 0 and c > 0:
                found = (a, b, d, toks[i + 3][1], 4)
        if not found and last_contract and toks[i + 1][2] and a == toks[i + 1][2] + last_contract and i + 2 < len(toks) \
                and not re.search(r"\(\s?[+\-−]\s?\)\s?$", t[max(0, s0 - 8):s0]):
            # '(-) 18,000,000 12,000,000 482,500' 은 '최대 전환 시' 칸(보증금 감액·전환 뒤 보증금·월 임대료) — 앞 줄 계약금과 우연히 맞아도 임대조건 줄이 아니다
            # (2026-10-22 대구 10년 공공임대 0000061187 테크노4 59B 가 보증금 1,800만·월 48만으로 잘못 읽힘)
            found = (a, last_contract, toks[i + 2][2], toks[i + 2][1], 3)
        if not found:
            i += 1
            continue
        dep, contract, rent, end, used = found
        thousand = dep < 1_000_000 and "천원" in t[max(0, s0 - 3000): s0]   # 금액 단위가 천원인 표(군산 7개 단지·양산 삼성파크빌)
        dep_won = dep * 1000 if thousand else dep
        if not (1_000_000 <= dep_won <= 500_000_000 and 10_000 <= rent <= 3_000_000 and contract < dep):
            i += 1
            continue
        # 앞 줄과 이 줄 사이 글자에서 주택형·계층을 찾는다 (금액 숫자는 빼고)
        lbl_raw = t[last_end:s0] if last_end else t[max(0, s0 - 400):s0]
        lbl = re.sub(r"\(\s?[+\-−]\s?\)\s?[\d,]+|[\d]{1,3}(?:,\d{3})+", "¤", lbl_raw)   # ¤ = 금액이 있던 자리 (2026-12-02: 사이에 금액이 있던 주택형끼리는 묶지 않는다)
        lbl_ns = re.sub(r"\s", "", lbl)
        lbl_full = lbl
        cut0 = max(lbl.rfind("잔금"), lbl.rfind("월임대료"), lbl.rfind("월 임대료"))
        if cut0 >= 0 and ("임대보증금" in lbl or "계약금" in lbl):
            lbl = lbl[cut0 + 2:]                 # 표 머리글 앞의 글(앞 표의 면적 등)은 먼저 보지 않는다
        if not re.search(r"(?<![\d.,])\d{2,3}(?:\.\d{1,4})?(?:\s?[A-Z]{1,2}\d?)?(?![\d,])", re.sub(r"[\d.]+\s?%", " ", lbl)):
            m_h = [x for x in re.findall(r"【([^】]{1,40})】", lbl_full) if re.search(r"\d", x)]   # 통합공공임대 '【 31 A 】 구간별 임대조건' 머리글의 주택형
            if m_h:
                lbl = m_h[-1] + " " + lbl
        lbl_t = re.sub(r"[\d.]+\s?%|\d{4}[.\-]\d{1,2}[.\-]\d{1,2}|-\s?\d{1,2}\s?-", " ", lbl)
        lbl_t = re.sub(r"(\d)\s+([A-Z]{1,2})(?![a-z])", r"\1\2", lbl_t)        # '【 31 A 】' → 31A
        lbl, lbl_full = lbl.replace("¤", " "), lbl_full.replace("¤", " ")   # ¤ 는 주택형 묶기(lbl_t)에만 쓴다
        hits = [m for m in re.finditer(r"(?<![\d.,])(\d{2,3}(?:\.\d{1,4})?(?:[A-Z]{1,2}\d?(?:-\d(?![\d,]))?)?)(?!\d|,\d{3})", lbl_t)   # '55A-1' 주거약자 주택형(신혼희망 행복주택 2015122300020886)
                if not m.group(1).startswith("0") and 10 <= float(re.match(r"[\d.]+", m.group(1)).group(0)) <= 200]   # 주택형(전용면적) 범위 — 천원 단위 계약금 '300' 같은 금액은 뺀다
        hit = None
        if hits:
            cl = [hits[-1]]
            for m in reversed(hits[:-1]):          # '25A 25B' · '31A, 31AS, 31B' 처럼 붙어 있는 주택형은 한 줄로 묶는다
                if re.fullmatch(r"[\s,/·]*", lbl_t[m.end(): cl[0].start()]):
                    cl.insert(0, m)
                else:
                    break
            hit = (cl[0].start(), "/".join(m.group(1) for m in cl))
            gw = re.search(r"대학생|청년|신혼|고령자|주거급여|[가나]」?\s?군|\d구간", lbl_t)
            before = [m for m in hits if gw and m.end() <= gw.start()]
            if gw and before and hits[-1].start() > gw.start():      # '16 대학생 180'(180 = 예비자 수) → 계층 앞의 16
                hit = (before[-1].start(), before[-1].group(1))
        if hit:
            cur_type = hit[1]
            pre = re.sub(r"\s\d{2,3}(?:\.\d{1,4})?[A-Z]{0,2}\d?\s*¤[\s¤]*$", " ", lbl_t[:hit[0]])   # 금액 때문에 안 묶인 앞 줄 주택형('이천갈산3 46 ¤¤¤ 51')은 단지 이름이 아니다
            pre = re.sub(r"[()（）\[\]【】:¤]", " ", pre)
            pre = re.sub(r"\s\d{3}\.\d{2,4}[A-Z]{1,2}\d?\s*$", " ", pre)   # 단지명 뒤 주택형 코드 '049.7600A'(10년 공공임대 리츠 표, 0000061187)
            mc = re.search(r"([가-힣][가-힣0-9·\- ]{0,24}[가-힣0-9])\s*$", pre)
            name = mc.group(1).strip() if mc else ""
            name = re.split(r"입주\s?시|계약\s?시|잔\s?금|계약금|임\s?대\s?료|보\s?증\s?금|\(원\)|\b원\b", name)[-1].strip()
            if re.fullmatch(r"(?:[가-힣0-9]\s)+[가-힣0-9]+", name):      # '삼 성 파 크 빌' 처럼 글자마다 띄운 표
                name = name.replace(" ", "")
            if name and not re.search(r"원$|단위|구간|주택형|공급|형별|천원|대상|계층|군$|주거약자|^원\s|최대|전환", name) and _rent_group(name) is None:
                cur_complex = name
        elif cur_type is None and len(types) == 1:
            cur_type = types[0]
        cut = max(lbl.rfind("잔금"), lbl.rfind("월임대료"), lbl.rfind("월 임대료"))   # 표 머리글(가군·나군 이름이 다 들어 있음)은 계층 판단에서 뺀다
        grp = _rent_group(lbl[cut + 2:] if cut >= 0 and ("임대보증금" in lbl or "계약금" in lbl) else lbl)
        ga_na = bool(re.search(r"가\s?군[^.]{0,80}나\s?군", t[max(0, s0 - 3000):s0]))   # 영구임대 가군·나군 표 — 계층은 가군·나군만
        if ga_na and grp not in ("가군", "나군"):
            grp = None
        back = t[max(0, s0 - 2500): s0]
        if back.rfind("상한 임대조건") > max(back.rfind("구간별 임대조건"), back.rfind("구간별임대조건")):
            grp = "생계·의료급여 수급자 등 상한"   # 통합공공임대 '[주거급여 수급자가 아닌 경우] 상한 임대조건' 표
        if grp is None and last_quad and last_quad["group"] == "가군" and last_quad["type"] == cur_type and not hit:
            grp = "나군"
        if grp is None and hit and ga_na:
            grp = "가군"
        if cur_type is None:
            i += 1
            continue
        key = (cur_complex, cur_type, grp, dep_won, rent)
        row = {"complex": cur_complex, "type": cur_type, "group": grp, "deposit": dep_won, "rent": rent}
        if key not in seen:
            seen.add(key)
            rows.append(row)
        last_quad = row
        last_end, last_contract = end, contract
        i += used
    return rows


def tidy_rents(rows: list[dict], units: list[dict]) -> list[dict]:
    """임대조건 표 줄의 주택형·단지 이름을 공급 API(주택형·전용면적·단지 이름)에 비춰 다듬는다. 금액과 줄 수는 건드리지 않는다.
    표에는 주택형 말고도 최대 거주기간(10·14·20년), 단지 번호(13단지), 면적 합계(46.6469)가 같은 줄에 있어 그것이 주택형 이름에 섞였다
    (2026-12-02 서울가좌·휘경 행복주택 2015122300021145 '10/36/25/30/36.39/32.9334/…', 대구신서 21018 '13/26A', 고창무장 21089 '63.290/29B').
    - 여러 숫자가 묶인 이름: 공급 주택형에 가까운 것(글자 붙은 26A, 전용면적·주택형 숫자에서 1 미만)만 남긴다. 글자 없는 숫자가 여럿 남으면 금액에 가장 가까운 맨 뒤 하나
    - 하나뿐인 이름이 공급 주택형과 동떨어진 정수(10·20)·소수 세 자리 이상(46.6469)이면 고쳐 쓰지 않고 type_unsure 로 표시(화면이 '주택형은 공고문 확인')
      소수 한두 자리(30.48)는 전용면적 꼴이라 그대로 둔다(서귀포동홍3 21084: 공급 API 에 없는 30.48 형이 표에 있음)
    - 단지 이름이 공급 단지 이름과 두 글자도 겹치지 않으면('콘크 리트'·'해당없음'·'자녀') 지운다
    공급 API 값이 없으면 아무것도 하지 않는다."""
    nums = [float(u["area"]) for u in units if u.get("area")]
    for u in units:
        t = _norm_type(u.get("type") or "")
        if "평" not in t and (m := re.match(r"[1-9]\d{1,2}(?:\.\d+)?", t)) and 10 <= float(m.group(0)) <= 200:
            nums.append(float(m.group(0)))
    names = [re.sub(r"[^가-힣]", "", u.get("complex") or "") for u in units]
    names = [n for n in names if len(n) >= 2]

    def near(tok: str) -> bool:
        if re.search(r"[A-Z]", tok):
            return True
        dec = len(tok.split(".")[1]) if "." in tok else 0
        return dec < 3 and any(abs(float(tok) - x) < 1.0 for x in nums)

    out = []
    for r in rows:
        r = dict(r)
        if nums and r.get("type"):
            parts = r["type"].split("/")
            good = [p for p in parts if re.fullmatch(r"\d+(?:\.\d+)?(?:[A-Z]{1,2}\d?(?:-\d)?)?", p) and near(p)]
            if len(parts) > 1 and good:
                lettered = [p for p in good if re.search(r"[A-Z]", p)]
                r["type"] = "/".join(lettered) if lettered else good[-1]   # 금액에 가장 가까운(맨 뒤) 숫자
            elif not good and not re.fullmatch(r"\d+\.\d{1,2}", r["type"]):
                r["type_unsure"] = True
        if names and r.get("complex"):
            c = re.sub(r"[^가-힣]", "", r["complex"])
            if not any(c[i:i + 2] in n for i in range(len(c) - 1) for n in names):
                r["complex"] = None
        out.append(r)
    return out
