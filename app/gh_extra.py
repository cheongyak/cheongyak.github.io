"""GH 임대 공고문 보강 데이터 (기능 gh_extra, 2026-11-30 운영자 'GH-65397 확정 데이터를 수동 보강').

GH 는 공고마다 공고문 꼴이 달라 읽기 규칙이 접수 일정·자격 표를 못 읽는 일이 많다. 그런 공고는 세션(Claude)이 공고문 원문(evidence/gh/<글번호>.txt)을
직접 읽고 `evidence/gh/extra/<글번호>.json` 에 보강 데이터를 써 둔다. 수집은 그 파일을 **검사한 뒤에만** 공고에 붙인다 — 판정에는 쓰지 않는다(표시만).

검사 (하나라도 어긋나면 그 줄·그 표는 버리고 기록에 남긴다. 지어낸 값이 화면에 나가지 않게):
 1) 파일의 sha 가 지금 공고문 글의 지문과 같아야 한다 (공고문이 바뀌면 보강을 떼고 다시 읽게 한다)
 2) 줄마다 근거 문장 q 가 공고문에 그대로(띄어쓰기·줄바꿈 무시) 있어야 한다
 3) 값(v)·표 칸의 숫자가 근거 문장 안에 있어야 한다 (연도 2026 은 원문 표기 '26' 도 인정)
 4) 접수 일정은 날짜(yy.mm.dd)가 근거 문장에 있어야 하고 시작 ≤ 끝
 5) 표의 합계(sum)는 칸을 더한 값과 같아야 한다 — 합계는 원문에 없을 수 있어 '청약패스가 더한 값'으로 표시한다

다시 붙이기(네트워크 없이): python -m app.gh_extra  → docs/gh-rental.json 의 공고에 보강을 다시 검사해 붙인다"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "evidence" / "gh" / "extra"
TEXT_DIR = ROOT / "evidence" / "gh"
OUT = ROOT / "docs" / "gh-rental.json"
V = 1

_ns = lambda s: re.sub(r"\s+", "", s or "")
sha = lambda text: hashlib.sha256(_ns(text).encode("utf-8")).hexdigest()[:16]


def _nums(s: str) -> list[str]:
    """값 안의 숫자(두 자리 이상, 쉼표 뗌). 한 자리 숫자는 순위·번호로 흔해 검사하지 않는다"""
    return [x.replace(",", "") for x in re.findall(r"\d[\d,]*\d", s or "")]


def _quotes_ok(qs, flat: str) -> Optional[str]:
    if not isinstance(qs, list) or not qs:
        return "근거 문장 없음"
    for q in qs:
        if not isinstance(q, str) or len(_ns(q)) < 4:
            return "근거 문장이 너무 짧음"
        if _ns(q) not in flat:
            return f"근거 문장이 원문에 없음: {q[:30]}"
    return None


def _nums_ok(values: list[str], qs: list[str]) -> Optional[str]:
    qd = _ns(" ".join(qs)).replace(",", "")
    for v in values:
        for n in _nums(v):
            if n in qd or (re.fullmatch(r"20\d\d", n) and n[2:] in qd):
                continue
            return f"숫자 {n} 이(가) 근거 문장에 없음"
    return None


def check(extra: dict, text: str) -> tuple[Optional[dict], list[str]]:
    """→ (검사를 통과한 보강 데이터 또는 None, 탈락 기록)"""
    flat, drop = _ns(text), []
    if not isinstance(extra, dict) or extra.get("v") != V:
        return None, ["형식 버전이 다름"]
    if extra.get("sha") != sha(text):
        return None, ["공고문 글이 보강을 쓴 때와 다름(sha) — 세션이 공고문을 다시 읽어야 함"]
    out: dict = {"verified_at": extra.get("verified_at"), "verified_from": extra.get("verified_from"), "schedule": [], "sections": []}
    for s in extra.get("schedule") or []:
        a, b, qs = s.get("apply_start"), s.get("apply_end"), s.get("q")
        why = _quotes_ok(qs, flat)
        if not why and not (re.fullmatch(r"\d{4}-\d\d-\d\d", a or "") and re.fullmatch(r"\d{4}-\d\d-\d\d", b or "") and a <= b):
            why = "날짜 꼴·순서"
        if not why:
            qd = _ns(" ".join(qs))
            for d in (a, b):
                if f"{d[2:4]}.{d[5:7]}.{d[8:10]}" not in qd and f"{d[:4]}.{d[5:7]}.{d[8:10]}" not in qd:
                    why = f"날짜 {d} 이(가) 근거 문장에 없음"
        if why:
            drop.append(f"일정 {s.get('label')}: {why}")
            continue
        out["schedule"].append({"label": s.get("label"), "apply_start": a, "apply_end": b, "time": s.get("time"), "q": qs})
    for sc in extra.get("sections") or []:
        rows = []
        for r in sc.get("rows") or []:
            why = _quotes_ok(r.get("q"), flat) or _nums_ok([str(r.get("v") or "")], r["q"])
            if why:
                drop.append(f"{sc.get('title')} · {r.get('k')}: {why}")
                continue
            rows.append({"k": r.get("k"), "v": r.get("v")})
        tb = sc.get("table")
        if tb:
            cells = [str(c) for row in tb.get("rows") or [] for c in row]
            why = _quotes_ok(tb.get("q"), flat) or _nums_ok(cells, tb["q"])
            if not why and tb.get("sum"):
                col = tb["sum"]["col"]
                tot: dict = {}
                for row in tb["rows"]:
                    tot[row[0]] = tot.get(row[0], 0) + int(row[col])
                if tot != tb["sum"].get("groups") or sum(tot.values()) != tb["sum"].get("total"):
                    why = f"합계가 칸을 더한 값과 다름({tot}, {sum(tot.values())})"
            if why:
                drop.append(f"{sc.get('title')} 표: {why}")
                tb = None
            else:
                tb = {"head": tb.get("head"), "rows": tb.get("rows"), "sum": tb.get("sum")}
        if rows or tb:
            out["sections"].append({"id": sc.get("id"), "where": sc.get("where") or "sum", "title": sc.get("title"), "rows": rows, "table": tb, "note": sc.get("note") if (tb or not sc.get("table")) else None})
    if not out["schedule"] and not out["sections"]:
        return None, drop or ["남은 값 없음"]
    return out, drop


def apply(rec: dict, text: Optional[str], extra_dir: Optional[Path] = None) -> list[str]:
    """공고 한 건에 보강을 붙인다(있고, 검사를 통과하면). 접수 일정은 읽기 규칙이 못 읽었거나 읽은 전체 기간이 보강 값과 같을 때 보강 값(순위별 줄)으로 채운다. → 기록 줄"""
    no = str(rec.get("id", ""))[3:]
    p = (extra_dir or DIR) / f"{no}.json"
    rec.pop("extra", None)
    if not p.exists() or not text:
        return []
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:
        return [f"[GH 보강] {rec['id']} 파일을 읽지 못함 {e.__class__.__name__}"]
    ok, drop = check(raw, text)
    lines = [f"[GH 보강·탈락] {rec['id']} {d}" for d in drop]
    if not ok:
        return lines + [f"[GH 보강] {rec['id']} 붙이지 않음"]
    rec["extra"] = {k: v for k, v in ok.items() if k != "schedule"}
    rec["extra"]["times"] = [{"label": s["label"], "time": s["time"]} for s in ok["schedule"] if s.get("time")]
    if ok["schedule"]:
        mine = [(s.get("apply_start"), s.get("apply_end")) for s in rec.get("schedule") or [] if not s.get("extra")]
        if mine and (min(a for a, _ in mine), max(b or a for a, b in mine)) != (min(s["apply_start"] for s in ok["schedule"]), max(s["apply_end"] for s in ok["schedule"])):
            lines.append(f"[GH 보강·다름] {rec['id']} 읽기 규칙의 접수 기간 {mine} 과 보강 값이 달라 읽기 규칙 값을 그대로 둠 — 세션이 원문 확인")
        else:   # 읽기 규칙이 못 읽었거나, 읽은 전체 기간이 보강 값과 같으면 순위별 줄·시간이 있는 보강 값으로 (GH-65397: 순위별 줄 읽기로 같은 12.09~12.11)
            rec["schedule"] = [{"complex": s["label"], "apply_start": s["apply_start"], "apply_end": s["apply_end"], "docs_target": None, "winner": None,
                                "rank1": False, "quote": " / ".join(s["q"]), "extra": True} for s in ok["schedule"]]
            rec["close"] = max(s["apply_end"] for s in ok["schedule"])
    lines.append(f"[GH 보강] {rec['id']} 붙임 — 일정 {len(ok['schedule'])}줄 · 항목 {len(ok['sections'])}개" + (f" · 탈락 {len(drop)}" if drop else ""))
    return lines


def main() -> int:
    d = json.loads(OUT.read_text(encoding="utf-8"))
    for rec in d.get("notices", []):
        tp = TEXT_DIR / f"{str(rec['id'])[3:]}.txt"
        if rec.get("extra") or (DIR / f"{str(rec['id'])[3:]}.json").exists():
            if any(s.get("extra") for s in rec.get("schedule") or []):
                rec["schedule"], rec["close"] = [], None
            print("\n".join(apply(rec, tp.read_text(encoding="utf-8") if tp.exists() else None)) or f"{rec['id']} 보강 없음")
    OUT.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
