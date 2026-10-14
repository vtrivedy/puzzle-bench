/* Browser integration checks against an exported replay. No frontend build tool required. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const {chromium} = require('playwright');
const root = path.resolve(process.argv[2]);
const data = JSON.parse(fs.readFileSync(path.join(root,'replay.json'),'utf8'));
const failures = [];
const server = http.createServer((req,res) => {
  const relative = decodeURIComponent(new URL(req.url,'http://localhost').pathname).slice(1) || 'index.html';
  const file = path.resolve(root,relative);
  if (!file.startsWith(root+path.sep)) { res.writeHead(403).end(); return; }
  const mime = {'.js':'text/javascript','.css':'text/css','.html':'text/html','.json':'application/json','.png':'image/png','.jpg':'image/jpeg','.mp4':'video/mp4'}[path.extname(file)] || 'application/octet-stream';
  try {
    const bytes = fs.readFileSync(file);
    const range = req.headers.range?.match(/^bytes=(\d+)-(\d*)$/);
    if (range) { const start=Number(range[1]),end=range[2]?Number(range[2]):bytes.length-1; res.writeHead(206,{'Content-Type':mime,'Accept-Ranges':'bytes','Content-Range':`bytes ${start}-${end}/${bytes.length}`,'Content-Length':end-start+1}); res.end(bytes.subarray(start,end+1)); }
    else { res.writeHead(200,{'Content-Type':mime,'Content-Length':bytes.length,'Accept-Ranges':'bytes'}); res.end(bytes); }
  } catch { res.writeHead(404).end(); }
});
(async () => {
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const browser = await chromium.launch({headless:true, ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH} : {})});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    page.on('pageerror',error => failures.push(String(error)));
    page.on('console',msg => { if(msg.type()==='error') failures.push(msg.text()); });
    const url = `http://127.0.0.1:${server.address().port}/`;
    const inspection = data.timeline.find(row => row.observations?.length >= 16);
    assert(inspection,'Fixture must contain a batch inspection');
    await page.goto(url+'#'+inspection.id);
    await page.waitForSelector('.observation img');
    assert.equal(await page.locator('#observations .observation').count(),Math.min(16,inspection.observations.length));
    if (inspection.observations.length > 16) {
      await page.locator('#speed').selectOption('4');
      await page.locator('#play').click();
      await page.waitForFunction(()=>document.querySelector('#gallery-index').textContent.startsWith('17–'));
      await page.locator('#play').click();
      await page.locator('#speed').selectOption('1');
      await page.locator('#gallery-prev').click();
      const observed = [];
      do {
        observed.push(...await page.locator('#observations img').evaluateAll(images=>images.map(image=>image.getAttribute('src'))));
        if(await page.locator('#gallery-next').isDisabled()) break;
        await page.locator('#gallery-next').click();
      } while(true);
      assert.deepEqual(observed,inspection.observations.map(image=>image.path));
      while(!(await page.locator('#gallery-prev').isDisabled())) await page.locator('#gallery-prev').click();
    }
    assert.equal(await page.locator('#event-title').textContent(),inspection.title);
    await page.locator('#observations .observation').nth(0).click();
    assert(await page.locator('#image-dialog').evaluate(el => el.open));
    await page.locator('#image-original').click();
    assert.equal(await page.locator('#large-image').evaluate(el => Math.round(el.getBoundingClientRect().width)),inspection.observations[0].size[0]);
    await page.locator('#image-next').click();
    assert.equal(await page.locator('#image-title').textContent(),inspection.observations[1].label);
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('#image-dialog').evaluate(el=>el.open),false);
    await page.locator('#search').fill('does-not-exist-in-this-run');
    assert(await page.locator('#empty-timeline').isVisible());
    await page.locator('#search').fill('');
    await page.locator('#filter').selectOption('inspection');
    assert.equal(await page.locator('#timeline li:not([hidden])').count(),data.timeline.filter(r=>r.kind==='inspection').length);
    await page.locator('#filter').selectOption('all');
    const edit = data.timeline.find(row => row.changes.length);
    assert(edit,'Fixture must contain a valid atomic edit');
    await page.goto(url+'#'+edit.id);
    await page.waitForFunction(()=>document.querySelector('#board').complete);
    const after = await page.locator('#board').getAttribute('src');
    assert((await page.locator('#board-overlay rect').count())>0);
    await page.locator('#compare').click();
    assert.notEqual(await page.locator('#board').getAttribute('src'),after);
    await page.locator('#compare').click();
    assert.equal(await page.locator('#board').getAttribute('src'),after);
    await page.locator('[data-panel="transcript"]').click();
    assert(await page.locator('#transcript-list').innerText());
    await page.locator('#coverage-button').click();
    assert(await page.locator('#evidence').isVisible());
    await page.locator('[data-panel="outcome"]').click();
    assert(await page.locator('#outcome-title').innerText());
    await page.locator('[data-panel="activity"]').click();
    if(data.video) {
      await page.locator('#film-view').click();
      await page.waitForFunction(()=>document.querySelector('#video-player').readyState>=1);
      const last=data.presentation.rows.at(-1);
      await page.locator('#video-player').evaluate((el,time)=>{el.currentTime=time;},last[data.presentation.clock][0]/data.presentation.fps+.05);
      await page.waitForFunction(expected=>document.querySelector('#event-title').textContent===expected,data.timeline.at(-1).title);
      await page.locator('#interactive-view').click();
    }
    await page.goto(url+'#'+inspection.id);
    for(const width of [320,375,414,542,768,1440]) {
      await page.setViewportSize({width,height:1000});
      await page.waitForFunction(()=>document.querySelector('#board').complete);
      const metrics = await page.evaluate(()=>({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,broken:[...document.querySelectorAll('#observations img')].filter(i=>i.complete&&!i.naturalWidth).length}));
      assert(metrics.scroll<=metrics.width,`Horizontal overflow at ${width}: ${JSON.stringify(metrics)}`);
      assert.equal(metrics.broken,0);
      await page.screenshot({path:path.join(root,`qa-${width}.png`),fullPage:true});
    }
    await page.setViewportSize({width:1440,height:1000});
    await page.locator('body').click({position:{x:800,y:60}});
    const previous=await page.locator('#event-index').textContent();
    await page.keyboard.press('ArrowRight');
    assert.notEqual(await page.locator('#event-index').textContent(),previous);
    // Color pairs used in the token system satisfy WCAG body/focus contrast.
    const colors=await page.evaluate(()=>{const el=document.createElement('canvas');el.width=el.height=1;const c=el.getContext('2d');return Object.fromEntries(['paper','panel','hover','ink','muted','accent','accent-ink','focus','error','success'].map(k=>{c.fillStyle=getComputedStyle(document.body).getPropertyValue('--color-'+k);c.fillRect(0,0,1,1);return [k,[...c.getImageData(0,0,1,1).data].slice(0,3)];}));});
    const lum=c=>c.map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
    const ratio=(a,b)=>(Math.max(lum(colors[a]),lum(colors[b]))+.05)/(Math.min(lum(colors[a]),lum(colors[b]))+.05);
    for(const bg of ['paper','panel','hover'])for(const fg of ['ink','muted','error','success']) assert(ratio(fg,bg)>=4.5,`${fg}/${bg}: ${ratio(fg,bg)}`);
    assert(ratio('accent','accent-ink')>=4.5);
    assert(ratio('focus','paper')>=3);
    assert.deepEqual(failures,[]);
    console.log(JSON.stringify({ok:true,viewports:[320,375,414,542,768,1440],images:inspection.observations.length,actions:data.timeline.length,video:data.video}));
  } finally { await browser.close(); server.close(); }
})().catch(error=>{console.error(error); server.close(); process.exitCode=1;});
