// 작성 예시 그림 만들기: node tools/render_examples.js (docs를 localhost:8790에 띄운 상태에서)
// tools/examples.json 의 state를 양식에 넣고 A4 미리보기를 src/assets/examples/<slug>.jpg 로 저장한다.
const { chromium } = require('playwright');
const fs = require('fs'); const path = require('path');
const ex = JSON.parse(fs.readFileSync(path.join(__dirname, 'examples.json'), 'utf8'));
const out = path.join(__dirname, '..', 'src', 'assets', 'examples');
fs.mkdirSync(out, { recursive: true });
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage({ viewport: { width: 2600, height: 1400 }, deviceScaleFactor: 1 });
  const only = process.argv.slice(2);
  for (const [slug, e] of Object.entries(ex)) {
    if (only.length && !only.includes(slug)) continue;
    await p.goto(`http://localhost:8790/${slug}/`);
    await p.evaluate(([k, s]) => localStorage.setItem(k, JSON.stringify(s)), ['formdict:' + slug, e.state]);
    await p.reload(); await p.waitForTimeout(700);
    await p.emulateMedia({ media: 'print' }); await p.waitForTimeout(200);
    await p.locator('#paper').screenshot({ path: path.join(out, slug + '.jpg'), type: 'jpeg', quality: 78 });
    await p.emulateMedia({ media: 'screen' });
    console.log(slug);
  }
  await b.close();
})();
