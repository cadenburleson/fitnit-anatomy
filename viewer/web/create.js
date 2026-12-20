// Browser bootstrap for the engine: data + asset loading, LOD choice, resize,
// visibility pausing, WebGL context loss, and cleanup.
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import { MuscleExplorer } from '../core/MuscleExplorer.js';
import { attachControls } from './controls.js';

export const DEFAULT_BASE_URL = '/anatomy/';

const dataCache = new Map();

/** Fetch (once per page) the three JSON databases. */
export function loadAnatomyData(baseUrl = DEFAULT_BASE_URL) {
  if (!dataCache.has(baseUrl)) {
    const get = async (f) => {
      const res = await fetch(`${baseUrl}data/${f}`);
      if (!res.ok) throw new Error(`Could not load ${f} (HTTP ${res.status})`);
      return res.json();
    };
    const p = Promise.all([get('muscles.json'), get('exercises.json'), get('clips.json')])
      .then(([muscles, exercises, clips]) => ({ muscles, exercises, clips }));
    p.catch(() => dataCache.delete(baseUrl));
    dataCache.set(baseUrl, p);
  }
  return dataCache.get(baseUrl);
}

/** 'mobile' on phones, tablets and low-memory machines; 'high' elsewhere. */
export function chooseLod() {
  const coarse = window.matchMedia('(pointer: coarse)').matches;
  const small = Math.min(window.screen.width, window.screen.height) < 820;
  const lowMem = navigator.deviceMemory && navigator.deviceMemory <= 4;
  const saveData = navigator.connection && navigator.connection.saveData;
  return coarse || small || lowMem || saveData ? 'mobile' : 'high';
}

export function webglAvailable() {
  try {
    const c = document.createElement('canvas');
    return !!(c.getContext('webgl2') || c.getContext('webgl'));
  } catch (e) {
    return false;
  }
}

/**
 * Create, size and start an explorer on a canvas.
 * @param {HTMLCanvasElement} canvas
 * @param {object} [opt]
 * @param {string} [opt.baseUrl='/anatomy/']
 * @param {'high'|'mobile'|'auto'} [opt.lod='auto']
 * @param {object} [opt.controls]   options for attachControls, or false for a non-interactive view
 * @param {object} [opt.engine]     extra MuscleExplorer options (theme, initialPreset, environment...)
 * @returns {Promise<{explorer: MuscleExplorer, data: object, lod: string, destroy: () => void}>}
 */
export async function createWebExplorer(canvas, opt = {}) {
  const baseUrl = opt.baseUrl || DEFAULT_BASE_URL;
  const lod = !opt.lod || opt.lod === 'auto' ? chooseLod() : opt.lod;
  const data = await loadAnatomyData(baseUrl);
  await MeshoptDecoder.ready;

  const explorer = new MuscleExplorer({
    canvas,
    data,
    assets: { baseUrl, lod, meshoptDecoder: MeshoptDecoder },
    maxPixelRatio: lod === 'mobile' ? 2 : 2,
    antialias: true,
    ...(opt.engine || {}),
  });

  const resize = () => {
    const r = canvas.getBoundingClientRect();
    if (r.width > 0 && r.height > 0) explorer.setSize(r.width, r.height, window.devicePixelRatio || 1);
  };
  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  resize();

  const detach = opt.controls === false ? () => {} : attachControls(canvas, explorer, opt.controls || {});

  // do not burn battery in a background tab or when scrolled out of view
  let onScreen = true;
  const sync = () => (document.hidden || !onScreen ? explorer.stop() : explorer.state.ready && explorer.start());
  const io = new IntersectionObserver(([e]) => { onScreen = e.isIntersecting; sync(); }, { rootMargin: '120px' });
  io.observe(canvas);
  document.addEventListener('visibilitychange', sync);

  const onLost = (e) => { e.preventDefault(); explorer.stop(); explorer._emit('error', { error: new Error('The 3D view was interrupted. Reload the page to restore it.'), contextLost: true }); };
  canvas.addEventListener('webglcontextlost', onLost);

  const destroy = () => {
    ro.disconnect();
    io.disconnect();
    document.removeEventListener('visibilitychange', sync);
    canvas.removeEventListener('webglcontextlost', onLost);
    detach();
    explorer.dispose();
  };

  return { explorer, data, lod, destroy };
}
