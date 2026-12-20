import { MuscleExplorer } from '../viewer/core/index.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';

const q = new URLSearchParams(location.search);
const base = q.get('base') || '/anatomy/';
const lod = q.get('lod') || 'mobile';
const hud = document.getElementById('hud');
const canvas = document.getElementById('c');
window.errors = [];
addEventListener('error', (e) => window.errors.push(String(e.message)));
addEventListener('unhandledrejection', (e) => window.errors.push(String(e.reason)));

const get = (f) => fetch(`${base}data/${f}`).then((r) => r.json());
const [muscles, exercises, clips] = await Promise.all([get('muscles.json'), get('exercises.json'), get('clips.json')]);
const explorer = new MuscleExplorer({ canvas, data: { muscles, exercises, clips }, assets: { baseUrl: base, lod, meshoptDecoder: MeshoptDecoder } });
explorer.on('error', ({ error }) => window.errors.push(String((error && error.message) || error)));
const resize = () => explorer.setSize(innerWidth, innerHeight, devicePixelRatio);
addEventListener('resize', resize);
resize();
await explorer.load();
window.explorer = explorer;
hud.textContent = `${base} ${lod} · layers: ${explorer.capabilities.layers.join(',')} · skeleton: ${explorer.capabilities.skeleton}`;
window.ready = true;
