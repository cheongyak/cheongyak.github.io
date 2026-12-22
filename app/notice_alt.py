"""PDF 글로 못 읽는 공고문을 읽는 다른 길 (2026-12-22 운영자: '공고문이 PDF 가 아니면(HWP·HWPX·이미지) 그 형식도 텍스트를 뽑거나, 못 뽑으면 실패 사유를 남겨 줘').

- hwp_to_text : 옛 한글 .hwp(HWP 5.0 바이너리) → 글. 글자를 그대로 꺼내므로 PDF 글과 같은 신뢰도 — 읽기 규칙에 넣어도 된다.
  (GH-65449 장기전세 — 공고문 4개가 모두 .hwp, .hwpx 는 app/hwpx_text.py)
- ocr_pdf     : 글자가 없는 그림 PDF → 글자 인식(OCR). **숫자·글자가 틀릴 수 있다** — 판정·읽기 규칙에 넣지 않고 참고용 글로만 따로 저장한다
  (evidence/<기관>/ocr/<번호>.txt, 맨 위에 '글자 인식본' 표시). (SH-314821 동작구 신혼부부 맞춤형 — 공고문 PDF 가 그림, 26자)

둘 다 (글 또는 None, 기록용 문장)을 돌려준다. 못 읽으면 추측하지 않고 이유를 적는다.

HWP 5.0: 파일은 MS 복합 문서(CFB). 'FileHeader' 스트림 36번째 바이트부터 속성(비트0 압축, 비트1 암호, 비트2 배포용)이 있고, 본문은 'BodyText/Section0, 1, …'.
각 구역은 (압축이면 raw deflate 를 풀고) 레코드의 나열 — 머리 4바이트 = 태그(10비트)·단계(10비트)·크기(12비트, 0xFFF 면 다음 4바이트가 크기).
태그 67(HWPTAG_PARA_TEXT)이 문단 글자(UTF-16LE). 32 미만 글자는 제어 문자: 0·10·13·24~31 은 한 글자 자리, 나머지는 여덟 글자 자리를 차지한다(표·그림 자리 등).
(한글과컴퓨터 '한글 문서 파일 형식 5.0' 공개 문서의 구조를 따름)"""
from __future__ import annotations

import io
import struct
import zlib
from typing import Optional

MAX_BYTES = 40_000_000
OCR_HEAD = "※ 글자 인식본(OCR) — 공고문이 그림 파일이라 기계가 글자를 읽은 것이에요. 숫자·글자가 틀릴 수 있으니 반드시 공고문 원본과 대조하세요.\n"
_FREE, _END = 0xFFFFFFFF, 0xFFFFFFFE


class _Cfb:
    """MS 복합 문서(Compound File Binary) 읽기 — 필요한 만큼만: 스트림을 이름 경로로 꺼낸다."""

    def __init__(self, data: bytes):
        if data[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
            raise ValueError("복합 문서 아님")
        self.d = data
        self.ss = 1 << struct.unpack_from("<H", data, 30)[0]
        self.mss = 1 << struct.unpack_from("<H", data, 32)[0]
        n_fat, dir_start = struct.unpack_from("<I", data, 44)[0], struct.unpack_from("<I", data, 48)[0]
        self.cutoff, mini_start, _n_mini, difat_start, n_difat = struct.unpack_from("<IIIII", data, 56)
        difat = [x for x in struct.unpack_from("<109I", data, 76) if x < _END]
        s, guard = difat_start, 0
        while s < _END and guard < n_difat + 2:      # 109개를 넘는 FAT 구역 목록
            blk = struct.unpack_from(f"<{self.ss // 4}I", data, self._off(s))
            difat += [x for x in blk[:-1] if x < _END]
            s, guard = blk[-1], guard + 1
        self.fat: list[int] = []
        for f in difat[:n_fat]:
            self.fat += struct.unpack_from(f"<{self.ss // 4}I", data, self._off(f))
        raw = self._chain(dir_start)
        self.ent = []
        for i in range(0, len(raw) - 127, 128):
            nlen, typ = struct.unpack_from("<HB", raw, i + 64)
            name = raw[i:i + max(0, nlen - 2)].decode("utf-16-le", "replace") if nlen >= 2 else ""
            left, right, child = struct.unpack_from("<III", raw, i + 68)
            start, size = struct.unpack_from("<IQ", raw, i + 116)
            self.ent.append({"name": name, "type": typ, "l": left, "r": right, "c": child, "start": start, "size": size & 0xFFFFFFFF if self.ss == 512 else size})
        self.mini = self._chain(self.ent[0]["start"])[: self.ent[0]["size"]] if self.ent else b""
        mf = self._chain(mini_start) if mini_start < _END else b""
        self.minifat = list(struct.unpack_from(f"<{len(mf) // 4}I", mf)) if mf else []
        self.paths: dict[str, dict] = {}
        self._walk(self.ent[0]["c"], "", 0)

    def _off(self, sector: int) -> int:
        return (sector + 1) * self.ss

    def _chain(self, s: int) -> bytes:
        out, seen = [], 0
        while s < _END and s < len(self.fat) and seen <= len(self.fat):
            out.append(self.d[self._off(s): self._off(s) + self.ss])
            s, seen = self.fat[s], seen + 1
        return b"".join(out)

    def _walk(self, i: int, prefix: str, depth: int) -> None:
        if i >= len(self.ent) or depth > 2000:
            return
        stack, seen = [i], set()
        while stack:
            j = stack.pop()
            if j >= len(self.ent) or j in seen:
                continue
            seen.add(j)
            e = self.ent[j]
            self.paths[prefix + e["name"]] = e
            if e["type"] == 1 and e["c"] < len(self.ent):      # 저장소(폴더)
                self._walk(e["c"], prefix + e["name"] + "/", depth + 1)
            stack += [e["l"], e["r"]]

    def read(self, path: str) -> Optional[bytes]:
        e = self.paths.get(path)
        if not e or e["type"] != 2:
            return None
        if e["size"] < self.cutoff:                    # 작은 스트림은 뿌리 항목의 '작은 스트림' 안에 있다
            out, s, seen = [], e["start"], 0
            while s < _END and s < len(self.minifat) and seen <= len(self.minifat):
                out.append(self.mini[s * self.mss: (s + 1) * self.mss])
                s, seen = self.minifat[s], seen + 1
            return b"".join(out)[: e["size"]]
        return self._chain(e["start"])[: e["size"]]


_ONE = {0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31}      # 한 글자 자리를 차지하는 제어 문자


def _para_text(b: bytes) -> str:
    out, i, n = [], 0, len(b) // 2
    u = struct.unpack_from(f"<{n}H", b)
    while i < n:
        c = u[i]
        if c >= 32:
            out.append(chr(c))
            i += 1
        elif c in _ONE:
            out.append("\n" if c == 10 else " " if c in (30, 31) else "-" if c == 24 else "")
            i += 1
        else:                                          # 표·그림·쪽 번호 자리 등: 여덟 글자 자리
            if c == 9:
                out.append(" ")
            i += 8
    return "".join(out)


def _section_text(sec: bytes) -> str:
    lines, i, n = [], 0, len(sec)
    while i + 4 <= n:
        h = struct.unpack_from("<I", sec, i)[0]
        tag, size = h & 0x3FF, (h >> 20) & 0xFFF
        i += 4
        if size == 0xFFF:
            if i + 4 > n:
                break
            size = struct.unpack_from("<I", sec, i)[0]
            i += 4
        if tag == 67:
            s = " ".join(_para_text(sec[i:i + size]).split(" ")).strip()
            if s:
                lines.append(s)
        i += size
    return "\n".join(lines)


def _dist_plain(raw: bytes) -> bytes:
    """배포용 문서 구역 풀기 (2026-12-23 운영자 '1234전부진행' — ② 배포용 HWP 를 풀어 읽기. GH-65449 장기전세 공고문 4개).
    구역 맨 앞 레코드(태그 28, 256바이트)가 열쇠 자료: 앞 4바이트가 씨앗, 나머지는 MSVC rand() 로 만든 값과 XOR 되어 있다.
    푼 자료의 4 + (씨앗 & 15) 자리부터 16바이트가 AES-128(ECB) 열쇠이고, 레코드 뒤 나머지가 암호문이다 (공개된 hwp 읽기 도구들과 같은 방식)."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    h = struct.unpack_from("<I", raw, 0)[0]
    if (h & 0x3FF) != 28 or ((h >> 20) & 0xFFF) != 256 or len(raw) < 260:
        raise ValueError("배포용 열쇠 자료 없음")
    d = bytearray(raw[4:260])
    seed = struct.unpack_from("<I", d, 0)[0]
    st = seed

    def rnd() -> int:
        nonlocal st
        st = (st * 214013 + 2531011) & 0xFFFFFFFF
        return (st >> 16) & 0x7FFF
    n = key = 0
    for i in range(256):
        if n == 0:
            key = rnd() & 0xFF
            n = (rnd() & 0xF) + 1
        if i >= 4:
            d[i] ^= key
        n -= 1
    off = 4 + (seed & 0xF)
    body = raw[260:]
    body = body[: len(body) // 16 * 16]
    dec = Cipher(algorithms.AES(bytes(d[off:off + 16])), modes.ECB()).decryptor()
    return dec.update(body) + dec.finalize()


def hwp_to_text(data: bytes, allow_dist: bool = True) -> tuple[Optional[str], str]:
    """옛 .hwp(HWP 5.0) 바이트 → (글, 기록용 문장). 글자가 500자 미만이면 못 읽은 것으로 본다(PDF·HWPX 와 같은 기준).
    배포용 문서는 allow_dist(기능 hwp_dist) 일 때만 풀어 읽는다."""
    if not data:
        return None, "HWP 빈 파일"
    if data[:2] == b"PK":
        return None, "HWP 아님(HWPX — hwpx_text 로 읽을 것)"
    if len(data) > MAX_BYTES:
        return None, f"HWP 너무 큼({len(data)}바이트)"
    try:
        cfb = _Cfb(data)
        head = cfb.read("FileHeader") or b""
        if not head.startswith(b"HWP Document File"):
            return None, "HWP 5.0 아님(FileHeader 없음 — 한글 97 이전 형식일 수 있음)"
        flags = struct.unpack_from("<I", head, 36)[0]
        if flags & 2:
            return None, "암호가 걸린 HWP"
        dist = bool(flags & 4)       # 배포용 문서: 본문이 ViewText/Section* 에 암호화되어 있다
        if dist and not allow_dist:
            return None, "배포용 HWP(본문이 암호화되어 있음)"
        base = "ViewText/Section" if dist else "BodyText/Section"
        secs = sorted((p for p in cfb.paths if p.startswith(base)), key=lambda p: int(p[len(base):] or 0))
        if not secs:
            return None, f"HWP 본문({base}*) 없음"
        parts = []
        for p in secs:
            raw = cfb.read(p) or b""
            if dist:
                raw = _dist_plain(raw)
            parts.append(_section_text(zlib.decompressobj(-15).decompress(raw) if flags & 1 else raw))
        t = "\n".join(x for x in parts if x)
    except Exception as e:
        return None, f"HWP 해석 실패 {e.__class__.__name__}"
    if len(t) < 500:
        return None, f"글자를 못 읽는 HWP({len(t)}자)"
    return t, f"HWP 읽음 {len(t)}자" + ("(배포용 문서)" if dist else "")


def ocr_pdf(data: bytes, max_pages: int = 40, lang: str = "kor+eng") -> tuple[Optional[str], str]:
    """그림 PDF → 글자 인식본 (참고용). tesseract(한글 자료 포함)가 없으면 None 과 이유. 쪽마다 '— N쪽 —' 줄을 넣는다."""
    import shutil
    import subprocess
    if not data or data[:4] != b"%PDF":
        return None, "PDF 아님"
    exe = shutil.which("tesseract")
    if not exe:
        return None, "글자 인식 도구(tesseract) 없음"
    try:
        langs = subprocess.run([exe, "--list-langs"], capture_output=True, text=True, timeout=30).stdout.split()
        if "kor" not in langs:
            return None, "글자 인식 한글 자료(kor) 없음"
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(data)
        pages, total = [], len(doc)
        for i in range(min(total, max_pages)):
            img = doc[i].render(scale=2.5).to_pil().convert("L")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            r = subprocess.run([exe, "stdin", "stdout", "-l", lang, "--psm", "6"], input=buf.getvalue(), capture_output=True, timeout=180)
            pages.append(f"— {i + 1}쪽 —\n" + r.stdout.decode("utf-8", "replace").strip())
    except Exception as e:
        return None, f"글자 인식 실패 {e.__class__.__name__}"
    body = "\n\n".join(pages)
    n = sum(1 for ch in body if "가" <= ch <= "힣")
    if n < 200:
        return None, f"글자 인식 결과가 거의 없음(한글 {n}자)"
    more = f", {total}쪽 중 앞 {max_pages}쪽만" if total > max_pages else ""
    return OCR_HEAD + body, f"그림 PDF 글자 인식 {len(body)}자({min(total, max_pages)}쪽{more}) — 참고용, 판정에 안 씀"


_WD = "월화수목금토일"


def ocr_period(ocr_text: str) -> Optional[dict]:
    """글자 인식본에서 신청(접수)기간 한 줄 — 화면에 '글자 인식 · 확인 필요'로만 보인다 (기능 ocr_period, 2026-12-23 운영자 '1234전부진행' ③).
    틀린 숫자를 싣지 않으려고 세 가지를 모두 지킬 때만 돌려준다: ① '신청기간 : 2026. 12. 21.(월) ~ 2027. 1. 4.(월)' 꼴로 요일까지 읽힘
    ② 두 날짜 모두 달력의 요일과 맞음(숫자가 틀리면 요일이 어긋난다) ③ 인식본 안에서 읽힌 기간이 한 가지뿐. 아니면 None (추측하지 않음).
    {'start','end','quote'} — 판정·접수 상태 계산에는 쓰지 않는다."""
    import re
    from datetime import date
    pat = r"(?:신청|접수)\s?기간\s?[:：]\s?(20\d\d)\.\s?(\d{1,2})\.\s?(\d{1,2})\.?\s?\(([월화수목금토일])\)\s?~\s?(20\d\d)\.\s?(\d{1,2})\.\s?(\d{1,2})\.?\s?\(([월화수목금토일])\)"
    found = {}
    for m in re.finditer(pat, ocr_text or ""):
        try:
            a, b = date(int(m[1]), int(m[2]), int(m[3])), date(int(m[5]), int(m[6]), int(m[7]))
        except ValueError:
            continue
        if _WD[a.weekday()] != m[4] or _WD[b.weekday()] != m[8] or not (a <= b) or (b - a).days > 120:
            continue
        found.setdefault((a.isoformat(), b.isoformat()), m.group(0))
    if len(found) != 1:
        return None
    (a, b), q = next(iter(found.items()))
    return {"start": a, "end": b, "quote": q}
