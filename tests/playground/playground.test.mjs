// Browser test of the playground: the default scenario runs and passes, and an edited latency
// limit makes it fail. Runs against site/dist (build it with `make site`) on a local static
// server, or against a deployed site when PLAYGROUND_URL is set (the post-deploy smoke test).
//
//   node --test tests/playground/playground.test.mjs
//   PLAYGROUND_URL=https://example.workers.dev/playground/ node --test tests/playground/playground.test.mjs
//
// PYODIDE_MIRROR=<dir> serves Pyodide from a local copy of its distribution instead of the CDN.
import assert from "node:assert/strict";
import { createReadStream, existsSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { extname, join, normalize } from "node:path";
import { after, before, test } from "node:test";
import { chromium } from "playwright";

const DIST = new URL("../../site/dist/", import.meta.url).pathname;
const TYPES = {
  ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
  ".json": "application/json", ".yaml": "text/yaml", ".wav": "audio/wav", ".whl": "application/zip",
  ".svg": "image/svg+xml", ".png": "image/png", ".wasm": "application/wasm", ".zip": "application/zip",
};
const BOOT_TIMEOUT_MS = 120_000;

let server;
let browser;
let base = process.env.PLAYGROUND_URL;

function serve(root) {
  return createServer((req, res) => {
    let path = normalize(join(root, decodeURIComponent(new URL(req.url, "http://x").pathname)));
    if (!path.startsWith(root)) return res.writeHead(403).end();
    if (existsSync(path) && statSync(path).isDirectory()) path = join(path, "index.html");
    if (!existsSync(path)) return res.writeHead(404).end();
    res.writeHead(200, { "content-type": TYPES[extname(path)] ?? "application/octet-stream" });
    createReadStream(path).pipe(res);
  });
}

before(async () => {
  if (!base) {
    assert.ok(existsSync(join(DIST, "playground", "manifest.json")), "run `make site` first");
    server = serve(DIST);
    await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
    base = `http://127.0.0.1:${server.address().port}/playground/`;
  }
  browser = await chromium.launch(
    process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {},
  );
});

after(async () => {
  await browser?.close();
  server?.close();
});

async function openPlayground() {
  const context = await browser.newContext();
  const mirror = process.env.PYODIDE_MIRROR;
  if (mirror) {
    await context.route(/cdn\.jsdelivr\.net\/pyodide\/v[^/]+\/full\//, (route) => {
      const name = new URL(route.request().url()).pathname.split("/").pop();
      route.fulfill({
        path: join(mirror, name),
        headers: {
          "content-type": TYPES[extname(name)] ?? "application/octet-stream",
          "access-control-allow-origin": "*",
        },
      });
    });
  }
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(String(error)));
  await page.goto(base);
  return { page, errors };
}

const verdict = (page) => page.locator("#verdict");

test("the default scenario runs on load, passes, and its report has the call audio", async () => {
  const { page, errors } = await openPlayground();
  await assert.doesNotReject(
    verdict(page).filter({ hasText: "PASS" }).waitFor({ timeout: BOOT_TIMEOUT_MS }),
  );
  assert.match(await verdict(page).textContent(), /PASS · order-status/);
  assert.equal(await page.locator("#assertions li.fail").count(), 0);
  assert.ok((await page.locator("#assertions li.pass").count()) >= 5);
  assert.match(await page.locator("#turns").textContent(), /order 42 ships today/);
  const report = page.frameLocator("#report");
  await report.locator("audio").first().waitFor();
  assert.match(await report.locator("body").textContent(), /scenarios passed/);
  assert.deepEqual(errors, []);
  await page.context().close();
});

test("an edited latency limit fails, and a broken file shows a readable error", async () => {
  const { page, errors } = await openPlayground();
  await verdict(page).filter({ hasText: "PASS" }).waitFor({ timeout: BOOT_TIMEOUT_MS });

  const editor = page.locator("#yaml");
  await editor.fill((await editor.inputValue()).replace("respond_within_ms: 1500", "respond_within_ms: 600"));
  await editor.press("Control+Enter");
  await verdict(page).filter({ hasText: "FAIL" }).waitFor();
  const failed = page.locator("#assertions li.fail");
  assert.equal(await failed.count(), 1);
  assert.match(await failed.textContent(), /respond_within.*limit 600 ms/);

  await editor.fill("turns: [");
  await page.getByRole("button", { name: "Run scenario" }).click();
  await page.locator("#error").filter({ hasText: "scenario" }).waitFor();
  assert.ok(await page.locator("#output").isHidden());
  assert.deepEqual(errors, []);
  await page.context().close();
});

test("presets are a keyboard-operable radio group", async () => {
  const { page } = await openPlayground();
  await verdict(page).filter({ hasText: "PASS" }).waitFor({ timeout: BOOT_TIMEOUT_MS });
  await page.getByRole("radio", { name: /Order status/ }).focus();
  await page.keyboard.press("ArrowRight");
  assert.equal(
    await page.getByRole("radio", { name: /Barge-in/ }).getAttribute("aria-checked"),
    "true",
  );
  await verdict(page).filter({ hasText: "barge-in" }).waitFor();
  await page.context().close();
});
