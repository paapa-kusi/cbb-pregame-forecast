const { chromium } = require('playwright');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

const label = process.argv[2];
if (!['before', 'after'].includes(label)) throw Error('Expected before or after');
const output = path.resolve(process.env.DESK_MEASURE_OUT || 'docs/product/iteration-3', label);
const root = path.resolve(process.env.DESK_ROOT || 'showcase');
const origin = 'https://ledger.test';
const types = {
  '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript',
  '.svg': 'image/svg+xml', '.woff': 'font/woff', '.woff2': 'font/woff2',
};
const before = label === 'before';
const names = before
  ? execFileSync('git', ['ls-tree', '-r', '--name-only', '15fb1f9', 'showcase'])
      .toString().trim().split('\n').map(name => name.slice('showcase/'.length))
  : fs.readdirSync(root, { recursive: true }).filter(name => fs.statSync(path.join(root,name)).isFile());
const files = new Map();
for (const name of names) {
  if (!types[path.extname(name)]) continue;
  const bytes = before
    ? execFileSync('git', ['show', '15fb1f9:showcase/' + name])
    : fs.readFileSync(path.join(root, name));
  files.set(name, bytes);
}

async function measure(browser, width, height) {
  const samples = [];
  let resources;
  for (let trial = 0; trial < 7; trial++) {
    const context = await browser.newContext({
      viewport: { width, height }, deviceScaleFactor: 1, reducedMotion: 'reduce', serviceWorkers: 'block',
    });
    const page = await context.newPage();
    resources = {};
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      const name = url.pathname.slice(1);
      const body = files.get(name);
      if (url.origin !== origin || !body) throw Error('Unexpected request ' + url.href);
      resources[name] = body.length;
      return route.fulfill({ body, contentType: types[path.extname(name)] });
    });
    await page.addInitScript(() => {
      new PerformanceObserver(list => {
        window.lastPaint = list.getEntries().at(-1).startTime;
      }).observe({ type: 'largest-contentful-paint', buffered: true });
    });
    await page.goto(origin + '/scouting-story.html');
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(700);
    const lcp = await page.evaluate(() => window.lastPaint);
    if (!Number.isFinite(lcp)) throw Error('Missing LCP');
    samples.push(lcp);
    if (trial === 0) {
      await page.screenshot({ path: path.join(output, 'scouting-story-' + width + 'x' + height + '.png') });
    }
    await context.close();
  }
  const bytes = Object.values(resources).reduce((sum, size) => sum + size, 0);
  return { width, height, resources, bytes, samples, medianMs: [...samples].sort((a,b) => a-b)[3] };
}

(async () => {
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ channel: 'chrome' });
  try {
    const results = { browser: browser.version(), viewports: [] };
    for (const [width,height] of [[1440,900], [390,844]]) {
      results.viewports.push(await measure(browser, width, height));
    }
    fs.writeFileSync(path.join(output, 'measurements.json'), JSON.stringify(results, null, 2) + '\n');
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
