// Read the packaged pages in local Chrome, using the same offline asset route as measure.cjs.
const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(process.env.DESK_ROOT || 'build/ci-pages');
const output = path.join(__dirname, 'after');

function luminance(rgb) {
  const [r,g,b] = rgb.match(/\d+/g).slice(0,3).map(n => Number(n)/255)
    .map(v => v <= .04045 ? v/12.92 : ((v+.055)/1.055)**2.4);
  return .2126*r + .7152*g + .0722*b;
}

async function inspect(browser, width, height) {
  const page = await browser.newPage({viewport:{width,height}, reducedMotion:'reduce'});
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== 'https://ledger.test') throw Error('Unexpected request ' + url.href);
    return route.fulfill({path:path.join(root,url.pathname)});
  });
  const result = {};
  for (const [name, file, anchor] of [
    ['ledger','scouting-story.html','#vermont-baseline'],
    ['evidence','scouting-story.html','#season-results'],
    ['field-notes','index.html',''],
    ['outcome','basketball-outcome.html',''],
  ]) {
    await page.goto('https://ledger.test/' + file + anchor);
    await page.evaluate(() => document.fonts.ready);
    if (name === 'ledger') {
      // Select through the same entry point as the opening desktop desk.
      await page.goto('https://ledger.test/scouting-story.html');
      await page.locator('[data-view=baseline]').click();
    }
    await page.screenshot({path:path.join(output,name+'-'+width+'x'+height+'.png')});
    result[name] = await page.evaluate(() => {
      const rect = selector => {
        const r = document.querySelector(selector).getBoundingClientRect();
        return [r.x,r.y,r.width,r.height].map(n=>Number(n.toFixed(2)));
      };
      return {overflow:document.documentElement.scrollWidth-innerWidth,
        ...(document.querySelector('#vermont-baseline')?.hidden === false && {search:rect('#query'),league:rect('#slate'),
          selected:rect('.game[aria-current]'),comparator:rect('.comparison')})};
    });
  }
  await page.close();
  return result;
}
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage();
    await page.goto(require('node:url').pathToFileURL(path.join(root,'scouting-story.html')).href);
    const colors = await page.evaluate(() => {
      const probe = document.createElement('span');
      document.body.append(probe);
      return Object.fromEntries(['paper','accent','ink','panel','muted','wood'].map(role => {
        probe.style.color = 'var(--court-'+role+')';
        return [role,getComputedStyle(probe).color];
      }));
    });
    const contrast = {};
    for (const fg of ['paper','accent','muted','wood']) {
      contrast[fg] = {};
      for (const bg of ['ink','panel']) {
        contrast[fg][bg] = Number(((luminance(colors[fg])+.05)/(luminance(colors[bg])+.05)).toFixed(2));
      }
    }
    const layouts = {};
    for (const [w,h] of [[1440,900],[390,844]]) layouts[w] = await inspect(browser,w,h);
    fs.writeFileSync(path.join(output,'inspection.json'),JSON.stringify({colors,contrast,layouts},null,2)+'\n');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode=1; });
