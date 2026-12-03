// Runs Caller's Python package under Pyodide, off the main thread so the page stays responsive
// and a runaway scenario can be stopped by terminating the worker.
const here = new URL(".", import.meta.url);
let runYaml = null;

async function boot(manifest) {
  const { loadPyodide } = await import(`${manifest.pyodide_url}pyodide.mjs`);
  const pyodide = await loadPyodide({ indexURL: manifest.pyodide_url });
  await pyodide.loadPackage(
    [...manifest.packages, ...manifest.wheels.map((w) => new URL(`wheels/${w}`, here).href)],
    { messageCallback: () => {} },
  );
  pyodide.FS.mkdirTree("/play/fixtures/audio");
  await Promise.all(
    manifest.fixtures.map(async (name) => {
      const response = await fetch(new URL(`fixtures/audio/${name}`, here));
      if (!response.ok) throw new Error(`fixture ${name}: HTTP ${response.status}`);
      pyodide.FS.writeFile(`/play/fixtures/audio/${name}`, new Uint8Array(await response.arrayBuffer()));
    }),
  );
  runYaml = pyodide.pyimport("voice_agent_evals.playground").run_yaml;
}

self.onmessage = async ({ data }) => {
  try {
    if (data.type === "boot") {
      await boot(data.manifest);
      self.postMessage({ type: "ready" });
    } else if (data.type === "run") {
      const json = await runYaml(data.yaml, "/play");
      self.postMessage({ type: "result", id: data.id, result: JSON.parse(json) });
    }
  } catch (error) {
    self.postMessage({ type: "failed", id: data.id, message: String(error?.message ?? error) });
  }
};
