"""교차 규칙 DUTY-001 이 app/validate.py 와 같은 범위로 토지임대부를 빼는지 (2026-12-10 밤 자동 개선).

PR #88(2026-11-05) 뒤 validate.py 는 '토지임대부 + 공고문에서 읽은 실거주 의무'를 경고에서 뺐지만
tools/qa/cross_rule.cjs 의 DUTY-001 은 그대로라 판정 사례 고정 공고 2026000434(제주 삼도이동 토지임대부,
원문 '거주의무 최초 입주가능일 5년 「주택법」제57조의2')로 매일 MEDIUM 충돌 1~4건을 냈다.
브라우저 없이 확인하려고 cross_rule.cjs 의 DUTY-001 두 줄만 꺼내 node 로 돌린다.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = (ROOT / "tools/qa/cross_rule.cjs").read_text(encoding="utf-8")


def _duty001_lines():
    lines = SRC.splitlines()
    i = next(n for n, s in enumerate(lines) if "v('DUTY-001'" in s)
    pre = [s for s in lines[max(0, i - 3):i] if s.strip().startswith("const dutyLandLease")]
    return pre + [lines[i]]


def _flags(listings):
    body = "\n".join(_duty001_lines())
    js = ("const out = [];\nfor (const L of " + json.dumps(listings, ensure_ascii=False) + ") {\n"
          "  const hits = []; const v = (id) => hits.push(id);\n" + body + "\n  out.push(hits.length > 0);\n}\n"
          "console.log(JSON.stringify(out));")
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def _listing(**kw):
    base = {"residenceDuty": 5, "capital": False, "priceCap": True, "name": "삼도이동 1지구 토지임대부 공공분양주택",
            "fromNotice": ["분양가상한제", "실거주 의무", "전매 제한"]}
    base.update(kw)
    return base


@pytest.mark.skipif(shutil.which("node") is None, reason="node 없음")
def test_duty001_landlease_from_notice_not_flagged():
    # 2026000434 고정 공고 꼴: 비수도권 토지임대부, 거주의무 5년을 공고문에서 읽음 → 충돌 아님
    assert _flags([_listing()]) == [False]


@pytest.mark.skipif(shutil.which("node") is None, reason="node 없음")
def test_duty001_still_flags_outside_exception():
    cases = [
        _listing(name="삼도이동 1지구 공공분양주택"),                 # 토지임대부가 아님 → 그대로 충돌
        _listing(fromNotice=["분양가상한제", "전매 제한"]),            # 거주의무를 공고문에서 읽지 않음(추정) → 그대로 충돌
        _listing(capital=True, priceCap=True),                       # 수도권 상한제 → 원래 충돌 아님
        _listing(residenceDuty=0),                                   # 거주의무 없음 → 충돌 아님
        _listing(fromNotice=None, name=None),                        # 칸이 비어도 오류 없이 충돌
    ]
    assert _flags(cases) == [True, True, False, False, True]


def test_duty001_same_scope_as_validate():
    v = (ROOT / "app/validate.py").read_text(encoding="utf-8")
    assert re.search(r'"실거주 의무" in \(L\.from_notice or \[\]\) and "토지임대부" in \(L\.name or ""\)', v)
    assert "includes('실거주 의무')" in SRC and "/토지임대부/.test(L.name" in SRC
