// 활동지 예시 그림 만들기: node tools/render_activities.js [slug...] (docs를 localhost:8790에 띄운 상태에서)
const { chromium } = require('playwright'); const fs=require('fs'); const path=require('path');
const SLUGS=['binkan-sutja-chaeugi','choseong-natmal','deohagi-ppaegi-hwaldongji','don-gyesan-hwaldongji','gateun-geulja-chatgi','miro-chatgi','natmal-chatgi-peojeul','oneul-naljja-sseugi','sigye-ilkgi-hwaldongji','sokdam-ttara-sseugi','sutja-itgi','swiun-sudoku'];
const out=path.join(__dirname,'..','src','assets','examples'); fs.mkdirSync(out,{recursive:true});
(async()=>{ const b=await chromium.launch();
 const p=await b.newPage({viewport:{width:2600,height:1400},deviceScaleFactor:1});
 const only=process.argv.slice(2);
 for (const slug of SLUGS) { if(only.length&&!only.includes(slug)) continue;
  await p.goto(`http://localhost:8790/${slug}/`);
  await p.evaluate(()=>localStorage.setItem('hd-common',JSON.stringify({level:1,size:2,pages:1,name:true,center:'',answer:true})));
  await p.reload(); await p.waitForTimeout(700);
  await p.emulateMedia({media:'print'}); await p.waitForTimeout(200);
  await p.locator('.hd-paper').first().screenshot({path:path.join(out,'hd-'+slug+'.jpg'),type:'jpeg',quality:75});
  await p.emulateMedia({media:'screen'}); console.log(slug); }
 await b.close(); })();
