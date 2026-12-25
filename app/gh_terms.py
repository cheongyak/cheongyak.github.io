"""GH 임대 공고문의 임대조건 표 읽기 (기능 gh_rents, 2026-12-25 운영자 '이슈닫고 나머지 진행' — GH 세대수·보증금까지 읽기 중 보증금·월 임대료).

GH 공고문의 임대조건 표는 줄마다 '보증금 계 · 계약금 · 잔금 (· 월임대료)' 순서이고, 그 아래 '(+)/(-)' 로 시작하는 전환 줄이 붙는다.
PDF 글은 한 줄에 한 행으로 나오기도 하고(65345 다산 메트로3단지) 칸마다 줄이 나뉘기도 한다(65402 영구임대, 한글 파일). 그래서 줄이 아니라
낱말 흐름으로 읽는다: 쉼표 있는 금액 세 개가 이어지고 **계약금 + 잔금 = 보증금 계** 가 맞을 때만 한 행으로 받는다(검산).
표 안에 검산이 안 맞는 금액 묶음이 하나라도 있으면 표 전체를 읽지 않는다 — 추측해서 채우지 않는다.

rows: [{'complex', 'type', 'group', 'deposit'(원), 'rent'(원, 전세는 0), 'jeonse'(월 임대료 없는 표)}]"""
from __future__ import annotations

import re
from typing import Optional

_MONEY = re.compile(r"^\d{1,3}(?:,\d{3})+$")
_CONV = re.compile(r"^\([+\-−－]\)")
_HEAD = {"구분", "공급", "형별", "적용", "주택", "청약", "증감", "계", "합계", "계약금", "잔금", "임대보증금", "보증금", "월임대료", "월", "임대료", "비고", "단지명", "주택형",
         "최대전환시", "임대조건", "전환가능보증금", "한도액", "계약", "입주", "시", "계약시", "입주시", "원", "천원", "", "타입", "전용면적", "㎡", "공급유형", "공급형", "공급대상", "단지구", "분", "금"}
_STOP = re.compile(r"^[▫•※■▮ㅇ○*]")
_TYPE = re.compile(r"^\d{2,3}(?:[A-Za-z]\d?)?(?:\([A-Za-z](?:[/,][A-Za-z])*\))?(?:/[A-Za-z])*형?$")


def _clean(tok: str) -> str:
    return re.sub(r"[()（）\[\]]", "", tok)


def _one_table(text: str, start: int) -> tuple[list[dict], Optional[str], int]:
    """start = '임대보증금' 머리 자리. (행, 못 읽은 이유, 끝난 자리)"""
    head = text[start:start + 400]
    m = re.match(r"임대보증금\s*[\(（]?\s*(천원|원)", head)
    if not m:
        return [], None, start + 5
    mul = 1000 if m.group(1) == "천원" else 1
    body = re.sub(r"(?<=\d)(\([+\-−－]\))", r" \1", text[start:start + 9000])      # '64,800(-) 11,200' 처럼 붙은 전환 표시를 띄운다
    toks = [(x.group(0), x.start()) for x in re.finditer(r"\S+", body)]
    first_money = next((i for i, (t, _) in enumerate(toks) if _MONEY.match(t)), None)
    if first_money is None or toks[first_money][1] > 700:
        return [], None, start + 5
    head_txt = text[start:start + toks[first_money][1]]
    if not re.search(r"계약금", head_txt) or not re.search(r"잔금", head_txt):
        return [], None, start + 5          # 계·계약금·잔금 칸이 있는 표만 (검산할 수 있는 표)
    has_rent = bool(re.search(r"월\s?임대료", head_txt))
    # 머리 낱말이 끝나는 자리: 첫 금액 앞에서 거꾸로, 머리 낱말이 아닌 것이 이어지는 동안이 첫 행의 이름
    j = first_money
    while j > 0 and _clean(toks[j - 1][0]) not in _HEAD and not re.search(r"임대보증금|월임대료|계약금|잔금|합계|임대조건|한도액", toks[j - 1][0]):
        j -= 1
    rows, labels, i, bad, end = [], [], j, None, start + toks[first_money][1]
    cur = {"complex": [], "type": None}
    while i < len(toks):
        t, pos = toks[i]
        if _CONV.match(t):                               # 전환 줄: 다음 이름 낱말이 나올 때까지 금액을 건너뛴다
            labels = []                                  # 전환 줄 사이에 낀 설명('계약당시 정기예금 이율에 따름')은 줄 이름이 아니다
            i += 1
            while i < len(toks) and (_MONEY.match(toks[i][0]) or _CONV.match(toks[i][0])):
                i += 1
            continue
        if _MONEY.match(t):
            nums = []
            while i < len(toks) and _MONEY.match(toks[i][0]) and len(nums) < (4 if has_rent else 3):
                nums.append(int(toks[i][0].replace(",", "")))
                i += 1
            if len(nums) < 3 or nums[1] + nums[2] != nums[0] or not (0 < nums[1] < nums[2]) or (has_rent and len(nums) < 4):
                bad = f"임대조건 표의 금액 묶음 {nums[:4]} 이 '계약금 + 잔금 = 보증금' 검산에 맞지 않음"
                break
            lab = [x for x in labels if x not in ("-", "「", "」", "․", "·")]
            labels = []
            cx, ty, gr = [], None, []
            for k, x in enumerate(lab):
                if ty is None and _TYPE.match(x) and (len(x) >= 2):
                    ty = x
                    if k + 1 < len(lab) and re.match(r"^\([A-Za-z](?:[/,][A-Za-z])*\)$", lab[k + 1]):
                        ty += lab[k + 1]
                elif ty is None:
                    cx.append(x)
                elif not (ty.endswith(x) and x.startswith("(")):
                    gr.append(x)
            if ty is None and cur["type"] is not None:     # 주택형 없이 계층만 바뀐 줄
                gr, cx = cx, []
            if cx:
                cur["complex"] = cx
            if ty:
                cur["type"] = ty
            rows.append({"complex_tokens": list(cur["complex"]), "type": cur["type"], "group": re.sub(r"「|」", "", "".join(gr)) or None,
                         "deposit": nums[0] * mul, "rent": nums[3] * (1 if has_rent else 0) if has_rent else 0, "jeonse": not has_rent})
            end = start + (toks[i - 1][1] if i - 1 < len(toks) else pos)
            continue
        if rows and _STOP.match(t):
            break
        if rows and re.search(r"해당자|신청자격|계약금은|임대조건의|본$", t):
            break
        if re.match(r"^-$", t) and i + 2 < len(toks) and re.match(r"^\d{1,2}$", toks[i + 1][0]) and toks[i + 2][0] == "-":   # 쪽 번호 '- 6 -'
            i += 3
            continue
        labels.append(t)
        if len(labels) > 14:
            if rows:
                break
            labels = labels[-14:]
        i += 1
    if bad:
        return [], bad, end
    return rows, None, end


def _complex_name(tokens: list[str], title: str) -> Optional[str]:
    """칸마다 줄이 나뉘어 순서가 뒤섞인 단지 이름('다산 센트럴 파크 단지 6')을 공고 제목의 이름('다산센트럴파크6단지')과 글자가 같을 때만 제목의 이름으로."""
    if not tokens:
        return None
    key = sorted(re.sub(r"[^0-9A-Za-z가-힣]", "", "".join(tokens)))
    for part in re.split(r"[·,ㆍ/]|\s{1,}", re.sub(r"[\(\[][^)\]]*[\)\]]", " ", title or "")) + re.findall(r"[0-9A-Za-z가-힣]+", title or ""):
        p = re.sub(r"[^0-9A-Za-z가-힣]", "", part)
        if p and sorted(p) == key:
            return p
    joined = "".join(tokens)
    return joined if re.fullmatch(r"[가-힣A-Za-z]+\d*[가-힣]*", joined) and not re.search(r"\d", "".join(tokens[:-1])) else None


def parse_gh_rents(text: str, title: str = "") -> tuple[list[dict], Optional[str]]:
    """공고문 글 → (임대조건 행, 못 읽은 이유). 표가 없으면 ([], None). 여러 공고문을 '═══ 이름 ═══' 으로 이은 글은 공고문마다 읽는다."""
    out: list[dict] = []
    parts = re.split(r"^═══ .*? ═══$", text or "", flags=re.M)
    for part in parts:
        pos, got = 0, []
        while True:
            m = re.search(r"임대보증금\s*[\(（]?\s*(?:천원|원)", part[pos:])
            if not m:
                break
            rows, bad, end = _one_table(part, pos + m.start())
            if bad:
                return [], bad
            if rows:
                got = rows
                break                                   # 공고문 하나에 임대조건 표 하나 (뒤의 예시 표는 읽지 않음)
            pos = max(end, pos + m.start() + 5)
        for r in got:
            toks = r.pop("complex_tokens")
            r["complex"] = _complex_name(toks, title)
            r["_cx"] = "".join(toks)
            out.append(r)
    # 같은 단지·주택형·계층이 두 번 나오면(단지 이름을 못 가린 경우 포함) 어느 줄인지 알 수 없다 → 읽지 않음
    seen = set()
    for r in out:
        k = (r["complex"] or "", r["type"] or "", r["group"] or "")
        if k in seen or r["type"] is None:
            return [], f"임대조건 표의 줄 이름을 가리지 못함({r['_cx']} {r['type']} {r['group']})"
        seen.add(k)
    for r in out:
        r.pop("_cx")
    return out, None
