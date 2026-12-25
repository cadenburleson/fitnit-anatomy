// The muscle-fibre detail texture, computed at start-up: nothing to download or bundle, and it behaves the same in a
// browser and on expo-gl. Tileable; U runs across the fibres (one tile = 40 mm), V along them (120 mm).
// Channels: R albedo (0.5 = unchanged), G and B slope across and along (0.5 = flat), A unused.
import * as THREE from 'three';

function random(seed) {              // mulberry32
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Sum of `count` waves, lo..hi cycles across the tile and at most `along` along it, scaled to unit deviation. */
function band(w, h, rnd, lo, hi, along, count) {
  const out = new Float32Array(w * h);
  const T = Math.PI * 2;
  for (let c = 0; c < count; c++) {
    const kx = Math.round(lo * (hi / lo) ** ((c + rnd()) / count));
    const ky = Math.round((rnd() + rnd() - 1) * along);
    const ph = rnd() * T;
    const cx = new Float32Array(w), sx = new Float32Array(w);
    for (let x = 0; x < w; x++) { cx[x] = Math.cos((T * kx * x) / w + ph); sx[x] = Math.sin((T * kx * x) / w + ph); }
    for (let y = 0, i = 0; y < h; y++) {
      const cy = Math.cos((T * ky * y) / h), sy = Math.sin((T * ky * y) / h);
      for (let x = 0; x < w; x++, i++) out[i] += cx[x] * cy - sx[x] * sy;
    }
  }
  const k = 1 / Math.sqrt(count / 2);
  for (let i = 0; i < out.length; i++) out[i] *= k;
  return out;
}

export function fibrePixels(w = 512, h = 256) {
  const rnd = random(7);
  const fasc = band(w, h, rnd, 9, 22, 2.6, 16);
  const fine = band(w, h, rnd, 40, 100, 5, 14);
  const blot = band(w, h, rnd, 1, 5, 2, 6);
  const height = new Float32Array(w * h);
  const px = new Uint8Array(w * h * 4);
  for (let i = 0; i < height.length; i++) height[i] = Math.tanh(Math.abs(fasc[i]) * 1.1) + fine[i] * 0.13;
  const byte = (v) => Math.max(0, Math.min(255, Math.round(v * 255)));
  for (let y = 0, i = 0; y < h; y++) {
    for (let x = 0; x < w; x++, i++) {
      const ridge = 1 - Math.min(Math.abs(fasc[i]), 1.6) / 1.6;            // dark seams where neighbouring bundles meet
      const seam = Math.max(0, (ridge - 0.8) / 0.2) ** 1.5;
      const dx = (height[y * w + ((x + 1) % w)] - height[y * w + ((x + w - 1) % w)]) / 2;
      const dy = (height[((y + 1) % h) * w + x] - height[((y + h - 1) % h) * w + x]) / 2;
      px[i * 4] = byte(0.53 - 0.24 * seam + 0.028 * fine[i] + 0.03 * Math.tanh(blot[i]));
      px[i * 4 + 1] = byte(0.5 + dx * 3.4);
      px[i * 4 + 2] = byte(0.5 + dy * 3.4);
      px[i * 4 + 3] = 255;
    }
  }
  return px;
}

export function createFibreTexture(w = 512, h = 256, anisotropy = 1) {
  const t = new THREE.DataTexture(fibrePixels(w, h), w, h, THREE.RGBAFormat, THREE.UnsignedByteType);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = anisotropy;
  t.needsUpdate = true;
  return t;
}
