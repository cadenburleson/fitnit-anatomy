// Muscle material: one MeshStandardMaterial instance per muscle, all sharing a
// single shader program. Visual state is a handful of uniforms, so changing the
// highlight never touches geometry, never recompiles, and never duplicates a mesh.
import * as THREE from 'three';

/** Fitnit palette for the viewer (sRGB hex). Overridable via options.theme. */
export const DEFAULT_THEME = {
  primary: '#49DE80',     // Fitnit accent: prime movers glow in it
  secondary: '#F5B83D',   // amber: synergists
  stabilizer: '#5AA9F0',  // cool blue: stabilizers
  deep: '#B79BFF',        // violet hatching: a deep muscle working under the muscle it is drawn on
  selected: '#C9FFDC',
  hover: '#FFFFFF',
  rim: '#7FE8FF',
  background: '#0a0a0a',
};

/**
 * Per-role strength: how far the albedo moves to the role colour, how much it emits, how deep the pulse is, and
 * how strong the hatching is when the role belongs to a deep muscle drawn on a cover.
 */
export const ROLE_STYLE = {
  primary: { tint: 0.95, glow: 0.5, pulse: 0.9, hatch: 0.95 },
  secondary: { tint: 0.85, glow: 0.2, pulse: 0.5, hatch: 0.8 },
  stabilizer: { tint: 0.75, glow: 0.1, pulse: 0.2, hatch: 0.62 },
};

const FRAG_COLOR = /* glsl */ `
#include <color_fragment>
{
  // Screen-space curvature from the interpolated normal: ridges catch light, grooves between fibre bundles
  // darken. Costs two derivatives, needs no extra pass, and works at every LOD.
  vec3 fnN = normalize(vNormal);
  vec3 fnDx = dFdx(fnN);
  vec3 fnDy = dFdy(fnN);
  float fnCurv = (cross(fnN - fnDx, fnN + fnDx).y - cross(fnN - fnDy, fnN + fnDy).x) * 4.0 / max(length(vViewPosition), 0.2);
  diffuseColor.rgb *= 1.0 + clamp(fnCurv * uCurv, -0.4, 0.22);
  // Belly vs tendon comes from the baked albedo: bellies are red, tendons pale.
  fnBelly = smoothstep(0.25, 0.7, (diffuseColor.r - diffuseColor.g) / max(diffuseColor.r, 1e-4));
  float fnLum = dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722));
  diffuseColor.rgb = mix(diffuseColor.rgb, (vec3(fnLum) * 1.9 + 0.012) * vec3(1.0, 0.93, 0.95), uDim);
  float fnK = uTint.a * mix(0.3, 1.0, fnBelly);
  diffuseColor.rgb = mix(diffuseColor.rgb, uTint.rgb * min(0.2 + fnLum * 3.2, 0.85), fnK);
  // Deep style: diagonal screen-space stripes over a muscle that stands in for a deeper one.
  if (uHatch.a > 0.0) {
    float fnPh = fract((gl_FragCoord.x + gl_FragCoord.y) * uHatchFreq);
    fnStripe = uHatch.a * smoothstep(0.0, 0.1, fnPh) * (1.0 - smoothstep(0.42, 0.52, fnPh));
    diffuseColor.rgb = mix(diffuseColor.rgb, uHatch.rgb * min(0.3 + fnLum * 3.2, 0.9), fnStripe);
  }
}
`;

const FRAG_EMISSIVE = /* glsl */ `
#include <emissivemap_fragment>
totalEmissiveRadiance += uTint.rgb * uGlow.x * mix(0.25, 1.0, fnBelly) * (1.0 + uGlow.y * uPulse);
totalEmissiveRadiance += uHatch.rgb * fnStripe * 0.22 * (1.0 + 0.6 * uPulse);
`;

const FRAG_RIM = /* glsl */ `
{
  float fnFres = pow(1.0 - clamp(dot(normalize(vViewPosition), normal), 0.0, 1.0), 2.6);
  outgoingLight += uRim.rgb * fnFres * uRim.a * (1.0 - 0.6 * uDim);
}
#include <opaque_fragment>
`;

/**
 * @param {{pulse: {value: number}, curvature: {value: number}, hatchFreq: {value: number}, rim: THREE.Color}} shared
 *   uniforms shared by every muscle (hatchFreq = 1 / stripe period in device pixels)
 */
export function createMuscleMaterial(shared) {
  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.5, metalness: 0.0, envMapIntensity: 0.5 });
  const u = {
    uTint: { value: new THREE.Vector4(0, 0, 0, 0) },   // rgb = role/selection colour (linear), a = amount
    uGlow: { value: new THREE.Vector2(0, 0) },          // x = emissive strength, y = pulse depth
    uDim: { value: 0 },                                 // 0 normal .. 1 desaturated (non-participating)
    uHatch: { value: new THREE.Vector4(0, 0, 0, 0) },  // rgb = stripe colour (linear), a = amount (deep style)
    uRim: { value: new THREE.Vector4(shared.rim.r, shared.rim.g, shared.rim.b, 0.16) },
    uPulse: shared.pulse,
    uCurv: shared.curvature,
    uHatchFreq: shared.hatchFreq,
  };
  mat.userData.u = u;
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, u);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform vec4 uTint;\nuniform vec2 uGlow;\nuniform float uDim;\nuniform vec4 uRim;\nuniform float uPulse;\nuniform float uCurv;\nuniform vec4 uHatch;\nuniform float uHatchFreq;\nfloat fnBelly = 0.0;\nfloat fnStripe = 0.0;')
      .replace('#include <color_fragment>', FRAG_COLOR)
      .replace('#include <emissivemap_fragment>', FRAG_EMISSIVE)
      .replace('#include <opaque_fragment>', FRAG_RIM);
  };
  mat.customProgramCacheKey = () => 'fitnit-muscle-v3';
  return mat;
}

export function createBoneMaterial() {
  return new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.62, metalness: 0.0, envMapIntensity: 0.4, color: 0xd9d4c8 });
}

/** Flat colour material used for the GPU picking pass (id encoded in rgb). */
export function createPickMaterial(index) {
  const m = new THREE.MeshBasicMaterial({ color: new THREE.Color().setHex(index, THREE.NoColorSpace), toneMapped: false, fog: false });
  m.colorWrite = true;
  return m;
}

/**
 * Write a visual state into a muscle material's uniforms.
 * @param {THREE.Material} mat
 * @param {{color?: THREE.Color|null, tint?: number, glow?: number, pulse?: number, dim?: number, rim?: number, opacity?: number,
 *   hatch?: THREE.Color|null, hatchAmount?: number}} s   hatch: stripe colour of the deep style (null = none)
 */
export function applyMuscleState(mat, s) {
  const u = mat.userData.u;
  if (s.color) u.uTint.value.set(s.color.r, s.color.g, s.color.b, s.tint ?? 0);
  else u.uTint.value.w = 0;
  if (s.hatch) u.uHatch.value.set(s.hatch.r, s.hatch.g, s.hatch.b, s.hatchAmount ?? 0.8);
  else u.uHatch.value.w = 0;
  u.uGlow.value.set(s.color ? s.glow ?? 0 : 0, s.pulse ?? 0);
  u.uDim.value = s.dim ?? 0;
  u.uRim.value.w = s.rim ?? 0.16;
  const opacity = s.opacity ?? 1;
  const transparent = opacity < 0.999;
  if (mat.transparent !== transparent) {
    mat.transparent = transparent;
    mat.depthWrite = !transparent;
    mat.needsUpdate = true;
  }
  mat.opacity = opacity;
}
