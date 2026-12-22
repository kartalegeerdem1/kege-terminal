// KEGE Mobil — analiz çalışanı (Web Worker).
// Sunucu sürümüyle AYNI Python analiz kodunu (göstergeler, stratejiler, puan, red koşulları, risk) Pyodide ile çalıştırır.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
importScripts(PYODIDE + "pyodide.js");

let eng = null;
const ready = (async () => {
  postMessage({ type: "progress", text: "Python çalışma ortamı indiriliyor…" });
  const py = await loadPyodide({ indexURL: PYODIDE });
  postMessage({ type: "progress", text: "numpy ve pandas yükleniyor…" });
  await py.loadPackage(["numpy", "pandas"]);
  postMessage({ type: "progress", text: "KEGE analiz motoru yükleniyor…" });
  const buf = await (await fetch("kege_py.zip", { cache: "no-cache" })).arrayBuffer();
  py.unpackArchive(new Uint8Array(buf), "zip", { extractDir: "/home/pyodide/kege" });
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide/kege')\nfrom app.browser.engine import BrowserEngine");
  eng = py.globals.get("BrowserEngine")("{}");
  postMessage({ type: "ready" });
})().catch((e) => postMessage({ type: "fatal", error: String(e && e.message || e) }));

// Çağrılar sırayla işlenir (Python tek iş parçacıklıdır).
let chain = Promise.resolve();
onmessage = (ev) => {
  const { id, method, args } = ev.data;
  chain = chain.then(async () => {
    await ready;
    if (!eng) throw new Error("Analiz motoru yüklenemedi");
    const t0 = performance.now();
    const out = eng[method](...(args || []));
    const val = out === undefined || out === null ? null : (typeof out === "string" ? out : out.toString());
    postMessage({ id, ok: true, result: val, ms: performance.now() - t0 });
  }).catch((e) => postMessage({ id, ok: false, error: String(e && e.message || e) }));
};
