const { test, expect } = require('@playwright/test');
const { pathToFileURL } = require('node:url');
const path = require('node:path');
const url = pathToFileURL(path.resolve(process.env.DESK_ROOT || 'showcase', 'scouting-story.html')).href;

test('same archived matchup through the forecast and baseline', async ({page}) => {
  await page.goto(url);
  await expect(page.getByRole('heading', {name:'Scouting desk', exact:true})).toBeVisible();
  await page.getByRole('link', {name:'Locked forecast',exact:true}).click();
  await expect(page.locator('#detail article:visible')).toContainText('+16.344716');
  await page.getByRole('link', {name:'Baseline',exact:true}).click();
  await page.getByText('Exact locked margins and time').click();
  await expect(page.locator('#detail article:visible')).toContainText('+14.074464');
  await expect(page.locator('#detail article:visible')).toContainText('87–47');
});

test('frozen original and candidate viewport captures', async ({page}, info) => {
  const {width,height} = page.viewportSize();
  await page.route('https://**/*', route => route.abort());
  const name = 'scouting-story-' + width + 'x' + height + '.png';
  const { execFileSync } = require('node:child_process');
  const { mkdirSync } = require('node:fs');
  const before = info.outputPath('original');
  mkdirSync(before, {recursive:true});
  const archive = execFileSync('git', ['archive', 'debdf0b', 'showcase']);
  execFileSync('tar', ['-x', '-C', before], {input:archive});
  await page.goto(pathToFileURL(path.join(before,'showcase/scouting-story.html')).href);
  await expect(page).toHaveScreenshot(['baseline',name], {maxDiffPixels:0, threshold:0});
  const firstDesk = info.outputPath('iteration-one');
  mkdirSync(firstDesk, {recursive:true});
  execFileSync('tar', ['-x','-C',firstDesk], {input:execFileSync('git',['archive','60ff861','showcase'])});
  await page.goto(pathToFileURL(path.join(firstDesk,'showcase/scouting-story.html')).href);
  await expect(page).toHaveScreenshot(['verification',name], {maxDiffPixels:0, threshold:0});
  await expect(page).toHaveScreenshot(['iteration-2','before',name], {maxDiffPixels:0, threshold:0});
  const pinned = info.outputPath('iteration-two');
  mkdirSync(pinned, {recursive:true});
  execFileSync('tar', ['-x','-C',pinned], {input:execFileSync('git',['archive','15fb1f9','showcase'])});
  let assets = path.join(pinned,'showcase');
  await page.route('https://ledger.test/**', route =>
    route.fulfill({path:path.join(assets,new URL(route.request().url()).pathname)}));
  await page.goto('https://ledger.test/scouting-story.html');
  const exact = {maxDiffPixels:0, threshold:0};
  await expect(page).toHaveScreenshot(['iteration-2','after',name], exact);
  await expect(page).toHaveScreenshot(['iteration-3','before',name], exact);
  assets = path.dirname(require('node:url').fileURLToPath(url));
  await page.reload();
  await expect(page).toHaveScreenshot(['iteration-3','after',name], exact);
});

test('search, missing receipt, history and women’s evidence', async ({page}) => {
  await page.goto(url);
  const query = page.getByLabel('Search matchups');
  await query.fill('McNeese');
  await page.locator('.game:visible').click();
  await page.getByRole('link', {name:'Baseline',exact:true}).click();
  await expect(page.locator('#detail article:visible')).toContainText('69–67');
  await expect(page.locator('#detail article:visible')).toContainText('Archive only · verified lock unavailable');
  await page.reload();
  await expect(page.locator('#game-title')).toHaveText('McNeese vs. Clemson');
  await page.goBack();
  await expect(page.locator('#mcneese-brief')).toBeVisible();
  await query.fill('absent');
  await expect(page.locator('#empty')).toHaveText('No matching games.');
  await page.getByRole('button',{name:'Reset filters'}).click();
  await page.getByLabel('Archive league').selectOption('W');
  await expect(page.locator('#empty')).toContainText('No women’s game receipts');
  await page.getByRole('link',{name:'Evidence',exact:true}).click();
  await expect(page.locator('#season-results-caption')).toContainText('Women’s');
  await expect(page.locator('[data-report=W]')).toContainText('10.061');
  await expect(page.locator('#checkpoint')).toContainText('December 6, 2026 · 0 scored, 89 pending');
  await expect(page.locator('#checkpoint')).toContainText('December 7, 2026 · 1 scored, 88 pending');
});

test('keyboard-only navigation, accessibility and layout', async ({page}) => {
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(url);
  async function tabTo(target) {
    for (let i=0; i<25; i++) {
      await page.keyboard.press('Tab');
      if (await target.evaluate(el=>el === document.activeElement)) {
        expect(await target.evaluate(el => getComputedStyle(el).outlineStyle)).toBe('solid');
        return;
      }
    }
    throw Error('Unable to tab to control');
  }
  await tabTo(page.locator('[data-game=vermont]'));
  await page.keyboard.press('Enter');
  await expect(page.locator('#game-title')).toBeFocused();
  await expect(page.locator('#game-title')).toBeInViewport();
  await tabTo(page.locator('[data-view=lock]'));
  await page.keyboard.press('Enter');
  await expect(page.locator('#vermont-lock')).toContainText('+16.3');
  await tabTo(page.locator('[data-view=baseline]'));
  await page.keyboard.press('Enter');
  await expect(page.locator('#vermont-baseline')).toContainText('Florida won 87–47');
  await page.goto(url);
  await tabTo(page.locator('[data-game=mcneese]'));
  await page.keyboard.press('Enter');
  await tabTo(page.locator('[data-view=lock]'));
  await page.keyboard.press('Enter');
  await expect(page.locator('#mcneese-unavailable')).toBeVisible();
  await page.addScriptTag({content:require('axe-core').source});
  const issues = await page.evaluate(async () => (await axe.run()).violations
    .filter(v=>['serious','critical'].includes(v.impact)).map(v=>[v.id,v.nodes.map(n=>n.target)]));
  expect(issues).toEqual([]);
  expect(errors).toEqual([]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
  expect(await page.evaluate(()=>getComputedStyle(document.documentElement).scrollBehavior)).toBe('auto');
  expect(await page.evaluate(()=>matchMedia('(prefers-reduced-motion: reduce)').matches)).toBe(true);
});

test('brief during script load and recovery after missing data', async ({page}) => {
  await page.route('**/season-results-data.js', route=>route.abort());
  await page.route('**/scouting-story-data.js', route=>route.abort());
  let resume;
  const gate = new Promise(resolve => {resume = resolve;});
  await page.route('**/scouting-story.js', async route => {await gate; await route.continue();});
  const loaded = page.goto(url);
  try {
    await expect(page.locator('#vermont-brief')).toContainText('1,418');
    await expect(page.locator('#season-results-status')).toHaveText('Loading season summary…');
  }
  finally { resume(); }
  await loaded;
  await page.getByRole('link',{name:'Evidence',exact:true}).click();
  await expect(page.locator('#fixture-status')).toContainText('Reload the page to retry');
  await expect(page.locator('#season-results-status')).toContainText('unavailable');
  await expect(page.locator('#season-results-body')).toBeHidden();
  await expect(page.locator('#report-link')).toBeVisible();
  await page.locator('#report-link').click();
  await expect(page.locator('[data-report=M]')).toContainText('9.240');
  await page.unrouteAll();
  await page.reload();
  await expect(page.locator('#season-results-body')).toBeVisible();
  await expect(page.locator('#fixture-details')).toBeVisible();
});

test('schedule-only direct link loads without a forecast', async ({page}) => {
  await page.goto(url + '#lemoyne-brief');
  await expect(page.locator('#lemoyne-brief time')).toHaveText('December 3, 2026 at 06:16:44 UTC');
  await page.goto(url + '#lemoyne-lock');
  await expect(page.locator('#detail article:visible')).toContainText('Schedule evidence only');
  await expect(page.locator('#season-results-body')).toBeVisible();
  await page.locator('[data-game=vermont]').click();
  await expect(page.locator('#vermont-brief')).toBeVisible();
});

test('filtered row followed by Back restores the visible default brief and focus', async ({page}) => {
  await page.goto(url);
  await page.getByLabel('Search matchups').fill('McNeese');
  await page.locator('.game:visible').click();
  await page.goBack();
  await expect(page.locator('#vermont-brief')).toBeVisible({timeout:1000});
  await expect(page.locator('#game-title')).toBeFocused();
  await expect(page.locator('#game-title')).toBeInViewport();
  await expect(page.locator('.game[aria-current=true]')).toBeVisible();
  await page.goForward();
  await expect(page.locator('#mcneese-brief')).toBeVisible();
  await expect(page.locator('#game-title')).toBeFocused();
  await expect(page.locator('#game-title')).toBeInViewport();
});

test('ISO game date, team and league filter the archive', async ({page}) => {
  await page.goto(url);
  const query = page.getByLabel('Search matchups');
  for (const term of ['2025-03-20', 'Clemson']) {
    await query.fill(term);
    await expect(page.locator('.game:visible')).toHaveCount(1);
    await expect(page.locator('.game:visible')).toContainText('McNeese');
  }
  await page.getByLabel('Archive league').selectOption('W');
  await expect(page.locator('.game:visible')).toHaveCount(0);
  await page.getByRole('button',{name:'Reset filters'}).click();
  await expect(query).toBeFocused();
});

test('archive search and dated court header fit the opening viewport', async ({page}) => {
  await page.goto(url);
  await expect(page.locator('.desk-title time')).toHaveAttribute('datetime','2026-12-07T20:40:44Z');
  await expect(page.getByLabel('Search matchups')).toBeInViewport({ratio:1});
  await expect(page.locator('.desk-title img')).toBeVisible();
  await expect(page.locator('.game .monogram')).toHaveCount(3);
  await expect(page.locator('[data-view=baseline]')).toBeInViewport({ratio:1});
  if (page.viewportSize().width === 1440) {
    await expect(page.locator('#vermont-brief a')).toBeInViewport({ratio:1});
    await page.locator('[data-view=baseline]').click();
    const tops = await page.locator('.comparison dd:first-of-type').evaluateAll(
      values => values.map(value => value.getBoundingClientRect().top)
    );
    expect(new Set(tops).size).toBe(1);
    for (const note of await page.locator('.comparison dd:last-child').all()) {
      await expect(note).toBeInViewport({ratio:1});
    }
  }
});

test('motion preference changes preserve the active comparison', async ({page}) => {
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.goto(url+'#vermont-baseline');
  await expect(page.locator('html')).toHaveClass(/motion-ready/);
  const panel = page.locator('#vermont-baseline');
  await expect(panel).toContainText('Florida won 87–47');
  await expect(panel).not.toHaveCSS('transition-duration','0s');
  await expect(panel).toHaveCSS('transition-property','transform');
  await expect(panel).toHaveCSS('opacity','1');
  await page.emulateMedia({reducedMotion:'reduce'});
  await expect(page.locator('html')).not.toHaveClass(/motion-ready/);
  await expect(panel).toHaveCSS('transition-duration','0s');
  await expect(panel).toBeVisible();
});

test('brand guide renders accessibly at both sizes', async ({page}) => {
  await page.goto(url);
  await page.getByRole('link',{name:'Brand',exact:true}).click();
  await expect(page.locator('main h1')).toBeVisible();
  expect(await page.locator('.bar__nav').evaluate(nav => nav.scrollWidth - nav.clientWidth)).toBe(0);
  await page.addScriptTag({content:require('axe-core').source});
  expect(await page.evaluate(async ()=>(await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)]))).toEqual([]);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
  const {width,height} = page.viewportSize();
  await expect(page).toHaveScreenshot(['iteration-2','after','brand-'+width+'x'+height+'.png'],{maxDiffPixels:0,threshold:0});
});

test('evidence and archive-only views pass the accessibility scan', async ({page}) => {
  await page.goto(url);
  await page.addScriptTag({content:require('axe-core').source});
  for (const control of ['[data-game=mcneese]', '[data-view=lock]', '#evidence-link']) {
    await page.locator(control).click();
    const issues = await page.evaluate(async ()=>(await axe.run()).violations.map(v=>[v.id,v.nodes.map(n=>n.target)]));
    expect(issues).toEqual([]);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth)).toBe(0);
  }
});

test('skip and evidence links focus destination headings', async ({page}) => {
  await page.route('https://ledger.test/**', route => route.fulfill({
    path: path.join(path.dirname(require('node:url').fileURLToPath(url)), new URL(route.request().url()).pathname)
  }));
  await page.goto('https://ledger.test/scouting-story.html');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', {name:'Skip to main content'})).toBeFocused({timeout:1000});
  await page.keyboard.press('Enter');
  await expect(page.locator('main h1')).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(page.locator('#query')).toBeFocused();
  await page.locator('#evidence-link').click();
  await expect(page.locator('#season-results-title')).toBeFocused();
  await page.locator('a[href="#checkpoint"]').click();
  await expect(page.locator('#checkpoint-title')).toBeFocused();
  await page.goBack();
  await expect(page.locator('#season-results-title')).toBeFocused();
  await page.reload();
  await expect(page.locator('#season-results-title')).toBeFocused();
  await page.locator('#evidence-link').click();
  await expect(page.locator('#season-results-title')).toBeFocused();
  await page.locator('#report-link').click();
  await expect(page.locator('#intervals h2')).toBeFocused();
  await page.goBack();
  await expect(page.locator('#season-results-title')).toBeFocused();
});

test('archive sheet keeps the selected matchup and league control in reach', async ({page}) => {
  await page.goto(url);
  await expect(page.locator('#desk-heading')).toHaveText('Called before tip.', {timeout:1000});
  await expect(page.locator('#slate')).toBeInViewport({ratio:1});
  await expect(page.locator('.game[aria-current]')).toBeInViewport({ratio:1});
  await expect(page.locator('#state')).toContainText('07:57:50 UTC');
  await page.locator('[data-game=lemoyne]').click();
  await expect(page.locator('#state')).toContainText('Scheduled');
  await expect(page.locator('#state')).not.toContainText('07:57:50');
});

test('field notes navigation reserves orange for the current underline', async ({page}) => {
  await page.goto(new URL('index.html', url).href);
  const links = page.locator('.top nav a');
  for (const link of await links.all()) {
    await expect(link).toHaveCSS('color', 'rgb(244, 237, 225)', {timeout:1000});
    await expect(link).toHaveCSS('box-shadow', await link.getAttribute('aria-current')
      ? 'rgb(255, 91, 31) 0px -3px 0px 0px inset' : 'none');
  }
});

test('section navigation follows Evidence deep links and Back', async ({page}) => {
  const current = page.locator('.masthead nav [aria-current="location"]');
  await page.goto(url + '#intervals');
  await expect(current).toHaveText('Evidence', {timeout:1000});
  await expect(page.locator('#intervals h2')).toBeFocused();
  await page.locator('.masthead a[href="#matchup"]').click();
  await expect(current).toHaveText('Desk');
  await page.goBack();
  await expect(current).toHaveText('Evidence');
  await expect(current).toHaveCSS('box-shadow', 'rgb(255, 91, 31) 0px -3px 0px 0px inset');
  await expect(page.locator('#intervals h2')).toBeFocused();
});
