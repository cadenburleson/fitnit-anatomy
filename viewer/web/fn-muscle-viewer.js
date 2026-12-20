// <fn-muscle-viewer> - compact, embeddable 3D muscle view for workout and exercise detail screens.
//
//   <fn-muscle-viewer exercise="squat"></fn-muscle-viewer>
//   <fn-muscle-viewer regions-primary="chest,triceps" regions-secondary="deltoids"></fn-muscle-viewer>
//   <fn-muscle-viewer muscles="gluteus_maximus,gluteus_medius" explorer-href="/muscle-explorer.html"></fn-muscle-viewer>
//
// Attributes
//   exercise            id from data/exercises.json: highlights by role and plays its clip
//   variation           variation id of that exercise
//   muscles             comma-separated muscle ids highlighted as primary
//   regions-primary /   Fitnit region slugs (chest, biceps, gluteal ...) for any library exercise
//   regions-secondary
//   paused              do not auto-play the exercise clip
//   autorotate          slowly turn the model while idle
//   explorer-href       adds an "Open explorer" link (the exercise/muscle is passed in the query string)
//   base-url, lod       asset location and 'high' | 'mobile' | 'auto'
import { html, css } from 'lit';
import { MuscleViewerBase, sharedStyles, icon, ICONS, ROLE_LABEL, PHASE_LABEL } from './base.js';

const list = (s) => String(s || '').split(',').map((x) => x.trim()).filter(Boolean);

export class FnMuscleViewer extends MuscleViewerBase {
  static properties = {
    ...MuscleViewerBase.properties,
    exercise: { type: String },
    variation: { type: String },
    muscles: { type: String },
    regionsPrimary: { type: String, attribute: 'regions-primary' },
    regionsSecondary: { type: String, attribute: 'regions-secondary' },
    paused: { type: Boolean },
    autorotate: { type: Boolean },
    explorerHref: { type: String, attribute: 'explorer-href' },
    _selected: { state: true },
    _playback: { state: true },
    _roles: { state: true },
    _deep: { state: true },
  };

  static styles = [sharedStyles, css`
    :host { aspect-ratio: 4 / 5; width: 100%; max-width: 560px; border-radius: var(--fx-radius); overflow: hidden; border: 1px solid var(--fx-line); }
    .bar { position: absolute; left: 10px; right: 10px; bottom: 10px; display: flex; align-items: center; gap: 8px; pointer-events: none; }
    .bar > * { pointer-events: auto; }
    .bar .legend { flex: 1; padding: 8px 12px; border-radius: 999px; background: var(--fx-panel); border: 1px solid var(--fx-line); -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }
    .top { position: absolute; top: 10px; left: 10px; right: 10px; display: flex; justify-content: space-between; gap: 8px; pointer-events: none; }
    .top > * { pointer-events: auto; }
    .chip { max-width: 70%; padding: 8px 12px; border-radius: 12px; background: var(--fx-panel); border: 1px solid var(--fx-line); font-size: 13px; line-height: 1.3; -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px); }
    .chip strong { display: block; font-weight: 650; }
    .chip span { color: var(--fx-muted); font-size: 12px; }
    a.btn { text-decoration: none; }
    .phase { position: absolute; left: 50%; bottom: 62px; transform: translateX(-50%); font-size: 12px; color: var(--fx-muted); pointer-events: none; }
  `];

  constructor() {
    super();
    this.exercise = '';
    this.variation = '';
    this.muscles = '';
    this.regionsPrimary = '';
    this.regionsSecondary = '';
    this.paused = false;
    this.autorotate = false;
    this.explorerHref = '';
    this._selected = null;
    this._playback = null;
    this._roles = [];
    this._deep = false;
  }

  controlOptions() {
    // inside a scrolling page: wheel only zooms with ctrl/pinch so the page still scrolls
    return { wheel: 'ctrl' };
  }

  bindEngine(ex) {
    this._subs.push(
      ex.on('select', ({ id }) => { this._selected = id; }),
      ex.on('playback', (pb) => { this._playback = pb ? { ...pb } : null; }),
      ex.on('highlights', ({ map, items }) => { this._roles = [...new Set(map.values())]; this._deep = (items || []).some((h) => h.drawn === 'cover'); }),
    );
  }

  onReady() {
    this._apply();
  }

  updated(changed) {
    super.updated(changed);
    if (this._phase !== 'ready') return;
    if (['exercise', 'variation', 'muscles', 'regionsPrimary', 'regionsSecondary', 'autorotate'].some((k) => changed.has(k))) this._apply();
  }

  _apply() {
    const ex = this.explorer;
    if (!ex) return;
    ex.setAutoRotate(this.autorotate ? 0.25 : 0);
    if (this.exercise && ex.exerciseDb.get(this.exercise)) {
      ex.setExercise(this.exercise, { variation: this.variation || null, play: !this.paused });
    } else if (this.muscles) {
      ex.setExercise(null, { camera: false });
      ex.highlightMuscles(list(this.muscles).filter((id) => ex.muscleDb.has(id)), 'primary');
    } else if (this.regionsPrimary || this.regionsSecondary) {
      ex.setExercise(null, { camera: false });
      ex.highlightMuscles(ex.exerciseDb.highlightsFromRegions(list(this.regionsPrimary), list(this.regionsSecondary)));
    } else {
      ex.setExercise(null);
    }
  }

  _href() {
    const u = new URL(this.explorerHref, location.href);
    if (this.exercise) u.searchParams.set('exercise', this.exercise);
    if (this._selected) u.searchParams.set('muscle', this._selected);
    return u.toString();
  }

  render() {
    const ex = this.explorer;
    const sel = this._selected && ex ? ex.muscleDb.get(this._selected) : null;
    const pb = this._playback;
    const role = sel && ex.state.highlights.get(ex.muscleDb.nodeIds(this._selected)[0]);
    return html`
      <div class="stage">
        <canvas class=${this._phase === 'ready' ? 'is-ready' : ''} tabindex="0" role="img"
          aria-label=${this.exercise ? `3D model showing the muscles used in ${this.exercise.replace(/_/g, ' ')}. Drag to rotate.` : '3D muscle model. Drag to rotate, tap a muscle to name it.'}></canvas>
        ${this.renderStatus()}
        ${this._phase === 'ready' ? html`
          <div class="top">
            ${sel ? html`<div class="chip" role="status"><strong>${sel.name}</strong><span>${ex.muscleDb.placement(this._selected).note || sel.commonName}${role ? ` - ${ROLE_LABEL[role].toLowerCase()}` : ''}</span></div>` : html`<span></span>`}
            ${this.explorerHref ? html`<a class="btn" href=${this._href()}>${icon(ICONS.expand, 16)} Open explorer</a>` : null}
          </div>
          ${pb && pb.playing && pb.phase && PHASE_LABEL[pb.phase] ? html`<div class="phase" aria-hidden="true">${PHASE_LABEL[pb.phase]}</div>` : null}
          <div class="bar">
            ${pb ? html`<button class="btn icon-only" @click=${() => ex.togglePlay()} aria-label=${pb.playing ? 'Pause animation' : 'Play animation'}>${icon(pb.playing ? ICONS.pause : ICONS.play)}</button>` : null}
            ${this._roles.length ? html`<ul class="legend" aria-label="Highlight colours">
              ${['primary', 'secondary', 'stabilizer'].filter((r) => this._roles.includes(r)).map((r) => html`<li><i class="dot ${r}"></i>${ROLE_LABEL[r]}</li>`)}
              ${this._deep ? html`<li><i class="dot deep"></i>Deep</li>` : null}
            </ul>` : html`<span class="legend"></span>`}
            <button class="btn icon-only" @click=${() => ex.resetView()} aria-label="Reset view">${icon(ICONS.reset)}</button>
          </div>` : null}
      </div>`;
  }
}

if (!customElements.get('fn-muscle-viewer')) customElements.define('fn-muscle-viewer', FnMuscleViewer);
