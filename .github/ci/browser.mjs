import { mkdir, readdir, writeFile } from "node:fs/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import { join } from "node:path";
import axe from "axe-core";
import { chromium } from "playwright";

const showcase = fileURLToPath(new URL("../../showcase/", import.meta.url));
const output = fileURLToPath(new URL("../../build/ci-browser/", import.meta.url));
const pages = (await readdir(showcase)).filter((name) => name.endsWith(".html")).sort();
if (!pages.includes("index.html")) throw new Error("Missing showcase/index.html");
pages.push("brand/index.html");

await mkdir(output, { recursive: true });
const browser = await chromium.launch({
  executablePath: process.env.CI_CHROMIUM_EXECUTABLE || undefined,
});
const report = [];
try {
  for (const name of pages) {
    const states = ["index.html", "workbench.html", "scouting-story.html"].includes(name) ? ["default", "no-data"] : ["default"];
    if (name === "scouting-story.html") states.push("women");
    const viewports = [[390, 844], [768, 1024], [1440, 900]];
    if (name === "brand/index.html") viewports.unshift([320, 844]);
    for (const [width, height] of viewports) {
      for (const state of states) {
        const context = await browser.newContext({
          offline: true,
          serviceWorkers: "block",
          viewport: { width, height },
          deviceScaleFactor: 2,
          reducedMotion: "reduce",
        });
        try {
          const errors = [];
          const failedRequests = [];
          const network = [];
          const page = await context.newPage();
          await page.addInitScript(() => {
            window.pregamePolicyViolations = [];
            document.addEventListener("securitypolicyviolation", (event) => {
              window.pregamePolicyViolations.push(event.violatedDirective);
            });
          });
          page.on("pageerror", () => errors.push("Browser script error"));
          const onFailure = () => failedRequests.push("Page request failed");
          const onRequest = (request) => {
            if (/^https?:/i.test(request.url())) network.push("External request");
          };
          page.on("requestfailed", onFailure);
          page.on("request", onRequest);
          if (state === "no-data") {
            await page.addInitScript(() => {
              for (const key of ["PREGAME_ARCHIVE", "PREGAME_PILOT", "FIELD_NOTES", "SCOUTING_DEMO", "SCOUTING_STORY", "PREGAME_SEASON_RESULTS", "PREGAME_LIVE"]) {
                Object.defineProperty(window, key, { get: () => undefined, set: () => {} });
              }
            });
          }
          await page.goto(pathToFileURL(join(showcase, name)).href);
          await page.locator("main").waitFor();
          if (name === "scouting-story.html") {
            const league = page.getByLabel("League", { exact: true });
            if (state !== "default") await league.selectOption("W");
            const label = state === "default" ? "Men’s" : "Women’s";
            const target = state === "no-data"
              ? page.getByRole("status").filter({ hasText: "Season results are unavailable for this league." })
              : page.getByRole("table", { name: label + " Division I · matched games" });
            await target.waitFor({ state: "visible", timeout: 3000 });
          }
          const overflow = await page.evaluate(async () => {
            await document.fonts.ready;
            return document.documentElement.scrollWidth - document.documentElement.clientWidth;
          });
          const file = name.replaceAll("/", "_");
          await page.screenshot({ path: join(output, `${file}-${state}-${width}.png`), fullPage: true });
          const policyViolations = await page.evaluate(() => window.pregamePolicyViolations);
          errors.push(...policyViolations.map((directive) => "CSP blocked " + directive));
          // axe can attempt to read local CSS via XHR. Count page asset failures only.
          page.off("requestfailed", onFailure);
          page.off("request", onRequest);
          await page.evaluate(axe.source);
          const { violations } = await page.evaluate(() => window.axe.run());
          report.push({
            page: name,
            width,
            height,
            state,
            errors,
            failedRequests,
            network,
            overflow,
            violations: violations.map(({ id, impact, nodes }) => ({
              id, impact, targets: nodes.map(({ target }) => target),
            })),
          });
        } finally {
          await context.close();
        }
      }
    }
  }
} finally {
  await browser.close();
  await writeFile(join(output, "audit.json"), JSON.stringify(report, null, 2) + "\n");
}

for (const result of report) {
  const { page, width, height, state, errors, failedRequests, network, overflow, violations } = result;
  console.log(`${page} (${state}) @ ${width}×${height}: ${errors.length} JS errors, ${failedRequests.length} failed requests, ${network.length} external requests, ${overflow}px overflow, ${violations.length} axe violations`);
  if (errors.length || failedRequests.length || network.length || overflow > 1 || violations.length) {
    process.exitCode = 1;
  }
}
