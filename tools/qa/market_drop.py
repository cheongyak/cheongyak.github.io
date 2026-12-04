"""시세 급감 검사 되짚기 (기능 market_drop_check, 2026-12-02).

수집 결과(docs/listings.json)의 git 기록을 차례로 꺼내, 바로 앞 실행과 비교해 app.pipeline.market_drop_check 가
몇 번째 실행에서 [경고·시세 급감] 을 냈을지 보여 준다. 기준(MARKET_DROP_MIN·RATIO)을 바꾸기 전에 거짓 경보가 없는지 본다.

  git fetch --shallow-since=2026-11-01 origin main      # 작업 환경 클론이 얕으면 먼저 기록을 받는다
  python -m tools.qa.market_drop [--since 2026-11-01] [--rev origin/main]

2026-12-02 결과(11-03~12-02, 60번 비교): 걸린 실행은 11-28 07:30(241/241) 하나, 평소 사라짐 0~4건.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from app.pipeline import market_drop_check


def history(rev: str, since: str | None, path: str = "docs/listings.json") -> list[tuple[str, str]]:
    cmd = ["git", "log", "--reverse", "--format=%h %ad", "--date=format:%Y-%m-%d_%H:%M", rev]
    if since:
        cmd.append(f"--since={since}")
    out = subprocess.check_output(cmd + ["--", path], text=True)
    return [tuple(x.split(" ", 1)) for x in out.splitlines() if x.strip()]


def run(rev: str = "origin/main", since: str | None = None) -> list[dict]:
    rows, prev = [], None
    for h, d in history(rev, since):
        try:
            cur = json.loads(subprocess.check_output(["git", "show", f"{h}:docs/listings.json"]))
        except Exception:
            continue
        if prev is not None:
            log: list[str] = []
            lost = market_drop_check(cur, prev, log)
            rows.append({"commit": h, "at": d, "lost": lost, "warn": log[0] if log else ""})
        prev = cur
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rev", default="origin/main")
    ap.add_argument("--since")
    a = ap.parse_args(argv)
    rows = run(a.rev, a.since)
    for r in rows:
        print(f"{r['at']} {r['commit']} 사라짐 {r['lost']:>3}" + ("  ← 경고" if r["warn"] else ""))
    hit = [r for r in rows if r["warn"]]
    print(f"[시세 급감 되짚기] 실행 {len(rows)}번 비교 · 경고 {len(hit)}번" + (f" ({', '.join(r['at'] for r in hit)})" if hit else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
