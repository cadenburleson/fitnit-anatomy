// Muscle material: one MeshStandardMaterial instance per muscle, all sharing a
// single shader program. Visual state is a handful of uniforms, so changing the
// highlight never touches geometry, never recompiles, and never duplicates a mesh.
import * as THREE from 'three';

/** Fitnit palette for the viewer (sRGB hex). Overridable via options.theme. */
export const DEFAULT_THEME = {
  primary: '#1FD966',     // Fitnit green, a little deeper than the UI accent so that shading stays visible in it
  secondary: '#F2A41F',   // amber: synergists
  stabilizer: '#3F97EE',  // cool blue: stabilizers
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
  primary: { tint: 0.95, glow: 0.16, pulse: 1.0, hatch: 0.95 },
  secondary: { tint: 0.9, glow: 0.05, pulse: 0.6, hatch: 0.8 },
  stabilizer: { tint: 0.85, glow: 0.03, pulse: 0.3, hatch: 0.62 },
};

// COLOR_0.a is not opacity: it is the share of the bulge this vertex takes (0 on tendon, 1 mid-belly).
const VERT_BULGE = /* glsl */ `
#include <begin_vertex>
#ifdef USE_COLOR_ALPHA
transformed += normalize(objectNormal) * color.a * uBulge;
#endif
`;

const FRAG_COLOR = /* glsl */ `
#ifdef USE_COLOR_ALPHA
diffuseColor.rgb *= vColor.rgb;
#else
#include <color_fragment>
#endif
#ifdef FN_FIBRE
{
  // stored as uv / 32 + 0.5 so that it quantises; one unit is one tile. It fades out where a tile gets smaller
  // than a few pixels, which also keeps the texture from shimmering at a distance.
  vec2 fnUv = (vFnUv - 0.5) * 32.0;
  vec4 fnT = texture2D(uFibre, fnUv);
  fnTexel = fnT.gb - 0.5;
  diffuseColor.rgb *= mix(1.0, fnT.r * 2.0, uFibreAmount);
}
#endif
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
  diffuseColor.rgb *= mix(vec3(1.0), vec3(0.74, 0.98, 0.95), fnBelly);      // deeper, less candy-like red under real-time lights
  float fnLum = dot(diffuseColor.rgb, vec3(0.2126, 0.7152, 0.0722));
  diffuseColor.rgb = mix(diffuseColor.rgb, min(vec3(fnLum) * 1.25 + 0.012, vec3(0.42)) * mix(vec3(1.0, 0.93, 0.86), vec3(1.0, 0.86, 0.84), fnBelly), uDim);
  float fnK = uTint.a * mix(uTendon, 1.0, fnBelly);
  diffuseColor.rgb = mix(diffuseColor.rgb, uTint.rgb * min(0.06 + fnLum * 4.4, 0.95), fnK);
  // Deep style: diagonal screen-space stripes over a muscle that stands in for a deeper one.
  if (uHatch.a > 0.0) {
    float fnPh = fract((gl_FragCoord.x + gl_FragCoord.y) * uHatchFreq);
    fnStripe = uHatch.a * smoothstep(0.0, 0.1, fnPh) * (1.0 - smoothstep(0.42, 0.52, fnPh));
    diffuseColor.rgb = mix(diffuseColor.rgb, uHatch.rgb * min(0.3 + fnLum * 3.2, 0.9), fnStripe);
  }
}
`;

// Tangent frame from screen-space derivatives, as three.js does for normal maps without tangents.
const FRAG_NORMAL = /* glsl */ `
#include <normal_fragment_maps>
#ifdef FN_FIBRE
{
  vec3 q0 = dFdx(-vViewPosition), q1 = dFdy(-vViewPosition);
  vec2 st0 = dFdx(vFnUv), st1 = dFdy(vFnUv);
  vec3 q1p = cross(q1, normal), q0p = cross(normal, q0);
  vec3 fnTan = q1p * st0.x + q0p * st1.x, fnBit = q1p * st0.y + q0p * st1.y;
  float fnDet = max(dot(fnTan, fnTan), dot(fnBit, fnBit));
  float fnScale = fnDet == 0.0 ? 0.0 : inversesqrt(fnDet);
  normal = normalize(normal - (fnTan * fnTexel.x + fnBit * fnTexel.y) * fnScale * faceDirection * 1.0 * uFibreAmount);
}
#endif
`;

const FRAG_EMISSIVE = /* glsl */ `
#include <emissivemap_fragment>
totalEmissiveRadiance += uTint.rgb * uGlow.x * mix(0.25, 1.0, fnBelly) * (1.0 + uGlow.y * uPulse);
totalEmissiveRadiance += uHatch.rgb * fnStripe * 0.22 * (1.0 + 0.6 * uPulse);
`;

const FRAG_RIM = /* glsl */ `
{
  float fnFres = pow(1.0 - clamp(dot(normalize(vViewPosition), normal), 0.0, 1.0), 2.6);
  outgoingLight += mix(uRim.rgb, uTint.rgb, uTint.a) * fnFres * uRim.a * (1.0 - 0.6 * uDim);
}
#include <opaque_fragment>
`;

/**
 * @param {{pulse: {value: number}, curvature: {value: number}, hatchFreq: {value: number}, rim: THREE.Color,
 *   fibre?: {value: THREE.Texture}|null, fibreAmount?: {value: number}}} shared
 *   uniforms shared by every muscle (hatchFreq = 1 / stripe period in device pixels)
 * @param {{fibre?: boolean}} [opt]   fibre: the mesh has fibre coordinates (TEXCOORD_0)
 */
export function createMuscleMaterial(shared, { fibre = false } = {}) {
  const useFibre = fibre && !!shared.fibre;
  const mat = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.5, metalness: 0.0, envMapIntensity: 0.5 });
  const u = {
    uTint: { value: new THREE.Vector4(0, 0, 0, 0) },   // rgb = role/selection colour (linear), a = amount
    uGlow: { value: new THREE.Vector2(0, 0) },          // x = emissive strength, y = pulse depth
    uDim: { value: 0 },                                 // 0 normal .. 1 desaturated (non-participating)
    uTendon: { value: 0.3 },                            // share of the tint that tendon takes
    uHatch: { value: new THREE.Vector4(0, 0, 0, 0) },  // rgb = stripe colour (linear), a = amount (deep style)
    uRim: { value: new THREE.Vector4(shared.rim.r, shared.rim.g, shared.rim.b, 0.16) },
    uPulse: shared.pulse,
    uCurv: shared.curvature,
    uHatchFreq: shared.hatchFreq,
    uBulge: { value: 0 },                               // outward shift at mid-belly, in the mesh's own (quantised) units
  };
  if (useFibre) Object.assign(u, { uFibre: shared.fibre, uFibreAmount: shared.fibreAmount });
  if (useFibre) mat.defines = { ...mat.defines, FN_FIBRE: '' };
  mat.userData.u = u;
  mat.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, u);
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', `#include <common>\nuniform float uBulge;${useFibre ? '\nvarying vec2 vFnUv;' : ''}`)
      .replace('#include <begin_vertex>', `${VERT_BULGE}${useFibre ? 'vFnUv = uv;' : ''}`);
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>', '#include <common>\nuniform vec4 uTint;\nuniform vec2 uGlow;\nuniform float uDim;\nuniform float uTendon;\nuniform vec4 uRim;\nuniform float uPulse;\nuniform float uCurv;\nuniform vec4 uHatch;\nuniform float uHatchFreq;\nfloat fnBelly = 0.0;\nfloat fnStripe = 0.0;' + (useFibre ? '\nuniform sampler2D uFibre;\nuniform float uFibreAmount;\nvarying vec2 vFnUv;\nvec2 fnTexel = vec2(0.0);' : ''))
      .replace('#include <color_fragment>', FRAG_COLOR)
      .replace('#include <normal_fragment_maps>', FRAG_NORMAL)
      .replace('#include <emissivemap_fragment>', FRAG_EMISSIVE)
      .replace('#include <opaque_fragment>', FRAG_RIM);
  };
  mat.customProgramCacheKey = () => `fitnit-muscle-v4${useFibre ? 'f' : ''}`;
  return mat;
}

export function createBoneMaterial() {
  return new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.6, metalness: 0.0, envMapIntensity: 0.45 });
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
 *   hatch?: THREE.Color|null, hatchAmount?: number, through?: boolean}} s   hatch: stripe colour of the deep style (null = none);
 *   through: draw only where something lies in front, i.e. a deep muscle glowing through the ones above it
 */
export function applyMuscleState(mat, s) {
  const u = mat.userData.u;
  if (s.color) u.uTint.value.set(s.color.r, s.color.g, s.color.b, s.tint ?? 0);
  else u.uTint.value.w = 0;
  if (s.hatch) u.uHatch.value.set(s.hatch.r, s.hatch.g, s.hatch.b, s.hatchAmount ?? 0.8);
  else u.uHatch.value.w = 0;
  u.uGlow.value.set(s.color ? s.glow ?? 0 : 0, s.pulse ?? 0);
  u.uDim.value = s.dim ?? 0;
  u.uTendon.value = s.through ? 1 : 0.3;
  u.uRim.value.w = s.rim ?? 0.16;
  const opacity = s.opacity ?? 1;
  const transparent = opacity < 0.999 || !!s.through;
  mat.depthFunc = s.through ? THREE.GreaterDepth : THREE.LessEqualDepth;
  if (mat.transparent !== transparent) {
    mat.transparent = transparent;
    mat.depthWrite = !transparent;
    mat.needsUpdate = true;
  }
  mat.opacity = opacity;
}
