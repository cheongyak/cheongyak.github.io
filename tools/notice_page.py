"""공고문 문구가 몇 쪽에 있는지 읽는다 (쪽 번호를 추정하지 않기 위한 도구, 2026-12-02).

    python -m tools.notice_page evidence/sh/314244.txt "입주시기 (10월-11월중)는 협의가능" "입주 신청 확인금 입금"

수집이 공고문 PDF 를 글로 바꿀 때 쪽 경계를 <폴더>/pages/<이름>.json 에 남긴다(app/notice_pdf.save_pages). 띄어쓰기·줄바꿈은 무시하고 찾는다.
'쪽 경계 없음'이 나오면 그 공고문은 쪽 번호를 말하지 않는다(추정 금지) — 다음 수집이 쪽 경계를 만든 뒤 다시 본다.
"""
import sys
from pathlib import Path

from app.notice_pdf import pages_of


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    txt = Path(argv[0])
    for phrase in argv[1:]:
        got = pages_of(txt, phrase)
        print(f"{'쪽 경계 없음' if got is None else ('문구 없음' if not got else ', '.join(f'{n}쪽' for n in got))}\t{phrase}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
