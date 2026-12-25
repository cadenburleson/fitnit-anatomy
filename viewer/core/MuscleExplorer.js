// Fitnit Muscle Explorer engine.
//
// Owns the three.js scene, asset loading, picking, highlighting and animation
// playback. It knows nothing about the DOM or React Native: a platform adapter
// gives it a canvas/GL context, forwards input as plain numbers, and renders
// whatever UI it likes from the events below.
//
//   const explorer = new MuscleExplorer({ canvas, data: { muscles, exercises, clips }, assets: { baseUrl } });
//   await explorer.load();
//   explorer.setExercise('squat');
//
// Events (explorer.on(name, cb) -> unsubscribe):
//   progress {stage, loaded, total}   ready   error {error}
//   select {id, base}   hover {id}    exercise {id, variation}   highlights {map, items}
//   layer {layer}       isolate {ids, mode}                     camera {preset}
//   playback {clip, playing, time, duration, progress, speed, phase}
//   frame {label}  (only while something is selected: screen position of its label anchor)
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { MuscleDatabase, ExerciseDatabase, ROLES } from './data.js';
import { OrbitRig, CAMERA_PRESETS } from './orbit.js';
import { createFibreTexture } from './fibre.js';
import { DEFAULT_THEME, ROLE_STYLE, createMuscleMaterial, createBoneMaterial, createPickMaterial, applyMuscleState } from './materials.js';

const THROUGH = { primary: 0.5, secondary: 0.36, stabilizer: 0.26 };   // opacity of deep muscles seen through the surface
const LAYERS = ['superficial', 'deep', 'all'];
const PHASE_PULSE = { concentric: 1.0, hold: 0.6, eccentric: 0.4, isometric: 0.7, inhale: 0.5, exhale: 0.3 };
const _v = new THREE.Vector3();
const _p = new THREE.Vector3();
const _q = new THREE.Vector3();

export class MuscleExplorer {
  /**
   * @param {object} o
   * @param {HTMLCanvasElement|object} o.canvas          canvas (web) or a canvas-like shim (native)
   * @param {WebGLRenderingContext} [o.context]          existing GL context (expo-gl)
   * @param {{muscles: object, exercises: object, clips?: object[]}} o.data  parsed JSON databases
   * @param {object} o.assets
   * @param {string} o.assets.baseUrl                    folder containing body.<lod>.glb, deep.<lod>.glb
   * @param {string} [o.assets.clipsUrl]                 folder containing <clip>.glb (default baseUrl + "clips/")
   * @param {'high'|'mobile'} [o.assets.lod]
   * @param {(url: string, onProgress?: Function) => Promise<ArrayBuffer>} [o.assets.loadBuffer]
   * @param {object} [o.assets.meshoptDecoder]           required for meshopt-compressed (web) assets
   * @param {object} [o.theme]                           overrides for DEFAULT_THEME
   * @param {boolean} [o.environment=true]               image-based lighting (disable on weak GPUs)
   * @param {boolean} [o.fibres=true]                   muscle-fibre detail texture
   * @param {number} [o.fibreSize=1024]                 its width in pixels (height is half); smaller starts faster
   * @param {number} [o.bulge=1]                        how much bellies swell as they shorten: 1 keeps their volume, 0 = off
   * @param {number} [o.maxPixelRatio=2]
   * @param {boolean} [o.antialias=true]
   * @param {string} [o.initialPreset='three_quarter']
   * @param {() => void} [o.onAfterRender]              called after every presented frame (native: gl.endFrameEXP)
   * @param {object} [o.renderer]                        a ready THREE.WebGLRenderer (or a stand-in, for tests)
   */
  constructor(o) {
    this.o = o;
    this.theme = { ...DEFAULT_THEME, ...(o.theme || {}) };
    this.muscleDb = new MuscleDatabase(o.data.muscles);
    // What the loaded asset contains. muscles.json may describe a body with one surface layer and no skeleton
    // mesh ({"asset": {"layers": ["superficial"], "skeleton": false}}); without that block, the layered model.
    const asset = o.data.muscles.asset || {};
    this.capabilities = {
      layers: asset.layers || ['superficial', 'deep'],
      skeleton: asset.skeleton !== false,
      surface: !!asset.surface,
      fibres: !!asset.fibres,
    };
    this.capabilities.deep = this.capabilities.layers.includes('deep');
    this.exerciseDb = new ExerciseDatabase(o.data.exercises, this.muscleDb, o.data.clips || []);
    this._listeners = new Map();
    this._meshes = new Map();        // nodeId -> SkinnedMesh
    this._surfaces = [];             // non-muscle surface meshes (single-surface bodies): drawn, never picked
    this._pickIds = [null];          // pick index -> nodeId
    this._clipCache = new Map();     // clip id -> Promise<AnimationClip>
    this._bones = new Map();
    this._disposed = false;
    this._needsRender = true;
    this._last = 0;
    this._size = { w: 1, h: 1, dpr: 1 };
    this._insets = { left: 0, right: 0, top: 0, bottom: 0 };

    this.state = {
      ready: false,
      layer: 'superficial',
      deepLoaded: false,
      selected: null,              // node id, or base id (= both sides)
      hovered: null,
      exercise: null,
      variation: null,
      highlights: new Map(),       // nodeId -> role
      isolation: null,             // {ids: Set<nodeId>, mode: 'fade'|'hide'}
      pulse: true,
      playback: null,              // {clip, playing, time, duration, progress, speed, phase}
    };

    // ---- renderer
    const r = (this.renderer = o.renderer || new THREE.WebGLRenderer({
      canvas: o.canvas, context: o.context, antialias: o.antialias !== false, alpha: true, powerPreference: 'high-performance',
    }));
    r.outputColorSpace = THREE.SRGBColorSpace;
    r.toneMapping = THREE.NeutralToneMapping;      // keeps the role colours as designed
    r.toneMappingExposure = 0.95;
    r.setClearColor(0x000000, 0);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(30, 1, 0.05, 40);
    this.rig = new OrbitRig(this.camera);
    const p = CAMERA_PRESETS[o.initialPreset || 'three_quarter'];
    this.rig.azimuth = THREE.MathUtils.degToRad(p.azimuth);
    this.rig.polar = THREE.MathUtils.degToRad(p.polar);

    // ---- light rig: follows the camera's azimuth so the model is always key-lit from the viewer's side
    // and rim-lit from behind, whichever way it is turned.
    const L = (this.lightRig = new THREE.Group());
    const key = new THREE.DirectionalLight(0xfff1e0, 2.2);
    key.position.set(-1.6, 2.4, 3.0);
    const fill = new THREE.DirectionalLight(0xbcd2ff, 0.42);
    fill.position.set(2.6, 0.6, 2.0);
    const rimA = new THREE.DirectionalLight(new THREE.Color(this.theme.rim), 1.6);
    rimA.position.set(-2.4, 2.2, -3.0);
    const rimB = new THREE.DirectionalLight(0xffffff, 1.3);
    rimB.position.set(2.6, 1.2, -2.6);
    L.add(key, fill, rimA, rimB);
    this.scene.add(L, new THREE.HemisphereLight(0xcfe0ff, 0x1c1410, 0.26));
    if (o.environment !== false) {
      try {
        const pmrem = new THREE.PMREMGenerator(r);
        this._envTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
        this.scene.environment = this._envTarget.texture;
        this.scene.environmentIntensity = 0.42;
        pmrem.dispose();
      } catch (e) {
        this.scene.environment = null;   // IBL is optional; direct lights carry the look
      }
    }

    // ---- soft contact shadow under the body (cheap: one quad, no shadow maps)
    const shadowMat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false,
      uniforms: { uOpacity: { value: 0.55 } },
      vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
      fragmentShader: 'varying vec2 vUv; uniform float uOpacity; void main(){ float d = length(vUv - 0.5) * 2.0; float a = smoothstep(1.0, 0.0, d); gl_FragColor = vec4(0.0, 0.0, 0.0, a * a * uOpacity); }',
    });
    this.shadow = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), shadowMat);
    this.shadow.rotation.x = -Math.PI / 2;
    this.shadow.scale.set(1.5, 1.1, 1);
    this.shadow.renderOrder = -1;
    this.scene.add(this.shadow);

    this._shared = { pulse: { value: 0 }, curvature: { value: 0.55 }, hatchFreq: { value: 1 / 9 }, rim: new THREE.Color(this.theme.rim) };
    if (this.capabilities.fibres && o.fibres !== false) {
      const size = o.fibreSize || 1024;
      this._shared.fibre = { value: createFibreTexture(size, size / 2, Math.min(4, r.capabilities?.getMaxAnisotropy?.() || 1)) };
      this._shared.fibreAmount = { value: 1 };
    }
    this._bulging = [];              // meshes with a centre line, see _bulge()
    this._colors = {};
    for (const k of ['primary', 'secondary', 'stabilizer', 'selected', 'hover', 'deep']) this._colors[k] = new THREE.Color(this.theme[k]);

    this._pickTarget = new THREE.WebGLRenderTarget(1, 1, { depthBuffer: true });
    this._pickPixel = new Uint8Array(4);
    this.mixer = null;
    this._action = null;
    this._tick = this._tick.bind(this);
  }

  // ------------------------------------------------------------------ events
  on(name, cb) {
    if (!this._listeners.has(name)) this._listeners.set(name, new Set());
    this._listeners.get(name).add(cb);
    return () => this._listeners.get(name)?.delete(cb);
  }

  _emit(name, payload) {
    const set = this._listeners.get(name);
    if (set) for (const cb of [...set]) cb(payload);
  }

  getState() {
    return this.state;
  }

  // ------------------------------------------------------------------ loading
  async _buffer(url, stage) {
    const a = this.o.assets;
    const onProgress = (loaded, total) => this._emit('progress', { stage, loaded, total });
    if (a.loadBuffer) return a.loadBuffer(url, onProgress);
    const res = await fetch(url);
    if (!res.ok) throw new Error(`Failed to load ${url}: HTTP ${res.status}`);
    const total = Number(res.headers.get('content-length')) || 0;
    if (!res.body || !res.body.getReader) return res.arrayBuffer();
    const reader = res.body.getReader();
    const chunks = [];
    let loaded = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      chunks.push(value);
      loaded += value.length;
      onProgress(loaded, total);
    }
    const out = new Uint8Array(loaded);
    let off = 0;
    for (const c of chunks) { out.set(c, off); off += c.length; }
    return out.buffer;
  }

  async _gltf(url, stage) {
    const loader = new GLTFLoader();
    if (this.o.assets.meshoptDecoder) loader.setMeshoptDecoder(this.o.assets.meshoptDecoder);
    const buf = await this._buffer(url, stage);
    return loader.parseAsync(buf, '');
  }

  _url(file) {
    const a = this.o.assets;
    return (a.resolve ? a.resolve(file) : a.baseUrl + file);
  }

  /** Load the base model (skeleton + superficial muscles). Deep layer and clips load on demand. */
  async load() {
    try {
      const lod = this.o.assets.lod || 'high';
      const gltf = await this._gltf(this._url(`body.${lod}.glb`), 'model');
      if (this._disposed) return;
      this.model = gltf.scene;
      this._adopt(this.model);
      this.scene.add(this.model);
      this.mixer = new THREE.AnimationMixer(this.model);
      this._restPose = new Map([...this._bones].map(([n, b]) => [n, { q: b.quaternion.clone(), p: b.position.clone() }]));
      this._measureRest(this._bulging);
      this._frameModel();
      this.state.ready = true;
      this._restyle();
      this._emit('ready', {});
      this.start();
    } catch (error) {
      this._emit('error', { error });
      throw error;
    }
  }

  /** Register a loaded GLB: bones, materials, pick ids, lookup tables. */
  _adopt(root) {
    root.traverse((n) => {
      if (n.isBone) this._bones.set(n.name, n);
      if (n.isMesh) this._adoptMesh(n);
    });
  }

  _adoptMesh(n) {
    n.frustumCulled = false;     // skinned bounds are only valid in the rest pose
    const kind = n.userData.fitnit_kind;
    if (kind === 'surface') {
      n.material = createMuscleMaterial(this._shared);
      n.userData.pickMaterial = createPickMaterial(0);   // occludes, but is not selectable
      this._surfaces.push(n);
    } else if (kind === 'muscle' || kind === 'connective') {
      const id = n.userData.fitnit_id || n.name;
      n.material = createMuscleMaterial(this._shared, { fibre: !!n.geometry.attributes.uv });
      if (n.userData.fitnit_line && this.o.bulge !== 0) this._addBulge(n);
      n.userData.pickIndex = this._pickIds.length;
      n.userData.pickMaterial = createPickMaterial(n.userData.pickIndex);
      this._pickIds.push(id);
      this._meshes.set(id, n);
    } else {
      n.material = createBoneMaterial();
      n.userData.pickMaterial = createPickMaterial(0);   // occludes, but is not selectable
      this.skeletonMesh = n;
    }
  }

  /** Remember how long a muscle's centre line is at rest. Called while the skeleton is in the neutral stance. */
  _addBulge(mesh) {
    // quantised meshes: the inverse bind matrices carry the scale back to metres
    const scale = mesh.skeleton.boneInverses[0].getMaxScaleOnAxis() || 1;
    mesh.userData.bulge = { line: mesh.userData.fitnit_line, half: Math.min(mesh.userData.fitnit_thickness || 0.01, 0.04) / 2, scale, rest: 0 };
    this._bulging.push(mesh);
  }

  _lineLength(mesh) {
    const bones = mesh.skeleton.bones;
    let len = 0;
    const line = mesh.userData.bulge.line;
    for (let i = 0; i < line.length; i++) {
      const q = line[i];
      _p.set(0, 0, 0);
      for (let k = 0; k < q.length; k += 5) _p.addScaledVector(_v.set(q[k + 2], q[k + 3], q[k + 4]).applyMatrix4(bones[q[k]].matrixWorld), q[k + 1]);
      if (i) len += _p.distanceTo(_q);
      _q.copy(_p);
    }
    return len;
  }

  /**
   * Muscle bulge: a belly that has shortened swells so that its volume stays the same (radius ~ 1 / sqrt(length)).
   * Runs only on frames where the pose changed; about 1,600 point transforms.
   */
  _bulge() {
    const amount = this.o.bulge ?? 1;
    for (const mesh of this._bulging) {
      if (!mesh.visible) continue;
      const b = mesh.userData.bulge;
      const k = Math.sqrt(b.rest / this._lineLength(mesh)) - 1;
      mesh.material.userData.u.uBulge.value = (Math.max(-0.12, Math.min(0.28, k)) * b.half * amount) / b.scale;
    }
  }

  /** Rest lengths for the bulge, from the pose the files are stored in (the neutral stance). */
  _measureRest(meshes) {
    if (!meshes.length) return;
    const saved = [];
    for (const [name, bone] of this._bones) {
      const r = this._restPose.get(name);
      saved.push([bone, bone.quaternion.clone(), bone.position.clone()]);
      if (r) { bone.quaternion.copy(r.q); bone.position.copy(r.p); }
    }
    this.model.updateMatrixWorld(true);
    for (const m of meshes) m.userData.bulge.rest = this._lineLength(m);
    for (const [bone, q, p] of saved) { bone.quaternion.copy(q); bone.position.copy(p); }
    this.model.updateMatrixWorld(true);
  }

  /**
   * The meshes that draw these node ids: [{node, via}]. via is null when the node has its own mesh. A muscle the
   * asset cannot show (a deep muscle on a single-surface body) is drawn on its stand-in from muscles.json
   * (muscle.standIn), same side, with via = the muscle's node id; the renderer gives those the deep style. A
   * muscle without a stand-in draws nothing.
   */
  _targets(nodeIds) {
    const out = [];
    for (const n of nodeIds) {
      if (this._meshes.has(n)) { out.push({ node: n, via: null }); continue; }
      const m = this.muscleDb.get(n);
      const s = m && m.standIn && this.muscleDb.get(m.standIn);
      if (!s) continue;
      const side = this.muscleDb.sideOf(n);
      const cand = s.paired ? (side === 'left' || side === 'right' ? [`${s.id}_${side}`] : this.muscleDb.nodeIds(s.id)) : [s.id];
      for (const c of cand) if (this._meshes.has(c)) out.push({ node: c, via: n });
    }
    return out;
  }

  /** Node ids of the meshes that draw these node ids (own meshes and stand-ins alike). */
  _drawn(nodeIds) {
    return [...new Set(this._targets(nodeIds).map((t) => t.node))];
  }

  /**
   * How the current highlights are drawn, one entry per highlighted node id:
   * {id, role, drawn: 'mesh'|'cover'|'none', on: node ids lit, cover, relation, label}. Apps use it to list
   * deep muscles as "Rhomboid major (deep, under Trapezius, middle part)" next to the model.
   */
  describeHighlights() {
    const db = this.muscleDb;
    const out = [];
    for (const [id, role] of this.state.highlights) {
      const p = db.placement(id);
      const own = this._meshes.has(id);
      const on = this._drawn([id]);
      const drawn = own ? 'mesh' : on.length ? 'cover' : (p && p.drawn === 'mesh' ? 'mesh' : 'none');
      out.push({ id, role, drawn, on, cover: own ? null : p?.cover ?? null, relation: own ? null : p?.relation ?? null, label: db.label(id) });
    }
    return out;
  }

  _frameModel() {
    const box = new THREE.Box3();
    for (const m of this.muscleDb.muscles) {
      for (const g of Object.values(m.geometry || {})) {
        box.expandByPoint(_v.fromArray(g.min));
        box.expandByPoint(_v.fromArray(g.max));
      }
    }
    if (box.isEmpty()) box.setFromObject(this.model);
    // a standing figure is tall and thin: its bounding sphere over-estimates what must fit
    this._restBounds = { center: box.getCenter(new THREE.Vector3()), radius: (box.getSize(_v).length() / 2) * 0.9 };
    this.shadow.position.set(this._restBounds.center.x, box.min.y + 0.002, this._restBounds.center.z);
    this._applyHome(false);
  }

  _applyHome(animate) {
    const b = this._clipBounds || this._restBounds;
    if (!b) return;
    const dist = this._fit(b.radius);
    this.rig.setHome(b.center, dist, this._homePreset || this.o.initialPreset || 'three_quarter');
    this.rig.maxDistance = dist * 2.2;
    if (animate) this.rig.reset(0.8);
    else { this.rig.target.copy(b.center); this.rig.distance = dist; this.rig.dirty = true; }
    this._needsRender = true;
  }

  async _ensureDeep() {
    if (this.state.deepLoaded || !this.capabilities.deep) return;
    if (!this._deepPromise) {
      this._deepPromise = (async () => {
        const lod = this.o.assets.lod || 'high';
        const gltf = await this._gltf(this._url(`deep.${lod}.glb`), 'deep');
        if (this._disposed) return;
        // The deep file carries its own copy of the armature. Re-bind every mesh to the live skeleton by
        // bone name so both layers are driven by the same bones and the same animation.
        const meshes = [];
        gltf.scene.traverse((n) => { if (n.isSkinnedMesh) meshes.push(n); });
        const rebound = new Map();
        for (const mesh of meshes) {
          let skel = rebound.get(mesh.skeleton);
          if (!skel) {
            const bones = mesh.skeleton.bones.map((b) => this._bones.get(b.name));
            if (bones.some((b) => !b)) throw new Error('deep layer: skeleton does not match the base model');
            skel = new THREE.Skeleton(bones, mesh.skeleton.boneInverses.map((m) => m.clone()));
            rebound.set(mesh.skeleton, skel);
          }
          const group = mesh.userData.fitnit_group;
          const parent = (group && this.model.getObjectByName(`group_${group}`)) || this.model;
          parent.add(mesh);
          mesh.bind(skel, mesh.bindMatrix);
          this._adoptMesh(mesh);
        }
        this._measureRest(meshes.filter((m) => m.userData.bulge));
        this.state.deepLoaded = true;
      })();
    }
    return this._deepPromise;
  }

  // ------------------------------------------------------------------ public API
  /** Select a muscle by node id (one side) or base id (both sides). null clears. */
  selectMuscle(id, { focus = false } = {}) {
    const next = id && this.muscleDb.has(id) ? id : null;
    if (next) {
      const m = this.muscleDb.get(next);
      if (m.layer === 'deep' && this.state.layer === 'superficial' && this.capabilities.deep) this.setBodyLayer('all');
    }
    this.state.selected = next;
    this._restyle();
    this._emit('select', { id: next, base: next ? this.muscleDb.baseOf(next) : null });
    if (next && focus) this.focusOn(next);
    return next;
  }

  hoverMuscle(id) {
    const next = id && this.muscleDb.has(id) ? id : null;
    if (next === this.state.hovered) return;
    this.state.hovered = next;
    this._restyle();
    this._emit('hover', { id: next });
  }

  /**
   * Highlight muscles with roles.
   * @param {string[]|Map<string,string>|Object<string,string>} ids  base or node ids
   * @param {string|string[]} [roles='primary']  one role for all, or one per id
   */
  highlightMuscles(ids, roles = 'primary') {
    const map = new Map();
    const put = (id, role) => {
      if (!ROLES.includes(role)) throw new Error(`Unknown role "${role}"`);
      for (const n of this.muscleDb.nodeIds(id)) map.set(n, role);
    };
    if (ids instanceof Map) ids.forEach((role, id) => put(id, role));
    else if (Array.isArray(ids)) ids.forEach((id, i) => put(id, Array.isArray(roles) ? roles[i] : roles));
    else if (ids && typeof ids === 'object') Object.entries(ids).forEach(([id, role]) => put(id, role));
    this.state.highlights = map;
    if (this.capabilities.deep && [...map.keys()].some((n) => this.muscleDb.get(n)?.layer === 'deep') && this.state.layer === 'superficial') {
      this._ensureDeep().then(() => { if (!this._disposed) { this._restyle(); this._emit('highlights', { map: this.state.highlights, items: this.describeHighlights() }); } })
        .catch((error) => this._emit('error', { error }));
    }
    this._restyle();
    this._emit('highlights', { map, items: this.state.ready ? this.describeHighlights() : [] });
    return map;
  }

  clearHighlights() {
    this.state.exercise = this.state.variation = null;
    return this.highlightMuscles([]);
  }

  /**
   * Show an exercise: highlight its muscles by role and (optionally) play its clip.
   * @param {string|null} id
   * @param {{variation?: string|null, play?: boolean, camera?: boolean}} [opt]
   */
  async setExercise(id, { variation = null, play = true, camera = true } = {}) {
    const ex = id ? this.exerciseDb.get(id) : null;
    if (!ex) {
      this.state.exercise = this.state.variation = null;
      this.highlightMuscles([]);
      this._clipBounds = null;
      this._homePreset = null;
      this._emit('exercise', { id: null, variation: null });
      this.resetPose();
      if (camera) this._applyHome(true);
      return null;
    }
    const changed = this.state.exercise !== ex.id;
    this.state.exercise = ex.id;
    this.state.variation = variation;
    this.highlightMuscles(this.exerciseDb.highlights(ex.id, variation));
    this._emit('exercise', { id: ex.id, variation });
    const meta = this.exerciseDb.clip(ex.id);
    if (changed) {
      this._clipBounds = meta && meta.bounds ? { center: new THREE.Vector3().fromArray(meta.bounds.center), radius: meta.bounds.radius } : null;
      this._homePreset = ex.camera || null;
      if (camera) this._applyHome(true);
      if (ex.clip && play) await this.playAnimation(ex.clip);
      else if (!ex.clip) this.resetPose();
    }
    return ex;
  }

  async _clip(clipId) {
    if (!this._clipCache.has(clipId)) {
      const base = this.o.assets.clipsUrl || `${this.o.assets.baseUrl}clips/`;
      const url = this.o.assets.resolve ? this.o.assets.resolve(`clips/${clipId}.glb`) : `${base}${clipId}.glb`;
      this._clipCache.set(clipId, this._gltf(url, 'clip').then((g) => {
        const clip = g.animations[0];
        if (!clip) throw new Error(`Clip "${clipId}" has no animation`);
        clip.name = clipId;
        return clip;
      }));
    }
    return this._clipCache.get(clipId);
  }

  /** Play an animation clip by id (any GLB in the clips folder that targets this skeleton's bone names). */
  async playAnimation(clipId, { loop = true, speed, fade = 0.35 } = {}) {
    let clip;
    try {
      clip = await this._clip(clipId);
    } catch (error) {
      this._clipCache.delete(clipId);
      this._emit('error', { error });
      return false;
    }
    if (this._disposed) return false;
    const action = this.mixer.clipAction(clip);
    action.reset();
    action.setLoop(loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
    action.clampWhenFinished = true;
    action.timeScale = speed ?? this.state.playback?.speed ?? 1;
    action.paused = false;
    if (this._previous && this._previous !== action) this._previous.stop();   // at most two clips blend
    this._previous = this._action && this._action !== action ? this._action : null;
    if (this._previous) this._previous.fadeOut(fade);
    action.fadeIn(fade).play();
    this._action = action;
    this._clipMeta = (this.o.data.clips || []).find((c) => c.id === clipId) || null;
    this.state.playback = { clip: clipId, playing: true, time: 0, duration: clip.duration, progress: 0, speed: action.timeScale, phase: null };
    this._emit('playback', this.state.playback);
    this._needsRender = true;
    return true;
  }

  pause() {
    if (!this._action) return;
    this._action.paused = true;
    this.state.playback.playing = false;
    this._emit('playback', this.state.playback);
  }

  resume() {
    if (!this._action) return;
    this._action.paused = false;
    this.state.playback.playing = true;
    this._emit('playback', this.state.playback);
    this._needsRender = true;
  }

  togglePlay() {
    if (this.state.playback?.playing) this.pause();
    else this.resume();
  }

  /** Scrub to a fraction (0..1) of the current clip. Works while paused. */
  seek(fraction) {
    if (!this._action) return;
    const d = this._action.getClip().duration;
    if (this._previous) { this._previous.stop(); this._previous = null; }
    this._action.stopFading().setEffectiveWeight(1);      // scrubbing shows the clip's own pose, not a cross-fade into it
    this._action.time = THREE.MathUtils.clamp(fraction, 0, 1) * d * 0.9999;
    this.mixer.update(0);
    this._syncPlayback();
    this._needsRender = true;
  }

  /** Playback rate; 0.25 = slow motion. */
  setSpeed(speed) {
    const s = THREE.MathUtils.clamp(speed, 0.05, 3);
    if (this._action) this._action.timeScale = s;
    if (this.state.playback) {
      this.state.playback.speed = s;
      this._emit('playback', this.state.playback);
    }
  }

  /** Stop any animation and return to the neutral anatomical pose. */
  resetPose() {
    if (this.mixer) this.mixer.stopAllAction();
    this._action = this._previous = null;
    this._clipMeta = null;
    this.state.playback = null;
    this._emit('playback', null);
    this._needsRender = true;
  }

  /** 'superficial' | 'deep' | 'all'. The deep layer is fetched the first time it is needed. */
  async setBodyLayer(layer) {
    if (!LAYERS.includes(layer)) throw new Error(`Unknown layer "${layer}"`);
    if (!this.capabilities.deep) {   // single-layer body: everything is always shown; nothing to load
      this.state.layer = 'superficial';
      this._emit('layer', { layer: 'superficial', loading: false });
      this._restyle();
      return;
    }
    this.state.layer = layer;
    this._emit('layer', { layer, loading: layer !== 'superficial' && !this.state.deepLoaded });
    if (layer !== 'superficial') {
      await this._ensureDeep();
      if (this._disposed) return;
      this._emit('layer', { layer, loading: false });
    }
    this._restyle();
  }

  /**
   * Isolate muscles: everything else fades (default) or hides.
   * @param {string[]} ids base/node ids, or a group id via isolateGroup()
   */
  isolate(ids, { mode = 'fade' } = {}) {
    const nodes = new Set(this.muscleDb.expand(ids));
    this.state.isolation = nodes.size ? { ids: nodes, mode } : null;
    if (this.capabilities.deep && [...nodes].some((n) => this.muscleDb.get(n)?.layer === 'deep') && this.state.layer === 'superficial') this.setBodyLayer('all');
    this._restyle();
    this._emit('isolate', this.state.isolation);
  }

  isolateGroup(group, opt) {
    this.isolate(this.muscleDb.inGroup(group).map((m) => m.id), opt);
  }

  /** Fade/hide everything that is not highlighted by the current exercise. */
  isolateHighlighted(opt) {
    this.isolate([...this.state.highlights.keys()], opt);
  }

  clearIsolation() {
    this.state.isolation = null;
    this._restyle();
    this._emit('isolate', null);
  }

  setPulse(on) {
    this.state.pulse = !!on;
    this._needsRender = true;
  }

  setAutoRotate(radPerSec) {
    this.rig.autoRotate = radPerSec || 0;
    this._needsRender = true;
  }

  resetView() {
    this._applyHome(true);
    this._emit('camera', { preset: 'home' });
  }

  /**
   * Turn to a preset view and frame the whole body (or the current clip's bounds). A close-up from focusOn()
   * or the user's zoom and pan are left behind: the preset's framing replaces them.
   */
  setCameraPreset(name, { duration = 0.7 } = {}) {
    if (!CAMERA_PRESETS[name]) throw new Error(`Unknown camera preset "${name}"`);
    const b = this._clipBounds || this._restBounds;
    const framing = b ? { target: b.center, distance: this._fit(b.radius) } : null;
    if (framing) this.rig.maxDistance = Math.max(this.rig.maxDistance, framing.distance * 2.2);
    this.rig.setPreset(name, duration, framing);
    this._userMovedCamera = false;
    this._emit('camera', { preset: name });
    this._needsRender = true;
  }

  /** Turn and zoom the camera to a muscle, as it is posed right now (mid-clip too). */
  focusOn(id) {
    const m = this.muscleDb.get(id);
    if (!m) return;
    const side = this.muscleDb.sideOf(id);
    const ids = side && side !== 'center' ? [id] : this.muscleDb.nodeIds(m.id);
    const nodes = this._drawn(ids);
    const box = this._posedBox(nodes);
    let one;
    if (!box.isEmpty()) {
      one = this._posedBox(nodes.slice(0, 1)).getCenter(new THREE.Vector3());
    } else {                               // nothing drawn for it: the rest-pose geometry from muscles.json
      if (!m.geometry) return;
      const geos = side && m.geometry[side] ? [m.geometry[side]] : Object.values(m.geometry);
      geos.forEach((g) => { box.expandByPoint(_v.fromArray(g.min)); box.expandByPoint(_v.fromArray(g.max)); });
      one = new THREE.Vector3().fromArray(geos[0].centroid);
    }
    const center = box.getCenter(new THREE.Vector3());
    const radius = Math.max(0.16, box.getSize(_v).length() / 2);
    // look from outside the body: from its vertical axis (through the hips) out through the muscle; a muscle on
    // both sides is seen from the front or the back
    const axis = new THREE.Vector3();
    const hips = this._bones.get('Hips');
    if (hips) hips.getWorldPosition(axis);
    else axis.copy(this._restBounds.center);
    const az = nodes.length > 1 || (!nodes.length && Object.keys(m.geometry || {}).length > 1 && !(side && side !== 'center'))
      ? (one.z >= axis.z ? 0 : Math.PI) : Math.atan2(one.x - axis.x, one.z - axis.z);
    this.rig.animateTo({ target: center, distance: Math.min(this._fit(radius * 2.1), this.rig.maxDistance), azimuth: az, polar: THREE.MathUtils.degToRad(82) });
    this._needsRender = true;
  }

  /** World-space box of these meshes in their current pose (sampled vertices, skinning applied). */
  _posedBox(nodes) {
    const box = new THREE.Box3();
    if (!nodes.length || !this.model) return box;
    this.model.updateMatrixWorld(true);
    for (const n of nodes) {
      const mesh = this._meshes.get(n);
      if (!mesh) continue;
      mesh.skeleton?.update();
      const pos = mesh.geometry.attributes.position;
      const step = Math.max(1, Math.floor(pos.count / 400));
      for (let i = 0; i < pos.count; i += step) {
        mesh.getVertexPosition(i, _v);
        box.expandByPoint(mesh.localToWorld(_v));
      }
    }
    return box;
  }

  /**
   * GPU pick: which muscle is under a point? x/y in CSS pixels relative to the canvas' top-left.
   * @returns {string|null} node id
   */
  pick(x, y) {
    if (!this.state.ready) return null;
    const { w, h, dpr } = this._size;
    const r = this.renderer;
    const cam = this.camera;
    const off = this._offset();
    cam.setViewOffset(Math.round(w * dpr), Math.round(h * dpr), Math.floor((x + off.x) * dpr), Math.floor((y + off.y) * dpr), 1, 1);
    const swapped = [];
    this.model.traverse((n) => {
      if (n.isMesh && n.userData.pickMaterial && n.visible) {
        swapped.push(n, n.material);
        n.material = n.userData.pickMaterial;
      }
    });
    const shadowVisible = this.shadow.visible;
    this.shadow.visible = false;
    const prevTarget = r.getRenderTarget();
    const prevClear = r.getClearColor(new THREE.Color());
    const prevAlpha = r.getClearAlpha();
    const env = this.scene.environment;
    this.scene.environment = null;
    r.setRenderTarget(this._pickTarget);
    r.setClearColor(0x000000, 1);
    r.clear();
    r.render(this.scene, cam);
    r.readRenderTargetPixels(this._pickTarget, 0, 0, 1, 1, this._pickPixel);
    r.setRenderTarget(prevTarget);
    r.setClearColor(prevClear, prevAlpha);
    this.scene.environment = env;
    this.shadow.visible = shadowVisible;
    for (let i = 0; i < swapped.length; i += 2) swapped[i].material = swapped[i + 1];
    this._applyProjection();
    const px = this._pickPixel;
    const index = (px[0] << 16) | (px[1] << 8) | px[2];
    this._needsRender = true;
    return this._pickIds[index] || null;
  }

  /** Viewport size in CSS pixels. */
  setSize(w, h, dpr = 1) {
    const max = this.o.maxPixelRatio || 2;
    this._size = { w: Math.max(1, w), h: Math.max(1, h), dpr: Math.min(dpr, max) };
    this.renderer.setPixelRatio(this._size.dpr);
    this._shared.hatchFreq.value = 1 / (9 * this._size.dpr);   // deep-style stripes every 9 CSS pixels
    this.renderer.setSize(this._size.w, this._size.h, false);
    this.camera.aspect = this._size.w / this._size.h;
    this._applyProjection();
    if (this.state.ready && !this._userMovedCamera) this._applyHome(false);
    this._needsRender = true;
  }

  /**
   * Parts of the canvas covered by UI, in CSS pixels. The model is framed and centred in what is left.
   * @param {{left?: number, right?: number, top?: number, bottom?: number}} insets
   */
  setInsets(insets) {
    this._insets = { left: 0, right: 0, top: 0, bottom: 0, ...insets };
    this._applyProjection();
    if (this.state.ready && !this._userMovedCamera) this._applyHome(false);
    this._needsRender = true;
  }

  _offset() {
    const i = this._insets;
    return { x: -(i.left - i.right) / 2, y: -(i.top - i.bottom) / 2 };
  }

  _applyProjection() {
    const { w, h } = this._size;
    const o = this._offset();
    if (o.x || o.y) this.camera.setViewOffset(w, h, o.x, o.y, w, h);
    else this.camera.clearViewOffset();
    this.camera.updateProjectionMatrix();
  }

  _fit(radius) {
    const { w, h } = this._size;
    const i = this._insets;
    return this.rig.distanceFor(radius, Math.max(40, w - i.left - i.right) / h, Math.max(40, h - i.top - i.bottom) / h);
  }

  /** Tell the engine the user moved the camera (adapters call this), so resizes stop re-framing. */
  noteUserCamera() {
    this._userMovedCamera = true;
    this._needsRender = true;
  }

  // ------------------------------------------------------------------ rendering
  /** Resolve state -> per-muscle uniforms. Cheap: a few hundred uniform writes, no allocations per muscle. */
  _restyle() {
    const s = this.state;
    const db = this.muscleDb;
    const rank = (r) => ROLES.indexOf(r);
    // selection and hover: own mesh, or drawn on a cover (deep style)
    const selected = new Map();     // node -> true when selected through a cover
    if (s.selected) for (const t of this._targets(db.nodeIds(s.selected))) selected.set(t.node, !!t.via || selected.get(t.node) === true);
    const hovered = s.hovered ? new Set(this._drawn(db.nodeIds(s.hovered))) : null;
    const anyHighlight = s.highlights.size > 0;
    // roles as drawn: a muscle with its own mesh takes its role (best role wins); a muscle without one marks its
    // stand-in with a deep role, drawn as hatching over whatever the stand-in shows itself
    const roles = new Map();
    const deepRoles = new Map();
    for (const [id, role] of s.highlights) {
      for (const t of this._targets([id])) {
        const map = t.via ? deepRoles : roles;
        const prev = map.get(t.node);
        if (!prev || rank(role) < rank(prev)) map.set(t.node, role);
      }
    }
    const isolated = s.isolation ? new Set(this._drawn([...s.isolation.ids])) : null;
    const oneLayer = !this.capabilities.deep;
    for (const [id, mesh] of this._meshes) {
      const m = db.get(id);
      const layerOk = oneLayer || s.layer === 'all' || m.layer === s.layer;
      const isSel = selected.has(id);
      const selViaCover = isSel && selected.get(id);
      const isHover = !!hovered && hovered.has(id);
      const role = roles.get(id);
      // an exercise's own primary muscle keeps its primary look even if a deep muscle is drawn on it
      const deepRole = role === 'primary' ? null : deepRoles.get(id);
      const outside = isolated && !isolated.has(id);
      // a deep muscle at work shows through the muscles above it while only the surface is displayed
      const through = !layerOk && !isSel && !!(role || deepRole) && s.layer === 'superficial' && !outside;
      let visible = layerOk || isSel || through;
      if (outside && s.isolation.mode === 'hide' && !isSel) visible = false;
      mesh.visible = visible;
      if (!visible) continue;
      const st = { rim: 0.16, dim: 0, opacity: 1, color: null, hatch: null };
      if (isSel && !selViaCover) Object.assign(st, { color: this._colors.selected, tint: 0.8, glow: 0.42, pulse: 0.25, rim: 1.0 });
      else if (role) Object.assign(st, { color: this._colors[role], tint: ROLE_STYLE[role].tint, glow: ROLE_STYLE[role].glow, pulse: s.pulse ? ROLE_STYLE[role].pulse : 0, rim: 0.3 });
      else if (deepRole || selViaCover) st.dim = 0.55;
      else if (anyHighlight) st.dim = 0.9;
      if (selViaCover) Object.assign(st, { hatch: this._colors.selected, hatchAmount: 0.95, rim: 0.8 });
      else if (deepRole) Object.assign(st, { hatch: this._colors.deep, hatchAmount: ROLE_STYLE[deepRole].hatch, rim: Math.max(st.rim, 0.3) });
      if (isHover && !isSel) {
        st.rim = 0.85;
        if (!st.color && !st.hatch) Object.assign(st, { color: this._colors.hover, tint: 0.16, glow: 0.05, pulse: 0 });
      }
      if (outside && !isSel) Object.assign(st, { opacity: role || deepRole ? 0.35 : 0.07, dim: 1 });
      if (through) { Object.assign(st, { through: true, opacity: THROUGH[role || deepRole], rim: 0.35 }); mesh.userData.through = THROUGH[role || deepRole]; } else mesh.userData.through = 0;
      mesh.renderOrder = through ? 3 : st.opacity < 1 ? 2 : 0;
      applyMuscleState(mesh.material, st);
    }
    for (const mesh of this._surfaces) {   // hands, groin, unlabelled skin: dim and fade with everything else
      const st = { rim: 0.16, dim: anyHighlight ? 0.9 : 0, opacity: 1, color: null };
      if (s.isolation) Object.assign(st, { opacity: 0.07, dim: 1 });
      mesh.visible = !(s.isolation && s.isolation.mode === 'hide');
      mesh.renderOrder = st.opacity < 1 ? 2 : 0;
      applyMuscleState(mesh.material, st);
    }
    if (this.skeletonMesh) {
      const ghost = s.isolation && s.isolation.mode === 'fade';
      const mat = this.skeletonMesh.material;
      this.skeletonMesh.visible = !(s.isolation && s.isolation.mode === 'hide');
      mat.transparent = !!ghost;
      mat.opacity = ghost ? 0.18 : 1;
      mat.color.setScalar(anyHighlight ? 0.62 : 1);
      mat.depthWrite = !ghost;
      mat.needsUpdate = true;
    }
    this._needsRender = true;
  }

  /**
   * Deep muscles that glow through the surface fade out when they are on the far side of the body, so that the back's
   * do not shine through the belly.
   */
  _fadeThrough() {
    for (const mesh of this._meshes.values()) {
      if (!mesh.userData.through || !mesh.visible) continue;
      const line = mesh.userData.fitnit_line;
      const hips = this._bones.get('Hips');
      if (!line || !hips) continue;
      const q = line[line.length >> 1];
      const bone = mesh.skeleton.bones[q[0]];
      _p.set(q[2], q[3], q[4]).applyMatrix4(bone.matrixWorld);
      // outwards from the axis of the body part the muscle sits on
      _q.setFromMatrixPosition(bone.matrixWorld);
      _v.set(0, 1, 0).transformDirection(bone.matrixWorld);
      const along = _p.clone().sub(_q).dot(_v);
      _p.sub(_q).addScaledVector(_v, -along);
      const depth = _p.length();
      _v.copy(this.camera.position).sub(_q).normalize();
      const facing = depth < 0.012 ? 1 : _p.normalize().dot(_v);
      mesh.material.opacity = mesh.userData.through * THREE.MathUtils.smoothstep(facing, -0.35, 0.3);
    }
  }

  _syncPlayback() {
    const pb = this.state.playback;
    if (!pb || !this._action) return;
    const d = this._action.getClip().duration;
    pb.duration = d;
    pb.time = this._action.time % d;
    pb.progress = d > 0 ? pb.time / d : 0;
    let phase = null;
    for (const ph of this._clipMeta?.phases || []) {
      if (pb.progress >= ph.start && pb.progress < ph.end) { phase = ph.type; break; }
    }
    pb.phase = phase;
    this._emit('playback', pb);
  }

  start() {
    if (this._raf || this._disposed) return;
    this._last = 0;
    this._raf = requestAnimationFrame(this._tick);
  }

  stop() {
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = 0;
  }

  _tick(now) {
    if (this._disposed) return;
    this._raf = requestAnimationFrame(this._tick);
    const dt = this._last ? Math.min(0.1, (now - this._last) / 1000) : 0;
    this._last = now;
    this.update(dt, now / 1000);
  }

  /** Advance and (if anything changed) render one frame. Exposed for adapters that drive their own loop. */
  update(dt, time = 0) {
    const s = this.state;
    let render = this._needsRender;
    const playing = this._action && !this._action.paused;
    if (this.mixer && (playing || this._fading(dt))) {
      this.mixer.update(dt);
      this._syncPlayback();
      render = true;
    }
    // pulse: follows the rep phase while a clip plays, otherwise a slow breath
    const wantsPulse = s.pulse && (s.highlights.size > 0 || s.selected);
    if (wantsPulse) {
      const target = playing && s.playback?.phase ? PHASE_PULSE[s.playback.phase] ?? 0.5 : 0.5 + 0.5 * Math.sin(time * 2.2);
      const p = this._shared.pulse;
      const next = playing ? p.value + (target - p.value) * Math.min(1, dt * 6) : target;
      if (Math.abs(next - p.value) > 1e-3) { p.value = next; render = true; }
    }
    if (this.rig.update(dt)) render = true;
    if (!render) return false;
    this.lightRig.rotation.y = this.rig.azimuth;
    this.model?.updateMatrixWorld();
    if (this._bulging.length) this._bulge();
    this._fadeThrough();
    const hips = this._bones.get('Hips');
    if (hips) {
      hips.getWorldPosition(_v);
      this.shadow.position.x = _v.x;
      this.shadow.position.z = _v.z;
    }
    this.renderer.render(this.scene, this.camera);
    if (this.o.onAfterRender) this.o.onAfterRender();   // expo-gl presents the frame here (gl.endFrameEXP)
    this._needsRender = false;
    if (s.selected) this._emitLabel();
    return true;
  }

  _fading() {
    return this.mixer && this.mixer._nActiveActions > 0 && this._action && this._action.getEffectiveWeight() < 1;
  }

  /** Screen-space anchor for the selected muscle's label (follows the animated mesh). */
  _emitLabel() {
    const s = this.state;
    const nodes = this._drawn(this.muscleDb.nodeIds(s.selected)).filter((n) => this._meshes.get(n)?.visible);
    if (!nodes.length) return this._emit('frame', { label: null });
    // prefer the side facing the camera
    let best = null;
    for (const n of nodes) {
      const mesh = this._meshes.get(n);
      if (mesh.userData.anchorIndex === undefined) mesh.userData.anchorIndex = this._anchorIndex(mesh);
      mesh.getVertexPosition(mesh.userData.anchorIndex, _v);
      mesh.localToWorld(_v);
      const d = _v.distanceToSquared(this.camera.position);
      if (!best || d < best.d) best = { d, x: _v.x, y: _v.y, z: _v.z, id: n };
    }
    _v.set(best.x, best.y, best.z).project(this.camera);
    this._emit('frame', { label: { id: best.id, x: (_v.x * 0.5 + 0.5) * this._size.w, y: (-_v.y * 0.5 + 0.5) * this._size.h, visible: _v.z < 1 } });
  }

  _anchorIndex(mesh) {
    // vertex nearest the mesh's own centroid, in bind space (the bind pose need not be the displayed rest pose)
    const pos = mesh.geometry.attributes.position;
    if (!pos.count) return 0;
    const c = { x: 0, y: 0, z: 0 };
    const step = Math.max(1, Math.floor(pos.count / 400));
    let k = 0;
    for (let i = 0; i < pos.count; i += step, k++) { c.x += pos.getX(i); c.y += pos.getY(i); c.z += pos.getZ(i); }
    c.x /= k; c.y /= k; c.z /= k;
    let best = 0;
    let bestD = Infinity;
    for (let i = 0; i < pos.count; i += step) {
      _v.fromBufferAttribute(pos, i);
      const d = _v.distanceToSquared(c);
      if (d < bestD) { bestD = d; best = i; }
    }
    return best;
  }

  /** Free every GPU resource. The canvas/context is owned by the adapter. */
  dispose() {
    this._disposed = true;
    this.stop();
    if (this.mixer) this.mixer.stopAllAction();
    this.scene.traverse((n) => {
      if (!n.isMesh) return;
      n.geometry?.dispose();
      n.material?.dispose();
      n.userData.pickMaterial?.dispose();
    });
    for (const m of this._meshes.values()) m.skeleton?.dispose();
    this._envTarget?.dispose();
    this._shared.fibre?.value.dispose();
    this._pickTarget.dispose();
    this.renderer.dispose();
    this._listeners.clear();
    this._meshes.clear();
  }
}
