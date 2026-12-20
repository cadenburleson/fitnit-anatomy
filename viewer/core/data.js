// Muscle + exercise databases. Pure data logic: no three.js, no DOM, so it runs
// unchanged in the browser, in React Native, and in Node tests.
//
// IDs
//   base id   "biceps_brachii_long_head"          (one anatomical muscle / named part)
//   node id   "biceps_brachii_long_head_left"     (one selectable mesh in the GLB)
// Midline structures (diaphragm, linea alba) have a single node whose id is the base id.

export const ROLES = ['primary', 'secondary', 'stabilizer'];
export const SIDES = ['left', 'right'];

const norm = (s) => String(s || '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, ' ').trim();

export class MuscleDatabase {
  /** @param {object} json data/muscles.json */
  constructor(json) {
    this.version = json.version;
    this.groups = json.groups;
    this.attribution = json.attribution || [];
    this.muscles = json.muscles;
    this.byId = new Map(this.muscles.map((m) => [m.id, m]));
    this.nodeToBase = new Map();
    for (const m of this.muscles) for (const n of this.nodeIds(m.id)) this.nodeToBase.set(n, m.id);
    this._index = this.muscles.map((m) => ({ m, text: norm([m.name, m.commonName, m.id.replace(/_/g, ' '), m.group, m.region, ...(m.actions || [])].join(' ')) }));
  }

  /** Muscle record for a base id or a node id. */
  get(id) {
    return this.byId.get(id) || this.byId.get(this.nodeToBase.get(id)) || null;
  }

  has(id) {
    return this.byId.has(id) || this.nodeToBase.has(id);
  }

  /** Base id for a node id (or the id itself if it already is a base id). */
  baseOf(id) {
    return this.byId.has(id) ? id : this.nodeToBase.get(id) || null;
  }

  /** "left" | "right" | "center" | null (null = a base id of a paired muscle: both sides). */
  sideOf(id) {
    const m = this.get(id);
    if (!m) return null;
    if (!m.paired) return 'center';
    if (id === m.id) return null;
    return id.endsWith('_left') ? 'left' : 'right';
  }

  /** All node ids for a base id; a node id maps to itself. */
  nodeIds(id) {
    const m = this.byId.get(id);
    if (!m) return this.nodeToBase.has(id) ? [id] : [];
    return m.paired ? SIDES.map((s) => `${m.id}_${s}`) : [m.id];
  }

  /** Expand a mixed list of base/node ids to node ids (deduplicated, order kept). */
  expand(ids) {
    const out = new Set();
    for (const id of ids || []) for (const n of this.nodeIds(id)) out.add(n);
    return [...out];
  }

  inGroup(group) {
    return this.muscles.filter((m) => m.group === group);
  }

  /** Muscles covered by one of Fitnit's region slugs (abs, chest, deltoids, ...). */
  inRegion(slug) {
    return this.muscles.filter((m) => m.region === slug);
  }

  onLayer(layer) {
    return this.muscles.filter((m) => m.layer === layer);
  }

  /** Ranked text search over names, common names, group and actions. */
  search(query, limit = 12) {
    const q = norm(query);
    if (!q) return [];
    const terms = q.split(' ');
    const hits = [];
    for (const { m, text } of this._index) {
      if (!terms.every((t) => text.includes(t))) continue;
      const name = norm(m.name);
      const common = norm(m.commonName);
      let score = 0;
      if (name.startsWith(q) || common.startsWith(q)) score += 4;
      if (name.includes(q) || common.includes(q)) score += 2;
      if (m.layer === 'superficial') score += 1;
      if (m.kind === 'muscle') score += 0.5;
      hits.push({ m, score });
    }
    return hits.sort((a, b) => b.score - a.score || a.m.name.localeCompare(b.m.name)).slice(0, limit).map((h) => h.m);
  }

  /**
   * Where a muscle is drawn on the loaded body. Bodies with one surface layer cannot show deep muscles; those are
   * drawn on the muscle that covers them, in the viewer's deep style (muscles.json: mesh, standIn,
   * standInRelation).
   *   drawn 'mesh'   the muscle has its own mesh
   *         'cover'  it is drawn on `cover`: relation 'under' (cover lies over it) or 'beside' (the nearest
   *                  visible surface; it is not modelled separately)
   *         'none'   no surface is lit; name it in text only
   * `note` is the short text the viewer appends to labels, e.g. "deep, under Trapezius, middle part".
   * @returns {{id: string, drawn: 'mesh'|'cover'|'none', cover: string|null, relation: 'under'|'beside'|null, note: string}|null}
   */
  placement(id) {
    const m = this.get(id);
    if (!m) return null;
    if (m.mesh !== false) return { id: m.id, drawn: 'mesh', cover: null, relation: null, note: '' };
    const c = m.standIn ? this.byId.get(m.standIn) : null;
    if (!c) return { id: m.id, drawn: 'none', cover: null, relation: null, note: 'not shown on this model' };
    const relation = m.standInRelation === 'beside' ? 'beside' : 'under';
    const name = c.name.replace(/ \(([^)]*)\)/g, ', $1');   // "Trapezius (middle part)" -> "Trapezius, middle part"
    return { id: m.id, drawn: 'cover', cover: c.id, relation, note: relation === 'under' ? `deep, under ${name}` : `next to ${name}, not modelled separately` };
  }

  /**
   * Human label for a node or base id, e.g. "Biceps brachii (long head) · left". A muscle the body draws on
   * another one says so: "Rhomboid major · left (deep, under Trapezius, middle part)". Pass
   * {placement: false} for the bare name.
   */
  label(id, { placement = true } = {}) {
    const m = this.get(id);
    if (!m) return id;
    const side = this.sideOf(id);
    const name = side && side !== 'center' ? `${m.name} · ${side}` : m.name;
    const p = placement ? this.placement(id) : null;
    return p && p.note ? `${name} (${p.note})` : name;
  }
}

export class ExerciseDatabase {
  /**
   * @param {object} json   data/exercises.json  (hand-edited mapping)
   * @param {MuscleDatabase} muscles
   * @param {object[]} [clips] data/clips.json   (generated clip timing + phases)
   */
  constructor(json, muscles, clips = []) {
    this.disclaimer = json.disclaimer || '';
    this.muscles = muscles;
    this.exercises = json.exercises;
    this.byId = new Map(this.exercises.map((e) => [e.id, e]));
    this.clips = new Map(clips.map((c) => [c.id, c]));
  }

  get(id) {
    return this.byId.get(id) || null;
  }

  list() {
    return this.exercises;
  }

  animated() {
    return this.exercises.filter((e) => e.clip);
  }

  clip(exerciseId) {
    const e = this.get(exerciseId);
    return e && e.clip ? this.clips.get(e.clip) || null : null;
  }

  /**
   * Role map for an exercise (optionally with a variation applied), in base ids.
   * @returns {{primary: string[], secondary: string[], stabilizer: string[]}}
   */
  roles(exerciseId, variationId = null) {
    const e = this.get(exerciseId);
    if (!e) return { primary: [], secondary: [], stabilizer: [] };
    const role = new Map();
    for (const r of ROLES) for (const id of e.muscles[r] || []) role.set(id, r);
    const v = variationId && (e.variations || []).find((x) => x.id === variationId);
    if (v) {
      for (const id of v.remove || []) role.delete(id);
      for (const move of [v.promote, v.demote]) {
        for (const r of ROLES) for (const id of (move && move[r]) || []) role.set(id, r);
      }
    }
    const out = { primary: [], secondary: [], stabilizer: [] };
    for (const [id, r] of role) out[r].push(id);
    return out;
  }

  /** Map<nodeId, role> ready for the renderer. Side-suffixed ids stay one-sided. */
  highlights(exerciseId, variationId = null) {
    const roles = this.roles(exerciseId, variationId);
    const out = new Map();
    for (const r of [...ROLES].reverse()) {   // primary written last so it wins on overlap
      for (const id of roles[r]) for (const n of this.muscles.nodeIds(id)) out.set(n, r);
    }
    return out;
  }

  /** Exercises that involve a muscle (base or node id), grouped by the role it plays. */
  forMuscle(id) {
    const base = this.muscles.baseOf(id);
    const out = { primary: [], secondary: [], stabilizer: [] };
    if (!base) return out;
    for (const e of this.exercises) {
      for (const r of ROLES) {
        if ((e.muscles[r] || []).some((x) => x === base || x === `${base}_left` || x === `${base}_right`)) out[r].push(e);
      }
    }
    return out;
  }

  search(query, limit = 20) {
    const q = norm(query);
    if (!q) return this.exercises.slice(0, limit);
    return this.exercises.filter((e) => norm(`${e.name} ${e.category} ${e.equipment}`).includes(q)).slice(0, limit);
  }

  /**
   * Coarse highlights for any exercise in Fitnit's library, which only knows
   * region slugs ("chest", "triceps"). Superficial muscles only unless asked.
   * @returns {Map<string, string>} nodeId -> role
   */
  highlightsFromRegions(primarySlugs = [], secondarySlugs = [], { includeDeep = false } = {}) {
    const out = new Map();
    const add = (slugs, role) => {
      for (const slug of slugs) {
        for (const m of this.muscles.inRegion(slug)) {
          if (m.kind !== 'muscle' || (!includeDeep && m.layer !== 'superficial')) continue;
          for (const n of this.muscles.nodeIds(m.id)) if (!out.has(n) || role === 'primary') out.set(n, role);
        }
      }
    };
    add(secondarySlugs, 'secondary');
    add(primarySlugs, 'primary');
    return out;
  }
}

/** Validation shared by the tests and by anyone editing data/exercises.json. Returns a list of problems. */
export function validateExercises(json, muscles) {
  const problems = [];
  const seen = new Set();
  const check = (where, id) => {
    const base = muscles.baseOf(id);
    const m = base && muscles.get(base);
    if (!m) return problems.push(`${where}: unknown muscle id "${id}"`);
    if (m.kind !== 'muscle') problems.push(`${where}: "${id}" is connective tissue, not a working muscle`);
    if (id !== base && !m.paired) problems.push(`${where}: "${id}" has a side suffix but is a midline structure`);
  };
  for (const e of json.exercises || []) {
    if (seen.has(e.id)) problems.push(`duplicate exercise id "${e.id}"`);
    seen.add(e.id);
    const used = new Map();
    for (const r of ROLES) {
      for (const id of (e.muscles && e.muscles[r]) || []) {
        check(`${e.id}.${r}`, id);
        if (used.has(id)) problems.push(`${e.id}: "${id}" is both ${used.get(id)} and ${r}`);
        used.set(id, r);
      }
    }
    if (!e.muscles || !(e.muscles.primary || []).length) problems.push(`${e.id}: no primary muscles`);
    const vids = new Set();
    for (const v of e.variations || []) {
      if (vids.has(v.id)) problems.push(`${e.id}: duplicate variation id "${v.id}"`);
      vids.add(v.id);
      for (const move of ['promote', 'demote']) {
        for (const r of Object.keys(v[move] || {})) {
          if (!ROLES.includes(r)) problems.push(`${e.id}/${v.id}: unknown role "${r}"`);
          for (const id of v[move][r]) check(`${e.id}/${v.id}.${move}.${r}`, id);
        }
      }
      for (const id of v.remove || []) check(`${e.id}/${v.id}.remove`, id);
    }
  }
  return problems;
}
