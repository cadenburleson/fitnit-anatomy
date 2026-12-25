// Headless-browser check of the built body in the real engine: loads dist/ (the React Native bundle by default),
// plays clips with muscles highlighted, and saves screenshots to build/shots/.
//
//   node scripts/browser_check.mjs [--base /anatomy/] [--lod mobile] [--chrome /usr/bin/google-chrome] [--software]
//
// --software renders on the CPU (SwiftShader), for machines without a GPU.
//
// Needs Node 22 (global WebSocket) and Chrome. Starts vite on port 5287 and talks to Chrome over the DevTools
// protocol; no extra npm packages. Exits 1 on any page error.
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : d; };
const BASE = arg('--base', `/@fs${ROOT}/dist/app/anatomy/`);   // native (quantized) bundle; /anatomy/ = web
const LOD = arg('--lod', 'mobile');
const MAC = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const CHROME = arg('--chrome', fs.existsSync(MAC) ? MAC : '/usr/bin/google-chrome');
const OUT = path.join(ROOT, 'build/shots');
const PORT = 5287;
const PROFILE = path.join(ROOT, 'build', `chrome-${process.pid}`);
const DBG = 9341;
fs.mkdirSync(OUT, { recursive: true });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const vite = spawn(path.join(ROOT, 'node_modules/.bin/vite'), ['--port', String(PORT), '--strictPort', '--host', '127.0.0.1'],
  { cwd: ROOT, env: process.env, stdio: ['ignore', 'pipe', 'pipe'] });
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${DBG}`, '--no-first-run', '--no-default-browser-check',
  `--user-data-dir=${PROFILE}`, ...(process.argv.includes('--software') || process.platform !== 'darwin' ? ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] : ['--use-angle=metal']), '--ignore-gpu-blocklist',
  '--window-size=720,1280', 'about:blank'], { stdio: 'ignore' });
const cleanup = () => { try { vite.kill(); } catch {} try { chrome.kill(); } catch {} try { fs.rmSync(PROFILE, { recursive: true, force: true, maxRetries: 5 }); } catch {} };
process.on('exit', cleanup);

async function waitFor(fn, ms = 30000) {
  const t0 = Date.now();
  for (;;) {
    try { const v = await fn(); if (v) return v; } catch {}
    if (Date.now() - t0 > ms) throw new Error('timeout');
    await sleep(250);
  }
}

await waitFor(() => fetch(`http://127.0.0.1:${PORT}/check.html`).then((r) => r.ok));
const targets = await waitFor(() => fetch(`http://127.0.0.1:${DBG}/json/list`).then((r) => r.json()));
const page = targets.find((t) => t.type === 'page');
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r, { once: true }));
let id = 0;
const pending = new Map();
const consoleErrors = [];
ws.addEventListener('message', (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') consoleErrors.push(m.params.args.map((a) => a.value ?? a.description).join(' '));
  if (m.method === 'Runtime.exceptionThrown') consoleErrors.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text);
});
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async (expr) => {
  const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error(`${expr}: ${r.result.exceptionDetails.exception?.description || r.result.exceptionDetails.text}`);
  return r.result?.result?.value;
};
const shot = async (name) => {
  await sleep(500);
  const r = await send('Page.captureScreenshot', { format: 'png' });
  const f = path.join(OUT, `${name}.png`);
  fs.writeFileSync(f, Buffer.from(r.result.data, 'base64'));
  console.log('shot', path.relative(ROOT, f));
  return f;
};

await send('Runtime.enable');
await send('Page.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 720, height: 1280, deviceScaleFactor: 1, mobile: true });
await send('Page.navigate', { url: `http://127.0.0.1:${PORT}/check.html?base=${encodeURIComponent(BASE)}&lod=${LOD}` });
await waitFor(() => evaluate('window.ready === true || (window.errors && window.errors.length ? "ERR" : false)'), 90000);
const info = await evaluate(`(() => { const e = window.explorer; let n = 0, s = 0; e.model.traverse((o) => { if (o.isSkinnedMesh) { n++; if (o.userData.fitnit_kind === 'surface') s++; } });
  return { meshes: n, surfaces: s, caps: e.capabilities, picked: e.pick(360, 520), errors: window.errors }; })()`);
console.log('loaded:', JSON.stringify(info));

const files = [];
const scene = async (name, js) => { const r = await evaluate(js); await sleep(1400); files.push(await shot(name)); return r; };
const camera = `({ distance: +explorer.rig.distance.toFixed(3), want: +explorer._fit((explorer._clipBounds || explorer._restBounds).radius).toFixed(3) })`;
await scene('01_rest_three_quarter', `explorer.resetPose(); explorer.setCameraPreset('three_quarter')`);
await scene('02_squat_bottom', `(async () => { await explorer.setExercise('squat'); explorer.pause(); explorer.seek(0.45); })()`);
await scene('03_squat_bottom_back', `explorer.setCameraPreset('three_quarter_back')`);
await scene('04_squat_left_it_band', `explorer.setCameraPreset('left')`);
const pull = await scene('05_pull_up_top_back', `(async () => { await explorer.setExercise('pull_up'); explorer.pause(); explorer.seek(0.42); explorer.setCameraPreset('back');
  return explorer.describeHighlights().filter((h) => h.drawn !== 'mesh').map((h) => h.label); })()`);
console.log('pull-up muscles without their own mesh:', JSON.stringify(pull));
await scene('06_pull_up_rhomboids_close', `explorer.focusOn('trapezius_middle_left')`);
const sel = await scene('07_rhomboid_selected', `(async () => { explorer.selectMuscle('rhomboid_major_left'); explorer.focusOn('rhomboid_major_left');
  return explorer.muscleDb.label('rhomboid_major_left'); })()`);
console.log('selected label:', sel);
await scene('08_push_up_bottom', `(async () => { explorer.selectMuscle(null); await explorer.setExercise('push_up'); explorer.pause(); explorer.seek(0.45); explorer.setCameraPreset('left'); })()`);
await scene('09_curl_biceps_close_up', `(async () => { await explorer.setExercise('biceps_curl'); explorer.pause(); explorer.seek(0.4);
  explorer.selectMuscle('biceps_brachii_long_head_left', { focus: true }); })()`);
const dl = await scene('10_deadlift_after_close_up', `(async () => { explorer.selectMuscle(null); await explorer.setExercise('deadlift'); explorer.pause(); explorer.seek(0.2);
  explorer.setCameraPreset('three_quarter'); await new Promise((r) => setTimeout(r, 1200)); return ${camera}; })()`);
console.log('deadlift after close-up, camera distance vs full-body framing:', JSON.stringify(dl));
await scene('11_shoulder_press_front', `(async () => { await explorer.setExercise('shoulder_press'); explorer.pause(); explorer.seek(0.42); explorer.setCameraPreset('front'); })()`);
await scene('12_lunge_bottom', `(async () => { await explorer.setExercise('lunge'); explorer.pause(); explorer.seek(0.45); explorer.setCameraPreset('three_quarter'); })()`);
const layers = await scene('13_deep_only_back', `(async () => { await explorer.setExercise(null); explorer.highlightMuscles({ rhomboid_major: 'primary', multifidus: 'secondary', psoas_major: 'primary' });
  await explorer.setBodyLayer('deep'); explorer.setCameraPreset('back');
  return { layer: explorer.state.layer, deepLoaded: explorer.state.deepLoaded, items: explorer.describeHighlights().map((h) => [h.id, h.drawn, h.on.length]), errors: window.errors }; })()`);
console.log('deep layer:', JSON.stringify(layers));
await scene('14_calcaneal_tendon_back', `(async () => { explorer.clearHighlights(); await explorer.setExercise('calf_raise'); explorer.focusOn('soleus_left'); })()`);

// a still image for a custom workout, as the README shows: highlight, pose, frame, render, read the canvas
const still = await evaluate(`(async () => { explorer.clearHighlights(); explorer.highlightMuscles({ gluteus_maximus: 'primary', biceps_femoris_long_head: 'secondary', multifidus: 'stabilizer' });
  await explorer.playAnimation('deadlift'); explorer.pause(); explorer.seek(0.3); explorer.setCameraPreset('left', { duration: 0 });
  explorer.update(0); const c = document.getElementById('c'); const url = c.toDataURL('image/png');
  const img = new Image(); img.src = url; await img.decode(); const k = document.createElement('canvas'); k.width = 64; k.height = 64;
  const g = k.getContext('2d'); g.drawImage(img, 0, 0, 64, 64); const px = g.getImageData(0, 0, 64, 64).data; let lit = 0;
  for (let i = 0; i < px.length; i += 4) if (px[i + 3] > 0 && px[i] + px[i + 1] + px[i + 2] > 60) lit++;
  return { bytes: url.length, litPixels: lit }; })()`);
console.log('still image from the canvas:', JSON.stringify(still));
if (!(still.litPixels > 40)) consoleErrors.push(`still image is blank: ${JSON.stringify(still)}`);

// the full web component offers the layer switch
await send('Page.navigate', { url: `http://127.0.0.1:${PORT}/index.html` });
const ui = await waitFor(() => evaluate(`(() => { const el = document.querySelector('fn-muscle-explorer'); const r = el && el.shadowRoot;
  if (!r || !r.querySelector('.tools')) return false;
  return { layerSwitch: !!r.querySelector('[aria-label="Anatomy layer"]'), status: r.textContent.slice(0, 80) }; })()`), 90000).catch((e) => ({ error: String(e) }));
console.log('web component:', JSON.stringify(ui));
await sleep(1500);
files.push(await shot('15_web_component'));
// a deep muscle selected in the explorer UI opens the deep layer
await send('Page.navigate', { url: `http://127.0.0.1:${PORT}/index.html?exercise=pull_up&muscle=rhomboid_major_left` });
const deepUi = await waitFor(() => evaluate(`(() => { const r = document.querySelector('fn-muscle-explorer')?.shadowRoot;
  const d = r && r.querySelector('.detail'); if (!d) return false;
  return { label: r.querySelector('.label span')?.textContent, note: d.querySelector('.note')?.textContent?.trim() }; })()`), 90000).catch((e) => ({ error: String(e) }));
console.log('explorer UI, deep muscle:', JSON.stringify(deepUi));
await sleep(2500);
files.push(await shot('16_web_deep_muscle'));

const errors = [...(info.errors || []), ...(layers.errors || []), ...consoleErrors];
if (Math.abs(dl.distance - dl.want) > 0.02 * dl.want) errors.push(`deadlift framing: camera at ${dl.distance}, full body needs ${dl.want}`);
fs.writeFileSync(path.join(OUT, 'report.json'), JSON.stringify({ info, pull, sel, dl, layers, still, ui, errors, files: files.map((f) => path.relative(ROOT, f)) }, null, 1));
console.log(errors.length ? `ERRORS:\n${errors.join('\n')}` : 'no page errors');
cleanup();
process.exit(errors.length || pull.length || !ui.layerSwitch || ui.error || deepUi.error || !/^Rhomboid major/.test(deepUi.label || '') ? 1 : 0);
