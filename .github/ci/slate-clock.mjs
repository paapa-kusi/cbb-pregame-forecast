// An open page must drop a game from "tonight's slate" the moment its tip passes, with no reload.
// Test record: the repo's live-data.js with its slate replaced by three labeled test games (not real forecasts).
import { readFileSync, existsSync } from "node:fs";
import { createServer } from "node:http";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { chromium } from "playwright";

const showcase = fileURLToPath(new URL("../../showcase/", import.meta.url));
const source = readFileSync(join(showcase, "live-data.js"), "utf8");
const record = JSON.parse(source.slice(source.indexOf("window.PREGAME_LIVE = ") + 22).replace(/;\s*$/, ""));
const start = Date.parse("2026-12-20T18:00:00Z");
const game = (id, league, minutes) => ({ ...record.slate[0], game: id, league, home: id + " Home", away: id + " Away",
  tip: new Date(start + minutes * 60e3).toISOString().replace(".000", "") });
record.slate = [game("A", "M", 10), game("B", "W", 20), game("C", "M", 180)];

const server = createServer((request, response) => {
  const name = request.url.split("?")[0].replace(/^\//, "") || "index.html";
  const file = join(showcase, name);
  if (name === "live-data.js") {
    response.setHeader("content-type", "text/javascript");
    return response.end("window.PREGAME_LIVE = " + JSON.stringify(record) + ";");
  }
  if (!existsSync(file)) { response.statusCode = 404; return response.end(); }
  response.setHeader("content-type", name.endsWith(".js") ? "text/javascript" : name.endsWith(".svg") ? "image/svg+xml" : "text/html");
  response.end(readFileSync(file));
}).listen(0);

const failures = [];
const browser = await chromium.launch({ executablePath: process.env.CI_CHROMIUM_EXECUTABLE || undefined });
try {
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.clock.install({ time: start });
  await page.goto(`http://127.0.0.1:${server.address().port}/`);
  const rows = () => page.locator("#slate-table tbody tr").count();
  const expect = async (label, want) => {
    const got = await rows();
    const empty = await page.locator("#slate-empty").isVisible();
    if (got !== want || empty !== (want === 0)) failures.push(`${label}: ${got} rows (empty message ${empty}), wanted ${want}`);
  };
  await expect("at the start", 3);
  const selected = await page.evaluate(() => {              // a reader has selected the last game's matchup
    const cell = document.querySelectorAll("#slate-table tbody tr")[2].querySelector("td.game");
    const range = document.createRange();
    range.selectNodeContents(cell);
    getSelection().removeAllRanges();
    getSelection().addRange(range);
    return getSelection().toString();
  });
  await page.clock.runFor(11 * 60e3);                       // A tipped
  await expect("after the first tip, no reload", 2);
  const kept = await page.evaluate(() => getSelection().toString());
  if (!selected || kept !== selected) failures.push(`a surviving game lost the reader's selection: "${kept}", wanted "${selected}"`);
  await page.locator('.chips button[data-league="W"]').click();
  await expect("women only", 1);
  await page.clock.runFor(10 * 60e3);                       // B tipped
  await expect("women only, after theirs tipped", 0);
  await page.locator('.chips button[data-league="all"]').click();
  await expect("all again", 1);
  await page.clock.setSystemTime(start + 200 * 60e3);       // a sleeping tab: time jumps, no timer fires
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await expect("after the tab wakes", 0);
  // A slow redraw that straddles a tip: the clock ticks 1 ms on every read, starting 3 ms before A tips.
  const slow = await browser.newPage();
  await slow.clock.install({ time: start });
  await slow.goto(`http://127.0.0.1:${server.address().port}/`);
  await slow.evaluate(() => {      // the page's clock starts exactly 3 ms before the first tip, then ticks per read
    const base = Date.parse(window.PREGAME_LIVE.slate[0].tip) - 3;
    let reads = 0;
    Date.now = () => base + reads++;
  });
  await slow.locator('.chips button[data-league="all"]').click();
  await slow.clock.runFor(1000);
  const left = await slow.locator("#slate-table tbody tr").count();
  if (left !== 2) failures.push(`redraw across a tip: ${left} rows a second later, wanted 2`);
  // The wall clock jumps while the page stays visible (sleep and resume, a clock correction): no timer is due.
  const jump = await browser.newPage();
  await jump.clock.install({ time: start });
  await jump.goto(`http://127.0.0.1:${server.address().port}/`);
  await jump.clock.setSystemTime(start + 25 * 60e3);
  await jump.clock.runFor(31e3);
  const forward = await jump.locator("#slate-table tbody tr").count();
  if (forward !== 1) failures.push(`clock jumped forward past two tips: ${forward} rows half a minute later, wanted 1`);
  await jump.clock.setSystemTime(start);
  await jump.clock.runFor(31e3);
  const back = await jump.locator("#slate-table tbody tr").count();
  if (back !== 3) failures.push(`clock corrected backwards: ${back} rows half a minute later, wanted 3`);
  if (errors.length) failures.push("script errors: " + errors.join("; "));
} finally {
  await browser.close();
  server.close();
}
if (failures.length) { console.error(failures.join("\n")); process.exitCode = 1; } else console.log("slate clock: ok");
