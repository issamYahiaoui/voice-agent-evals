// The playground page: presets, editor, and rendering of the result the worker returns.
// Nothing typed is stored or sent anywhere; the scenario runs inside the worker.
const RUN_TIMEOUT_MS = 30_000;
const $ = (id) => document.getElementById(id);

const state = { manifest: null, presets: [], current: null, worker: null, ready: false, booted: false, runId: 0, timer: 0, report: "" };

function setStatus(text) {
  $("status").textContent = text;
}

function showError(message) {
  $("error").hidden = !message;
  $("error").textContent = message || "";
}

function setRunnable(ready) {
  state.ready = ready;
  $("run").disabled = !ready;
  $("run").textContent = ready ? "Run scenario" : "Loading…";
}

function startWorker() {
  state.worker?.terminate();
  setRunnable(false);
  const worker = new Worker(new URL("worker.js", import.meta.url), { type: "module" });
  worker.onmessage = ({ data }) => onWorkerMessage(data);
  worker.onerror = (event) => {
    setStatus("Python could not start.");
    showError(`The Python runtime failed to load: ${event.message || "unknown error"}. Reload the page to try again.`);
  };
  worker.postMessage({ type: "boot", manifest: state.manifest });
  state.worker = worker;
}

function onWorkerMessage(data) {
  if (data.type === "ready") {
    setRunnable(true);
    if (!state.booted) {
      state.booted = true;
      run();
    }
    return;
  }
  if (data.id !== undefined && data.id !== state.runId) return;
  clearTimeout(state.timer);
  if (data.type === "failed") {
    setRunnable(!!data.id);
    setStatus(data.id ? "The run failed." : "Python could not start.");
    showError(data.id ? data.message : `The Python runtime failed to load: ${data.message}. Reload the page to try again.`);
    return;
  }
  if (data.type === "result") {
    setRunnable(true);
    render(data.result);
  }
}

function run() {
  if (!state.ready) return;
  state.runId += 1;
  const id = state.runId;
  setRunnable(false);
  $("run").textContent = "Running…";
  showError("");
  setStatus("Placing the call on the loopback transport…");
  state.worker.postMessage({ type: "run", id, yaml: $("yaml").value });
  state.timer = setTimeout(() => {
    if (id !== state.runId) return;
    setStatus("Stopped.");
    showError(`The scenario did not finish within ${RUN_TIMEOUT_MS / 1000} s, so it was stopped. Shorten the fake agent's lines or the number of turns, then run it again.`);
    startWorker();
  }, RUN_TIMEOUT_MS);
}

function cell(text, className) {
  const td = document.createElement("td");
  td.textContent = text;
  if (className) td.className = className;
  td.dir = "auto";
  return td;
}

const ms = (value) => (value === null || value === undefined ? "—" : `${Math.round(value)} ms`);

const HEADS = [["Turn"], ["Reply latency", "num"], ["Agent said"], ["Tools"], ["Stopped in", "num"]];
const WER_HEAD = ["WER", "num"];
const rate = (value) => (value === null || value === undefined ? "—" : value.toFixed(2));

// A fresh table per run, so ink.table wires its sort buttons once per table.
function showTurns(turns) {
  const table = document.createElement("table");
  table.className = "data";
  table.id = "turns";
  // The WER column appears only when a said check in the scenario sets max_wer.
  const hasWer = turns.some((t) => t.wer !== null && t.wer !== undefined);
  const head = table.createTHead().insertRow();
  for (const [label, className] of hasWer ? [...HEADS, WER_HEAD] : HEADS) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = label;
    if (className) th.className = className;
    head.append(th);
  }
  const body = table.createTBody();
  for (const t of turns) {
    const tr = body.insertRow();
    tr.append(
      cell(t.turn),
      cell(ms(t.latency_ms), "num"),
      cell(t.said || "—"),
      cell(t.tools.join(", ") || "—"),
      cell(ms(t.stopped_in_ms), "num"),
    );
    if (hasWer) tr.append(cell(rate(t.wer), "num"));
  }
  $("turns-wrap").replaceChildren(table);
  window.ink?.table(table);
}

// The run's result as a folding tree, without the two long text fields shown elsewhere.
function showJson(result) {
  const { report_html: _report, terminal: _terminal, ...rest } = result;
  const pre = document.createElement("pre");
  pre.className = "json";
  pre.textContent = JSON.stringify(rest, null, 2);
  $("json-block").querySelector("figcaption ~ *").replaceWith(pre);
  window.ink?.json(pre, rest);
}

function render(result) {
  if (!result.ok) {
    $("output").hidden = true;
    $("listen-section").hidden = true;
    setStatus("The scenario could not be loaded.");
    showError(result.error);
    return;
  }
  const failed = result.assertions.filter((a) => !a.passed).length;
  const verdict = $("verdict");
  verdict.className = `verdict state ${result.passed ? "ok" : "fail"}`;
  verdict.textContent = result.passed
    ? `PASS · ${result.name} · all ${result.assertions.length} assertions hold`
    : `FAIL · ${result.name} · ${failed} of ${result.assertions.length} assertions failed`;
  setStatus(`A ${(result.call_ms / 1000).toFixed(1)} s call, evaluated in ${Math.round(result.wall_ms)} ms in your browser.`);

  const list = $("assertions");
  list.replaceChildren(
    ...result.assertions.map((a) => {
      const li = document.createElement("li");
      li.className = a.passed ? "pass" : "fail";
      const mark = document.createElement("span");
      mark.className = `state ${a.passed ? "ok" : "fail"}`;
      mark.textContent = a.passed ? "pass" : "fail";
      const kind = document.createElement("span");
      kind.className = "kind";
      kind.textContent = `${a.turn} · ${a.kind}: `;
      const message = document.createElement("span");
      message.dir = "auto";
      message.textContent = a.message;
      li.append(mark, kind, message);
      return li;
    }),
  );
  if (!result.assertions.length) {
    const li = document.createElement("li");
    li.textContent = "No assertions: add some under a turn's expect list.";
    list.replaceChildren(li);
  }

  showTurns(result.turns);
  showJson(result);
  $("terminal").textContent = result.terminal;
  window.ink?.code($("terminal"));
  state.report = result.report_html;
  showReport();
  $("output").hidden = false;
  $("listen-section").hidden = false;
}

function selectPreset(preset) {
  state.current = preset;
  for (const button of $("presets").children) {
    const selected = button.dataset.id === preset.id;
    button.setAttribute("aria-checked", String(selected));
    button.tabIndex = selected ? 0 : -1;
  }
  $("yaml").value = preset.yaml;
}

function renderPresets() {
  const group = $("presets");
  group.replaceChildren(
    ...state.presets.map((preset) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chip";
      button.setAttribute("role", "radio");
      button.dataset.id = preset.id;
      button.textContent = preset.title;
      const small = document.createElement("small");
      small.textContent = preset.summary;
      button.append(small);
      button.addEventListener("click", () => {
        selectPreset(preset);
        run();
      });
      return button;
    }),
  );
  group.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const index = state.presets.indexOf(state.current);
    const next = state.presets[(index + step + state.presets.length) % state.presets.length];
    selectPreset(next);
    group.querySelector(`[data-id="${next.id}"]`).focus();
    run();
  });
}

// The report runs in a sandboxed frame that cannot read this page's theme, so it is handed over.
function showReport() {
  if (!state.report) return;
  const light = document.documentElement.dataset.theme === "light";
  $("report").srcdoc = light ? state.report.replace("<html", '<html data-theme="light"') : state.report;
}

async function main() {
  document.documentElement.addEventListener("ink:theme", showReport);
  try {
    const response = await fetch(new URL("manifest.json", import.meta.url));
    state.manifest = await response.json();
    state.presets = await Promise.all(
      state.manifest.presets.map(async (p) => ({
        ...p,
        yaml: await (await fetch(new URL(`presets/${p.file}`, import.meta.url))).text(),
      })),
    );
  } catch (error) {
    setStatus("The playground could not load its files.");
    showError(String(error));
    return;
  }
  $("version").textContent = `${state.manifest.version} (commit ${state.manifest.commit})`;
  renderPresets();
  selectPreset(state.presets[0]);
  $("run").addEventListener("click", run);
  $("reset").addEventListener("click", () => selectPreset(state.current));
  $("yaml").addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      run();
    }
  });
  startWorker();
}

main();
