// <fn-muscle-explorer> - the immersive, full-viewport Muscle Explorer.
//
//   <fn-muscle-explorer></fn-muscle-explorer>
//   <fn-muscle-explorer exercise="deadlift"></fn-muscle-explorer>     (also reads ?exercise= / ?muscle= from the URL)
//
// Everything reachable by hover or by tapping the model is also reachable from the lists,
// so the explorer works with touch, keyboard and screen readers.
import { html, css, svg, nothing } from 'lit';
import { MuscleViewerBase, sharedStyles, icon, ICONS, ROLE_LABEL, PHASE_LABEL } from './base.js';

const VIEWS = [['front', 'Front'], ['back', 'Back'], ['left', 'Left'], ['right', 'Right'], ['three_quarter', '3/4']];
const LAYERS = [['superficial', 'Surface'], ['deep', 'Deep'], ['all', 'Both']];
const SPEEDS = [1, 0.5, 0.25];
const ROLES = ['primary', 'secondary', 'stabilizer'];
const ROLE_PLURAL = { primary: 'Primary movers', secondary: 'Secondary muscles', stabilizer: 'Stabilizers' };
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, ' ');

export class FnMuscleExplorer extends MuscleViewerBase {
  static properties = {
    ...MuscleViewerBase.properties,
    exercise: { type: String },
    muscle: { type: String },
    _tab: { state: true },
    _query: { state: true },
    _selected: { state: true },
    _exercise: { state: true },
    _variation: { state: true },
    _layer: { state: true },
    _layerLoading: { state: true },
    _fade: { state: true },
    _spin: { state: true },
    _playback: { state: true },
    _openGroup: { state: true },
    _sheet: { state: true },
  };

  static styles = [sharedStyles, css`
    :host { height: 100dvh; min-height: 560px; background: var(--fx-bg); overflow: hidden; }
    .panel {
      position: absolute; z-index: 2; display: flex; flex-direction: column;
      background: var(--fx-panel); border: 1px solid var(--fx-line); border-radius: var(--fx-radius);
      -webkit-backdrop-filter: blur(18px); backdrop-filter: blur(18px);
    }
    .browse { top: 16px; left: 16px; bottom: 16px; width: 320px; }
    .detail { top: 76px; right: 16px; width: 320px; max-height: calc(100% - 190px); }
    .tools { position: absolute; z-index: 2; top: 16px; right: 16px; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; max-width: calc(100% - 370px); }
    .seg { display: inline-flex; padding: 3px; gap: 2px; border-radius: 999px; background: var(--fx-panel); border: 1px solid var(--fx-line); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }
    .seg button { min-height: 30px; padding: 0 11px; border: 0; border-radius: 999px; background: transparent; color: var(--fx-muted); font-size: 13px; font-weight: 600; cursor: pointer; }
    .seg button:hover { color: var(--fx-text); }
    .seg button[aria-pressed='true'] { background: #2c2c2c; color: var(--fx-text); }
    .seg button:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: 1px; }

    .head { padding: 14px 14px 10px; border-bottom: 1px solid var(--fx-line); }
    h1 { margin: 0 0 10px; font-size: 17px; font-weight: 700; letter-spacing: -0.01em; }
    .search { position: relative; display: block; }
    .search input {
      width: 100%; height: 40px; padding: 0 12px 0 36px; border-radius: 10px; border: 1px solid var(--fx-line);
      background: #111; color: var(--fx-text); font: inherit; font-size: 14px;
    }
    .search input::placeholder { color: #6b7280; }
    .search input:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: 1px; }
    .search .icon { position: absolute; left: 11px; top: 11px; color: #6b7280; }
    .tabs { display: flex; gap: 4px; margin-top: 10px; }
    .tabs button { flex: 1; min-height: 34px; border: 0; border-radius: 8px; background: transparent; color: var(--fx-muted); font-size: 13px; font-weight: 650; cursor: pointer; }
    .tabs button[aria-selected='true'] { background: #262626; color: var(--fx-text); }
    .tabs button:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: 1px; }
    .scroll { flex: 1; min-height: 0; overflow-y: auto; padding: 8px; overscroll-behavior: contain; scrollbar-width: thin; scrollbar-color: #333 transparent; }

    .row {
      display: flex; align-items: center; gap: 10px; width: 100%; min-height: 44px; padding: 6px 10px;
      border: 0; border-radius: 10px; background: transparent; text-align: left; cursor: pointer; font-size: 14px;
    }
    .row:hover { background: #1f1f1f; }
    .row:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: -2px; }
    .row[aria-current='true'] { background: rgba(73, 222, 128, 0.14); }
    .row .t { flex: 1; min-width: 0; }
    .row .t b { display: block; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .row .t small { display: block; color: var(--fx-muted); font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .tag { flex: none; padding: 3px 7px; border-radius: 6px; background: #242424; color: var(--fx-muted); font-size: 11px; font-weight: 600; }
    .tag.live { background: rgba(73, 222, 128, 0.16); color: var(--fx-accent); }
    .group > button { justify-content: space-between; font-weight: 650; }
    .group > button .icon { color: var(--fx-muted); transition: transform 0.15s ease; }
    .group > button[aria-expanded='true'] .icon { transform: rotate(90deg); }
    .group .kids { padding-left: 8px; }
    .empty { padding: 18px 12px; color: var(--fx-muted); font-size: 14px; }
    h2 { margin: 12px 10px 4px; font-size: 12px; font-weight: 650; color: var(--fx-muted); }

    .detail .body { padding: 14px; overflow-y: auto; scrollbar-width: thin; scrollbar-color: #333 transparent; }
    .detail header { display: flex; align-items: flex-start; gap: 10px; }
    .detail header .t { flex: 1; min-width: 0; }
    .detail h3 { margin: 0; font-size: 17px; line-height: 1.25; font-weight: 700; flex: 1; }
    .detail .sub { margin: 3px 0 0; color: var(--fx-muted); font-size: 13px; }
    .detail p { margin: 12px 0 0; font-size: 14px; line-height: 1.5; color: #d4d4d8; }
    dl { margin: 12px 0 0; display: grid; grid-template-columns: auto 1fr; gap: 6px 12px; font-size: 13px; line-height: 1.45; }
    dt { color: var(--fx-muted); }
    dd { margin: 0; color: #d4d4d8; }
    .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
    .chips button { min-height: 30px; padding: 0 10px; border-radius: 999px; border: 1px solid var(--fx-line); background: #171717; font-size: 12.5px; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; }
    .chips button:hover { border-color: #444; }
    .chips button:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: 1px; }
    .chips button[aria-pressed='true'] { border-color: var(--fx-accent); color: var(--fx-accent); }
    .actions { display: flex; gap: 8px; margin-top: 14px; }
    .note { margin-top: 12px; padding: 9px 11px; border-radius: 10px; background: #171717; border: 1px solid var(--fx-line); color: var(--fx-muted); font-size: 12px; line-height: 1.45; }
    .rolelist { margin: 10px 0 0; padding: 0; list-style: none; }
    .rolelist > li { margin-top: 10px; }
    .rolelist .name { display: flex; align-items: center; gap: 7px; font-size: 12.5px; font-weight: 650; color: var(--fx-muted); }

    .transport {
      position: absolute; z-index: 2; left: 50%; bottom: 16px; transform: translateX(-50%);
      width: min(560px, calc(100% - 700px)); min-width: 380px; padding: 10px 12px;
      display: grid; grid-template-columns: auto 1fr auto auto; align-items: center; gap: 10px;
      background: var(--fx-panel); border: 1px solid var(--fx-line); border-radius: 18px;
      -webkit-backdrop-filter: blur(18px); backdrop-filter: blur(18px);
    }
    .track { position: relative; height: 40px; display: grid; align-content: center; }
    .track svg { position: absolute; left: 0; right: 0; top: 50%; width: 100%; height: 6px; transform: translateY(-50%); border-radius: 3px; overflow: hidden; pointer-events: none; }
    .track rect.concentric { fill: rgba(73, 222, 128, 0.6); }
    .track rect.eccentric { fill: rgba(73, 222, 128, 0.24); }
    .track rect.hold, .track rect.isometric, .track rect.inhale, .track rect.exhale { fill: #3a3a3a; }
    .track input { position: relative; width: 100%; margin: 0; height: 40px; background: transparent; -webkit-appearance: none; appearance: none; cursor: pointer; }
    .track input::-webkit-slider-runnable-track { height: 6px; background: transparent; }
    .track input::-moz-range-track { height: 6px; background: transparent; }
    .track input::-webkit-slider-thumb { -webkit-appearance: none; width: 16px; height: 16px; margin-top: -5px; border-radius: 50%; background: #fff; border: 0; box-shadow: 0 0 0 4px rgba(0, 0, 0, 0.35); }
    .track input::-moz-range-thumb { width: 16px; height: 16px; border-radius: 50%; background: #fff; border: 0; }
    .track input:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: 2px; border-radius: 8px; }
    .phase { position: absolute; left: 0; top: -2px; font-size: 11.5px; color: var(--fx-muted); }
    .legendbox { position: absolute; z-index: 1; left: 352px; bottom: 104px; max-width: 300px; }
    .legendbox small { display: block; margin-top: 6px; color: #6b7280; font-size: 11px; line-height: 1.4; }

    .label { position: absolute; z-index: 1; left: 0; top: 0; pointer-events: none; transform: translate(var(--lx, -999px), var(--ly, -999px)); }
    .label i { position: absolute; left: -4px; top: -4px; width: 8px; height: 8px; border-radius: 50%; background: #fff; box-shadow: 0 0 0 3px rgba(73, 222, 128, 0.45); }
    .label span { position: absolute; left: 14px; top: -14px; width: max-content; max-width: min(56vw, 300px); padding: 5px 9px; border-radius: 8px; background: rgba(10, 10, 10, 0.86); border: 1px solid #3a3a3a; font-size: 12.5px; font-weight: 600; }
    .sheet-toggle { display: none; }

    @media (max-width: 1180px) {
      .legendbox { display: none; }
      .transport { width: auto; left: 352px; right: 16px; transform: none; min-width: 0; }
      .detail { max-height: calc(100% - 180px); }
    }
    @media (max-width: 820px) {
      :host { height: 100dvh; min-height: 0; }
      .stage { bottom: var(--sheet, 44dvh); }
      .tools { top: 8px; left: 8px; right: 8px; max-width: none; flex-wrap: nowrap; justify-content: flex-start; overflow-x: auto; scrollbar-width: none; padding-bottom: 4px; }
      .tools::-webkit-scrollbar { display: none; }
      .tools > * { flex: none; }
      .browse { top: auto; left: 0; right: 0; bottom: 0; width: auto; height: var(--sheet, 44dvh); border-radius: 18px 18px 0 0; border-width: 1px 0 0; }
      .detail { position: absolute; top: auto; left: 0; right: 0; bottom: 0; width: auto; height: var(--sheet, 44dvh); max-height: none; z-index: 3; border-radius: 18px 18px 0 0; border-width: 1px 0 0; background: #141414; }
      .transport { left: 8px; right: 8px; bottom: calc(var(--sheet, 44dvh) + 8px); grid-template-columns: auto 1fr auto; padding: 6px 8px; }
      .transport .pose { display: none; }
      h1 { display: none; }
      .head { padding-top: 10px; }
      .label span { font-size: 12px; }
    }
    @media (prefers-reduced-motion: reduce) { .group > button .icon { transition: none; } }
  `];

  constructor() {
    super();
    this.exercise = '';
    this.muscle = '';
    this._tab = 'exercises';
    this._query = '';
    this._selected = null;
    this._exercise = null;
    this._variation = null;
    this._layer = 'superficial';
    this._layerLoading = false;
    this._fade = false;
    this._spin = false;
    this._playback = null;
    this._openGroup = null;
  }

  engineOptions() { return { initialPreset: 'three_quarter' }; }

  bindEngine(ex) {
    this._subs.push(
      ex.on('select', ({ id }) => { this._selected = id; if (!id) this._setLabel(null); this._refade(); }),
      ex.on('exercise', ({ id, variation }) => { this._exercise = id; this._variation = variation; this._refade(); }),
      ex.on('layer', ({ layer, loading }) => { this._layer = layer; this._layerLoading = loading; }),
      ex.on('playback', (pb) => { this._playback = pb ? { ...pb } : null; }),
      ex.on('frame', ({ label }) => this._setLabel(label)),
    );
  }

  /** Keep the model centred in the part of the stage that the panels leave free. */
  _layout() {
    const ex = this.explorer;
    if (!ex) return;
    const w = this.clientWidth;
    if (w <= 820) ex.setInsets({ top: 52, bottom: this._playback ? 64 : 12 });
    else if (w < 1180) ex.setInsets({ left: 336, top: 60, bottom: 92 });
    else ex.setInsets({ left: 336, right: 336, top: 60, bottom: 92 });
  }

  onReady(ex) {
    this._layout();
    this._ro = new ResizeObserver(() => this._layout());
    this._ro.observe(this);
    const q = new URLSearchParams(location.search);
    const exercise = this.exercise || q.get('exercise');
    const muscle = this.muscle || q.get('muscle');
    if (exercise && ex.exerciseDb.get(exercise)) ex.setExercise(exercise);
    else { this._spin = true; ex.setAutoRotate(0.22); }
    if (muscle && ex.muscleDb.has(muscle)) { this._tab = 'muscles'; ex.selectMuscle(muscle, { focus: !exercise }); }
    this.renderRoot.querySelector('canvas').addEventListener('pointerdown', () => this._stopSpin(), { passive: true });
  }

  disconnectedCallback() {
    this._ro?.disconnect();
    super.disconnectedCallback();
  }

  _stopSpin() {
    if (!this._spin) return;
    this._spin = false;
    this.explorer.setAutoRotate(0);
  }

  _setLabel(label) {
    const el = this.renderRoot.querySelector('.label');
    if (!el) return;
    const show = label && label.visible;
    el.style.setProperty('--lx', show ? `${label.x.toFixed(1)}px` : '-999px');
    el.style.setProperty('--ly', show ? `${label.y.toFixed(1)}px` : '-999px');
  }

  /** "Fade others" follows whatever is in focus: the selected muscle, else the exercise's muscles. */
  _refade() {
    const ex = this.explorer;
    if (!ex) return;
    if (!this._fade) return ex.clearIsolation();
    if (ex.state.selected) ex.isolate([ex.state.selected]);
    else if (ex.state.highlights.size) ex.isolateHighlighted();
    else ex.clearIsolation();
  }

  _pickExercise(id) {
    this._stopSpin();
    const ex = this.explorer;
    ex.selectMuscle(null);
    ex.setExercise(this._exercise === id ? null : id);
  }

  _pickMuscle(id, focus = true) {
    this._stopSpin();
    this.explorer.selectMuscle(id, { focus });
  }

  // ---------------------------------------------------------------- render
  render() {
    const ready = this._phase === 'ready';
    return html`
      <div class="stage">
        <canvas class=${ready ? 'is-ready' : ''} tabindex="0" role="application"
          aria-label="3D muscle model. Drag to rotate, scroll or pinch to zoom, click a muscle to select it. Arrow keys rotate, plus and minus zoom, zero resets the view."></canvas>
        <div class="label" aria-hidden="true"><i></i><span>${this._selected && this.explorer ? this.explorer.muscleDb.label(this._selected) : ''}</span></div>
        ${this.renderStatus()}
      </div>
      ${ready ? html`${this._tools()}${this._browse()}${this._detail()}${this._transport()}${this._legend()}` : nothing}
    `;
  }

  _tools() {
    const ex = this.explorer;
    return html`<div class="tools" role="toolbar" aria-label="View controls">
      <div class="seg" role="group" aria-label="Camera view">
        ${VIEWS.map(([id, name]) => html`<button @click=${() => { this._stopSpin(); ex.setCameraPreset(id); }}>${name}</button>`)}
      </div>
      ${ex.capabilities.deep ? html`<div class="seg" role="group" aria-label="Anatomy layer">
        ${LAYERS.map(([id, name]) => html`<button aria-pressed=${this._layer === id} @click=${() => ex.setBodyLayer(id)}>${name}${this._layerLoading && this._layer === id ? '…' : ''}</button>`)}
      </div>` : nothing}
      <button class="btn" aria-pressed=${this._fade} @click=${() => { this._fade = !this._fade; this._refade(); }}>Fade others</button>
      <button class="btn" aria-pressed=${this._spin} @click=${() => { this._spin = !this._spin; ex.setAutoRotate(this._spin ? 0.22 : 0); }}>Rotate</button>
      <button class="btn" @click=${() => ex.resetView()}>${icon(ICONS.reset, 16)} Reset view</button>
    </div>`;
  }

  _browse() {
    const ex = this.explorer;
    const q = this._query.trim();
    return html`<section class="panel browse" aria-label="Browse exercises and muscles">
      <div class="head">
        <h1>Muscle Explorer</h1>
        <label class="search">
          <span class="sr">Search muscles and exercises</span>
          ${icon(ICONS.search)}
          <input type="search" placeholder="Search muscles and exercises" .value=${this._query} @input=${(e) => { this._query = e.target.value; }} />
        </label>
        ${q ? nothing : html`<div class="tabs" role="tablist">
          ${[['exercises', 'Exercises'], ['muscles', 'Muscles']].map(([id, name]) => html`<button role="tab" aria-selected=${this._tab === id} @click=${() => { this._tab = id; }}>${name}</button>`)}
        </div>`}
      </div>
      <div class="scroll">
        ${q ? this._results(q) : this._tab === 'exercises' ? this._exerciseList(ex.exerciseDb.list()) : this._muscleGroups()}
      </div>
    </section>`;
  }

  _results(q) {
    const ex = this.explorer;
    const muscles = ex.muscleDb.search(q, 14);
    const exercises = ex.exerciseDb.search(q, 8);
    if (!muscles.length && !exercises.length) return html`<p class="empty">Nothing matches “${q}”. Try a muscle name like “glute” or an exercise like “row”.</p>`;
    return html`
      ${exercises.length ? html`<h2>Exercises</h2>${this._exerciseList(exercises)}` : nothing}
      ${muscles.length ? html`<h2>Muscles</h2>${muscles.map((m) => this._muscleRow(m))}` : nothing}`;
  }

  _exerciseList(items) {
    const sorted = [...items].sort((a, b) => Number(!!b.clip) - Number(!!a.clip));
    return sorted.map((e) => html`<button class="row" aria-current=${this._exercise === e.id} @click=${() => this._pickExercise(e.id)}>
      <span class="t"><b>${e.name}</b><small>${cap(e.category)}, ${e.equipment.replace(/_/g, ' ')}</small></span>
      ${e.clip ? html`<span class="tag live">Animated</span>` : nothing}
    </button>`);
  }

  _muscleRow(m) {
    const role = this.explorer.state.highlights.get(this.explorer.muscleDb.nodeIds(m.id)[0]);
    const sel = this._selected && this.explorer.muscleDb.baseOf(this._selected) === m.id;
    return html`<button class="row" aria-current=${!!sel} @click=${() => this._pickMuscle(m.id)}>
      ${role ? html`<i class="dot ${role}"></i>` : nothing}
      <span class="t"><b>${m.name}</b><small>${m.commonName}</small></span>
      ${this._placementTag(m.id)}
    </button>`;
  }

  /** "Deep" tag for muscles drawn on another one (or not drawn); its tooltip says where. */
  _placementTag(id) {
    const db = this.explorer.muscleDb;
    const p = db.placement(id);
    const m = db.get(id);
    if (p && p.drawn !== 'mesh') return html`<span class="tag" title=${p.note}>${p.drawn === 'none' || p.relation === 'beside' ? 'Not shown' : 'Deep'}</span>`;
    return m.layer === 'deep' ? html`<span class="tag">Deep</span>` : nothing;
  }

  _muscleGroups() {
    const db = this.explorer.muscleDb;
    return db.groups.map((g) => {
      const open = this._openGroup === g.id;
      const items = db.inGroup(g.id);
      return html`<div class="group">
        <button class="row" aria-expanded=${open} @click=${() => { this._openGroup = open ? null : g.id; }}>
          <span class="t"><b>${g.name}</b><small>${items.length} muscles</small></span>${icon(ICONS.chevron, 16)}
        </button>
        ${open ? html`<div class="kids">
          <button class="row" @click=${() => { this._fade = true; this.explorer.selectMuscle(null); this.explorer.isolateGroup(g.id); }}><span class="t"><b>Show only ${g.name.toLowerCase()}</b></span></button>
          ${items.map((m) => this._muscleRow(m))}
        </div>` : nothing}
      </div>`;
    });
  }

  _detail() {
    const ex = this.explorer;
    if (this._selected) return this._muscleDetail(ex.muscleDb.get(this._selected));
    if (this._exercise) return this._exerciseDetail(ex.exerciseDb.get(this._exercise));
    return nothing;
  }

  _muscleDetail(m) {
    const ex = this.explorer;
    const side = ex.muscleDb.sideOf(this._selected);
    const role = ex.state.highlights.get(ex.muscleDb.nodeIds(this._selected)[0]);
    const trained = ex.exerciseDb.forMuscle(m.id);
    const group = ex.muscleDb.groups.find((g) => g.id === m.group);
    return html`<aside class="panel detail" aria-label="Selected muscle" aria-live="polite">
      <div class="body">
        <header>
          <div class="t"><h3>${m.name}</h3>
            <p class="sub">${m.commonName} · ${group ? group.name : ''}${side && side !== 'center' ? ` · ${side} side` : ''}${m.layer === 'deep' && !ex.muscleDb.placement(m.id).note ? ' · deep layer' : ''}</p></div>
          <button class="btn icon-only" aria-label="Clear selection" @click=${() => ex.selectMuscle(null)}>${icon(ICONS.close, 16)}</button>
        </header>
        ${role ? html`<p class="sub"><i class="dot ${role}"></i> ${ROLE_LABEL[role]} in ${ex.exerciseDb.get(this._exercise)?.name || 'this exercise'}</p>` : nothing}
        ${this._placementNote(m.id)}
        <p>${m.description}</p>
        <dl>
          <dt>Origin</dt><dd>${m.origin}</dd>
          <dt>Insertion</dt><dd>${m.insertion}</dd>
          <dt>${m.kind === 'connective' ? 'Role' : 'Actions'}</dt><dd>${m.actions.join(', ')}</dd>
        </dl>
        <div class="actions">
          <button class="btn" @click=${() => ex.focusOn(this._selected)}>${icon(ICONS.focus, 16)} Zoom to</button>
          <button class="btn" aria-pressed=${this._fade} @click=${() => { this._fade = !this._fade; this._refade(); }}>Isolate</button>
        </div>
        ${ROLES.some((r) => trained[r].length) ? html`<h2>Exercises that train it</h2>
          <div class="chips">${ROLES.flatMap((r) => trained[r].map((e) => html`<button aria-pressed=${this._exercise === e.id} @click=${() => { ex.setExercise(e.id); }}><i class="dot ${r}"></i>${e.name}</button>`))}</div>` : nothing}
      </div>
    </aside>`;
  }

  _placementNote(id) {
    const p = this.explorer.muscleDb.placement(id);
    if (!p || p.drawn === 'mesh') return nothing;
    const text = p.drawn === 'none' ? 'This model has no surface for this muscle, so nothing is highlighted for it.'
      : p.relation === 'under' ? `Deep muscle: shown striped on ${this.explorer.muscleDb.get(p.cover).name}, which covers it.`
        : `Not modelled separately: shown striped on ${this.explorer.muscleDb.get(p.cover).name}, next to it.`;
    return html`<p class="note"><i class="dot deep"></i> ${text}</p>`;
  }

  _exerciseDetail(e) {
    const ex = this.explorer;
    const roles = ex.exerciseDb.roles(e.id, this._variation);
    const v = (e.variations || []).find((x) => x.id === this._variation);
    return html`<aside class="panel detail" aria-label="Selected exercise">
      <div class="body">
        <header>
          <div class="t"><h3>${e.name}</h3><p class="sub">${cap(e.category)} · ${e.equipment.replace(/_/g, ' ')}</p></div>
          <button class="btn icon-only" aria-label="Close exercise" @click=${() => ex.setExercise(null)}>${icon(ICONS.close, 16)}</button>
        </header>
        <p>${v ? v.note : e.summary}</p>
        ${(e.variations || []).length ? html`<div class="chips" role="group" aria-label="Variations">
          <button aria-pressed=${!this._variation} @click=${() => ex.setExercise(e.id, { variation: null })}>Standard</button>
          ${e.variations.map((x) => html`<button aria-pressed=${this._variation === x.id} @click=${() => ex.setExercise(e.id, { variation: x.id })}>${x.name}</button>`)}
        </div>` : nothing}
        <ul class="rolelist">
          ${ROLES.filter((r) => roles[r].length).map((r) => html`<li>
            <span class="name"><i class="dot ${r}"></i>${ROLE_PLURAL[r]}</span>
            <div class="chips">${roles[r].map((id) => { const m = ex.muscleDb.get(id); return html`<button title=${ex.muscleDb.label(id)} @click=${() => this._pickMuscle(id, false)}>${m.name} ${this._placementTag(id)}</button>`; })}</div>
          </li>`)}
        </ul>
        ${e.notes ? html`<div class="note">${e.notes}</div>` : nothing}
        ${!e.clip ? html`<div class="note">This exercise shows its muscles on the standing model. It has no animation yet.</div>` : nothing}
      </div>
    </aside>`;
  }

  _transport() {
    const pb = this._playback;
    const ex = this.explorer;
    if (!pb) return nothing;
    const meta = ex.exerciseDb.clips.get(pb.clip);
    const phases = meta ? meta.phases : [];
    return html`<div class="transport" role="group" aria-label="Animation controls">
      <button class="btn icon-only" @click=${() => ex.togglePlay()} aria-label=${pb.playing ? 'Pause' : 'Play'}>${icon(pb.playing ? ICONS.pause : ICONS.play)}</button>
      <div class="track">
        ${pb.phase && PHASE_LABEL[pb.phase] ? html`<span class="phase">${PHASE_LABEL[pb.phase]}</span>` : nothing}
        <svg viewBox="0 0 1000 6" preserveAspectRatio="none" aria-hidden="true">
          <rect x="0" y="0" width="1000" height="6" fill="#262626"></rect>
          ${phases.map((p) => svg`<rect class=${p.type} x=${p.start * 1000 + 1.5} y="0" width=${Math.max(0, (p.end - p.start) * 1000 - 3)} height="6"></rect>`)}
        </svg>
        <input type="range" min="0" max="1000" step="1" .value=${String(Math.round(pb.progress * 1000))}
          aria-label="Animation position" aria-valuetext=${`${Math.round(pb.progress * 100)}%${pb.phase ? `, ${PHASE_LABEL[pb.phase] || pb.phase}` : ''}`}
          @pointerdown=${() => { this._wasPlaying = pb.playing; ex.pause(); }}
          @input=${(e) => ex.seek(Number(e.target.value) / 1000)}
          @change=${() => { if (this._wasPlaying) ex.resume(); this._wasPlaying = false; }} />
      </div>
      <div class="seg" role="group" aria-label="Playback speed">
        ${SPEEDS.map((s) => html`<button aria-pressed=${Math.abs(pb.speed - s) < 0.01} @click=${() => ex.setSpeed(s)}>${s === 1 ? '1×' : `${s}×`}</button>`)}
      </div>
      <button class="btn pose" @click=${() => ex.resetPose()}>Neutral pose</button>
    </div>`;
  }

  _legend() {
    if (!this.explorer.state.highlights.size) return nothing;
    return html`<div class="legendbox">
      <ul class="legend">${ROLES.map((r) => html`<li><i class="dot ${r}"></i>${ROLE_LABEL[r]}</li>`)}
        ${this.explorer.describeHighlights().some((h) => h.drawn === 'cover') ? html`<li><i class="dot deep"></i>Deep muscle, under the striped one</li>` : nothing}</ul>
      <small>Colours show each muscle's role in the movement. They are not measured activation levels.</small>
    </div>`;
  }
}

if (!customElements.get('fn-muscle-explorer')) customElements.define('fn-muscle-explorer', FnMuscleExplorer);
