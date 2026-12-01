// Records the walkthrough: scenario file, a run, the HTML report, a failing barge-in, transports.
// Called by demo/walkthrough.sh, which prepares out/*.html and out/*.txt first.
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

const W = 1280, H = 720;
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");
const read = (p) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
const strip = (s) => s.replace(/\x1b\[[0-9;]*m/g, "");

const style = `
  body{margin:0;background:#0d1117;color:#e6edf3;font:22px/1.5 system-ui,sans-serif}
  .card{height:${H}px;display:flex;flex-direction:column;justify-content:center;padding:0 96px;box-sizing:border-box}
  h1{font-size:56px;margin:0 0 16px} h1 span{color:#0E9F8E} p{color:#8d96a0;margin:0 0 12px}
  pre{background:#161b22;border:1px solid #30363d;border-radius:8px;padding:20px;font-size:17px;line-height:1.45;overflow:hidden;max-height:470px}
  .k{color:#0E9F8E}`;

const caption = (text) => `
  (() => { let c = document.getElementById("wt-caption");
    if (!c) { c = document.createElement("div"); c.id = "wt-caption";
      c.style.cssText = "position:fixed;left:50%;bottom:28px;transform:translateX(-50%);max-width:1100px;" +
        "background:rgba(13,17,23,.88);color:#fff;font:600 24px/1.4 system-ui,sans-serif;padding:12px 22px;" +
        "border-radius:10px;border:1px solid #0E9F8E;z-index:99;text-align:center";
      document.body.appendChild(c); }
    c.textContent = ${JSON.stringify(text)}; })()`;

const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: { width: W, height: H },
  recordVideo: { dir: new URL("../out/video/", import.meta.url).pathname, size: { width: W, height: H } },
});
const page = await context.newPage();
const say = async (text, ms) => { await page.evaluate(caption(text)); await page.waitForTimeout(ms); };
const card = async (html) => page.setContent(`<style>${style}</style>${html}`);

await card(`<div class="card"><h1>📞 <span>Caller</span></h1>
  <p>Regression tests for voice agents with pre-recorded callers.</p><p>voice-agent-evals</p></div>`);
await say("Voice agents regress quietly: a slower reply, a missed tool call, talking over the caller.", 6000);
await say("Caller places the same call, the same way, every time, and checks what the agent did.", 6000);

const yaml = read("scenarios/order_status.call.yaml").split("\n").slice(0, 21).join("\n");
await card(`<div class="card"><pre>${esc(yaml)}</pre></div>`);
await say("A scenario is YAML: recorded caller audio per turn, and expectations for the reply.", 7000);
await say("Said and never said, tool called with arguments, and how fast the agent starts speaking.", 7000);

await card(`<div class="card"><pre>$ caller run scenarios --report out/report.html\n${esc(strip(read("out/run.txt")))}</pre></div>`);
await say("On the loopback fake agent a call runs on virtual time: exact, and done in milliseconds.", 7000);
await say("The same files run under pytest, so they sit in CI next to your other tests.", 6000);

await page.goto(new URL("../out/report.html", import.meta.url).href);
await say("Every run writes one self-contained HTML report.", 5000);
await say("A timeline of who spoke when, with reply latency and tool calls marked.", 6000);
await page.mouse.wheel(0, 360);
await say("Per turn: what the caller said, what the agent said, latency and tool calls.", 6000);
await say("The call audio is embedded: caller on the left channel, agent on the right.", 6000);
await page.mouse.wheel(0, 1500);
await say("Arabic callers work the same way; transcripts keep their direction.", 6000);

await page.goto(new URL("../out/failing.html", import.meta.url).href);
await say("Here the agent keeps talking when the caller cuts in.", 5000);
await page.mouse.wheel(0, 420);
await say("The barge-in check fails, and the failing turn and assertion are highlighted.", 7000);

await card(`<div class="card"><h1>Same scenario, real stacks</h1>
  <p><span class="k">--transport loopback</span> · in-process fake agent, no keys</p>
  <p><span class="k">--transport livekit</span> · joins a LiveKit room as a participant</p>
  <p><span class="k">--transport pipecat</span> · talks to a Pipecat websocket bot</p></div>`);
await say("Point the same scenario at a LiveKit or Pipecat agent; nothing else changes.", 7000);
await card(`<div class="card"><h1>📞 <span>Caller</span></h1><p>github.com/issamYahiaoui/voice-agent-evals</p></div>`);
await say("pip install, write a scenario, run caller. That's it.", 4000);

await context.close();
await browser.close();
