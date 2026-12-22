// 기능 notice_alt 화면 검사 (2026-12-22): 공고문 글을 못 얻은 GH·SH 공고(notice_miss)에 '공고문 미수집' 상자와 목록 배지가 보이는지,
// 게시글 본문이 HTML 로 들어가지 않는지, 접수일·보증금 숫자를 만들어 보여 주지 않는지, 스위치를 끄면 예전 그대로인지 본다.
// docs/gh-rental.json 의 GH 공고 하나를 '첨부 없음 + 게시글 본문'으로 바꿔 넣는다.
// 사용: NODE_PATH=$(npm root -g) node tools/qa/notice_miss_screen.cjs [스크린샷 저장 경로]
const { chromium } = require('playwright');
const { readFileSync, existsSync } = require('node:fs');
const { join, extname } = require('node:path');
const DOCS = join(__dirname, '../../docs');
const BODY = '시험 단지 <b>입주자</b> 모집을 진행하오니, 자세한 사항은 GH주택청약센터(https://apply.gh.or.kr/)를 참고하시기 바랍니다.';
const KST = new Date(Date.now() + 9 * 3600e3).toISOString().slice(0, 10);
async function run(b, sw, shot) {
  const page = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errs = []; page.on('pageerror', e => errs.push(e.message));
  await page.route('**/*', r => { const u = new URL(r.request().url()); if (u.hostname !== 'qa.local') return r.abort();
    const f = join(DOCS, u.pathname === '/' ? 'index.html' : decodeURIComponent(u.pathname.slice(1))); if (!existsSync(f)) return r.fulfill({ status: 404, body: '' });
    let body = readFileSync(f);
    if (u.pathname === '/config.json') { const c = JSON.parse(body); c.features = Object.assign({}, c.features, { lh_rental: true, gh_rental: true, notice_alt: sw }); body = JSON.stringify(c); }
    if (u.pathname === '/gh-rental.json') { const d = JSON.parse(body); const N = d.notices[0]; Object.assign(N, { _probe: true, posted: KST, close: null, schedule: [], units: [], rents: [], complexes: [], files: [], notice_pdf: null, notice_text: null, terms: null, judge_type: false,
      notice_miss: "첨부 파일 없음 — 게시글 본문: '…'", body: BODY }); delete N.gh; body = JSON.stringify(d); }
    r.fulfill({ status: 200, body, contentType: { '.html': 'text/html', '.json': 'application/json' }[extname(f)] || 'application/octet-stream' }); });
  await page.goto('http://qa.local/', { waitUntil: 'networkidle' });
  await page.evaluate(() => new Promise(res => { loadRental(); const t = setInterval(() => { if (RENTAL && RENTAL.notices.some(x => x._probe)) { clearInterval(t); res(); } }, 50); setTimeout(res, 2500); }));
  const out = await page.evaluate(() => {
    const N = RENTAL.notices.find(x => x._probe); if (!N) return { id: null };
    S.rid = N.id; let html = ''; try { html = vRDetail(); } catch (e) { html = 'ERR ' + e.message; }
    const box = (html.match(/<div class="note warn" id="rsec-miss">[\s\S]*?<\/div><\/div>/) || [''])[0];
    return { id: N.id, badge: rDday(N)[0], box, html, err: html.startsWith('ERR') ? html : '' };
  });
  if (shot && out.id) { await page.evaluate(h => { document.body.innerHTML = '<main style="padding:12px;display:flex;flex-direction:column;gap:12px">' + h + '</main>'; }, out.html); await page.screenshot({ path: shot, fullPage: true }); }
  await page.close();
  return Object.assign(out, { errs });
}
(async () => {
  const b = await chromium.launch({ executablePath: existsSync('/opt/pw-browsers/chromium') ? '/opt/pw-browsers/chromium' : undefined });
  const on = await run(b, true, process.argv[2]), off = await run(b, false);
  const fails = [];
  if (!on.id) fails.push('GH 공고를 화면에서 찾지 못함');
  else {
    if (on.err || off.err) fails.push('상세 화면 오류 ' + on.err + off.err);
    if (on.badge !== '공고문 미수집') fails.push('목록 배지가 공고문 미수집이 아님: ' + on.badge);
    if (!on.box.includes('<b style="font-size:14px">공고문 미수집</b>') || !on.box.includes('게시글에 공고문 파일이 첨부되어 있지 않아요')) fails.push('공고문 미수집 상자·사유가 없음');
    if (!on.box.includes('짐작한 숫자는 보여 드리지 않아요') || !on.box.includes('출처: GH')) fails.push('안내 문장·출처가 없음');
    if (!on.box.includes('&lt;b&gt;입주자&lt;/b&gt;') || on.box.includes('<b>입주자</b>')) fails.push('게시글 본문이 그대로(HTML 로) 들어감');
    if (!on.box.includes('href="https://apply.gh.or.kr/"')) fails.push('게시글이 안내한 곳 링크가 없음');
    if (/보증금 [\d,]+원|\d{2}\.\d{2}~\d{2}\.\d{2}/.test(on.html)) fails.push('공고문이 없는데 보증금·접수일 숫자가 보임');
    if (off.box || off.badge !== '일정 공고문 확인') fails.push('스위치를 껐는데 공고문 미수집이 보임: ' + off.badge);
  }
  const why = await (async () => { const page = await b.newPage(); await page.route('**/*', r => { const u = new URL(r.request().url()); if (u.hostname !== 'qa.local') return r.abort(); const f = join(DOCS, u.pathname === '/' ? 'index.html' : decodeURIComponent(u.pathname.slice(1))); return existsSync(f) ? r.fulfill({ status: 200, body: readFileSync(f), contentType: { '.html': 'text/html', '.json': 'application/json' }[extname(f)] || 'application/octet-stream' }) : r.fulfill({ status: 404, body: '' }); });
    await page.goto('http://qa.local/', { waitUntil: 'networkidle' }); await page.evaluate(() => new Promise(res => { loadRental(); setTimeout(res, 1500); }));
    const o = await page.evaluate(() => { const N = Object.assign({}, RENTAL.notices.find(x => x.org === 'GH' || x.org === 'SH'), { schedule: [], rents: [], units: [] }); const one = m => { N.notice_miss = m; S.rid = N.id; const i = RENTAL.notices.findIndex(x => x.id === N.id); const keep = RENTAL.notices[i]; RENTAL.notices[i] = N; const h = vRDetail(); RENTAL.notices[i] = keep; return h; };
      const hwp = one('공고문 PDF 없음 · 배포용 HWP(본문이 암호화되어 있음)'); const img = one('글자를 못 읽는 PDF(26자) · 그림 PDF 글자 인식 36403자'); N.ocr_period = { start: '2026-12-21', end: '2027-01-04', quote: '신청기간 : 2026. 12. 21.(월) ~ 2027. 1. 4.(월)' }; return { hwp, img, per: one('글자를 못 읽는 PDF(26자) · 그림 PDF 글자 인식 36403자') }; }); await page.close(); return o; })();
  if (!why.hwp.includes('배포용 한글(HWP) 파일이라 글을 꺼낼 수 없어요')) fails.push('배포용 HWP 사유 문장이 없음');
  if (!why.img.includes('공고문이 글자가 아닌 그림(스캔) 파일이에요')) fails.push('그림 PDF 사유 문장이 없음');
  if (!why.per.includes('<b>신청기간(글자 인식 · 확인 필요)</b>: 2026.12.21 ~ 2027.01.04') || !why.per.includes('공고문 원본에서 꼭 확인하세요') || why.img.includes('글자 인식 · 확인 필요')) fails.push('글자 인식 신청기간 표시(기능 ocr_period)가 맞지 않음');
  for (const e of on.errs.concat(off.errs)) fails.push('화면 오류: ' + e);
  await b.close();
  console.log(fails.length ? '[공고문 미수집 화면·실패]\n' + fails.join('\n') : `[공고문 미수집 화면] 통과 — 배지 '${on.badge}', 상자 ${on.box.length}자, 스위치 끔 배지 '${off.badge}'`);
  process.exit(fails.length ? 1 : 0);
})();
