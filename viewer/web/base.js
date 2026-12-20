// Shared Lit base for the two web components: engine lifecycle, lazy start,
// loading / error state, and the styles both views use.
import { LitElement, html, css, svg } from 'lit';
import { createWebExplorer, webglAvailable, DEFAULT_BASE_URL } from './create.js';

export const ROLE_LABEL = { primary: 'Primary mover', secondary: 'Secondary', stabilizer: 'Stabilizer' };
export const PHASE_LABEL = { concentric: 'Lifting', eccentric: 'Lowering', hold: 'Pause', isometric: 'Holding', inhale: 'Breathing in', exhale: 'Breathing out' };

export const icon = (d, size = 18) => svg`<svg class="icon" viewBox="0 0 24 24" width=${size} height=${size} aria-hidden="true" focusable="false"><path d=${d}/></svg>`;
export const ICONS = {
  play: 'M8 5.5v13l11-6.5z',
  pause: 'M7 5h3.5v14H7zM13.5 5H17v14h-3.5z',
  reset: 'M12 5a7 7 0 1 1-6.6 4.7l1.9.7A5 5 0 1 0 12 7v3L7.5 6 12 2z',
  close: 'M6.4 5 5 6.4 10.6 12 5 17.6 6.4 19 12 13.4 17.6 19 19 17.6 13.4 12 19 6.4 17.6 5 12 10.6z',
  search: 'M10.5 4a6.5 6.5 0 0 1 5.2 10.4l4 4-1.4 1.4-4-4A6.5 6.5 0 1 1 10.5 4zm0 2a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9z',
  layers: 'M12 3 2 8.5l10 5.5 10-5.5zM4.1 12 2 13.2l10 5.5 10-5.5-2.1-1.2L12 16.4z',
  focus: 'M4 4h6v2H6v4H4zm10 0h6v6h-2V6h-4zM4 14h2v4h4v2H4zm14 0h2v6h-6v-2h4zM12 9a3 3 0 1 1 0 6 3 3 0 0 1 0-6z',
  expand: 'M5 5h6v2H8.4l3.3 3.3-1.4 1.4L7 8.4V11H5zm14 14h-6v-2h2.6l-3.3-3.3 1.4-1.4 3.3 3.3V13h2z',
  chevron: 'M8.6 5.6 10 4.2l7.8 7.8-7.8 7.8-1.4-1.4 6.4-6.4z',
};

export const sharedStyles = css`
  :host {
    --fx-bg: var(--fn-explorer-bg, #0a0a0a);
    --fx-panel: rgba(18, 18, 18, 0.86);
    --fx-raised: #1a1a1a;
    --fx-line: #2a2a2a;
    --fx-text: #ffffff;
    --fx-muted: #9ca3af;
    --fx-accent: #49de80;
    --fx-accent-ink: #052e16;
    --fx-primary: #49de80;
    --fx-secondary: #f5b83d;
    --fx-stabilizer: #5aa9f0;
    --fx-deep: #b79bff;
    --fx-radius: 14px;
    display: block;
    position: relative;
    color: var(--fx-text);
    font-family: var(--font-body, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif);
    -webkit-font-smoothing: antialiased;
    box-sizing: border-box;
  }
  *, *::before, *::after { box-sizing: border-box; }
  .stage {
    position: absolute;
    inset: 0;
    overflow: hidden;
    background:
      radial-gradient(60% 46% at 50% 100%, rgba(73, 222, 128, 0.10), transparent 70%),
      radial-gradient(90% 70% at 50% 38%, #1b1d1f 0%, #0d0e0f 58%, var(--fx-bg) 100%);
  }
  canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    display: block;
    touch-action: none;
    outline: none;
    cursor: grab;
    opacity: 0;
    transition: opacity 0.5s ease;
  }
  canvas.is-ready { opacity: 1; }
  canvas:active { cursor: grabbing; }
  canvas.is-pointing { cursor: pointer; }
  canvas:focus-visible { box-shadow: inset 0 0 0 2px var(--fx-accent); }
  .icon { fill: currentColor; flex: none; }
  button { font: inherit; color: inherit; }
  .btn {
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    min-height: 36px; padding: 0 12px;
    border: 1px solid var(--fx-line); border-radius: 999px;
    background: var(--fx-panel); color: var(--fx-text);
    font-size: 13px; font-weight: 600; line-height: 1; cursor: pointer;
    -webkit-backdrop-filter: blur(12px); backdrop-filter: blur(12px);
    transition: background 0.15s ease, border-color 0.15s ease, color 0.15s ease;
  }
  .btn:hover { border-color: #3d3d3d; background: #222; }
  .btn:focus-visible { outline: 2px solid var(--fx-accent); outline-offset: 2px; }
  .btn[aria-pressed='true'], .btn.is-on { background: var(--fx-accent); border-color: var(--fx-accent); color: var(--fx-accent-ink); }
  .btn.icon-only { width: 40px; min-height: 40px; padding: 0; }
  .btn:disabled { opacity: 0.45; cursor: default; }
  .status {
    position: absolute; inset: 0; display: grid; place-content: center; gap: 12px;
    text-align: center; padding: 24px; pointer-events: none;
    color: var(--fx-muted); font-size: 14px;
  }
  .status.is-error { pointer-events: auto; color: var(--fx-text); }
  .status p { margin: 0; max-width: 34ch; }
  .meter { width: 180px; height: 3px; border-radius: 3px; background: #262626; overflow: hidden; margin: 0 auto; }
  .meter i { display: block; height: 100%; width: 100%; background: var(--fx-accent); transform-origin: left; transform: scaleX(var(--p, 0.05)); transition: transform 0.2s ease; }
  .legend { display: flex; flex-wrap: wrap; gap: 6px 14px; margin: 0; padding: 0; list-style: none; font-size: 12px; color: var(--fx-muted); }
  .legend li { display: inline-flex; align-items: center; gap: 6px; }
  .dot { width: 9px; height: 9px; border-radius: 50%; flex: none; }
  .dot.primary { background: var(--fx-primary); box-shadow: 0 0 8px rgba(73, 222, 128, 0.7); }
  .dot.secondary { background: var(--fx-secondary); }
  .dot.stabilizer { background: var(--fx-stabilizer); }
  .dot.deep { background: repeating-linear-gradient(135deg, var(--fx-deep) 0 2px, transparent 2px 4px); box-shadow: inset 0 0 0 1px var(--fx-deep); }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  @media (prefers-reduced-motion: reduce) {
    canvas, .btn, .meter i { transition: none; }
  }
`;

export class MuscleViewerBase extends LitElement {
  static properties = {
    baseUrl: { type: String, attribute: 'base-url' },
    lod: { type: String },
    _phase: { state: true },       // idle | loading | ready | error
    _progress: { state: true },
    _error: { state: true },
  };

  constructor() {
    super();
    this.baseUrl = DEFAULT_BASE_URL;
    this.lod = 'auto';
    this._phase = 'idle';
    this._progress = 0;
    this._error = '';
    this._subs = [];
  }

  /** Engine options for subclasses to override. */
  engineOptions() { return {}; }
  controlOptions() { return {}; }
  /** Called once the model is on screen. */
  onReady() {}

  get explorer() { return this._handle ? this._handle.explorer : null; }
  get data() { return this._handle ? this._handle.data : null; }

  connectedCallback() {
    super.connectedCallback();
    // start when the viewer is about to scroll into view, not on page load
    this._io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        this._io.disconnect();
        this._boot();
      }
    }, { rootMargin: '300px' });
    this.updateComplete.then(() => this._io && this._io.observe(this));
  }

  disconnectedCallback() {
    super.disconnectedCallback();
    this._io?.disconnect();
    this._subs.forEach((off) => off());
    this._subs = [];
    this._handle?.destroy();
    this._handle = null;
    this._phase = 'idle';
  }

  async _boot() {
    if (this._phase !== 'idle') return;
    if (!webglAvailable()) {
      this._phase = 'error';
      this._error = 'This device cannot show the 3D model because WebGL is turned off or unsupported.';
      return;
    }
    this._phase = 'loading';
    await this.updateComplete;
    const canvas = this.renderRoot.querySelector('canvas');
    try {
      const handle = await createWebExplorer(canvas, { baseUrl: this.baseUrl, lod: this.lod, engine: this.engineOptions(), controls: this.controlOptions() });
      if (!this.isConnected) return handle.destroy();
      this._handle = handle;
      const ex = handle.explorer;
      this._subs.push(
        ex.on('progress', ({ stage, loaded, total }) => { if (stage === 'model' && total) this._progress = loaded / total; }),
        ex.on('error', ({ error }) => { if (this._phase !== 'ready') { this._phase = 'error'; this._error = error.message; } }),
      );
      this.bindEngine(ex);
      await ex.load();
      this._phase = 'ready';
      await this.updateComplete;
      this.onReady(ex);
      this.dispatchEvent(new CustomEvent('explorer-ready', { detail: { explorer: ex }, bubbles: true, composed: true }));
    } catch (error) {
      this._phase = 'error';
      this._error = error.message || 'The 3D model could not be loaded.';
    }
  }

  /** Subscribe to engine events; push the unsubscribe functions onto this._subs. */
  bindEngine() {}

  renderStatus() {
    if (this._phase === 'error') {
      return html`<div class="status is-error" role="alert"><p>${this._error}</p><button class="btn" @click=${() => { this._phase = 'idle'; this._boot(); }}>Try again</button></div>`;
    }
    if (this._phase === 'ready') return null;
    return html`<div class="status" role="status" aria-live="polite">
      <div class="meter"><i></i></div>
      <p>Loading the anatomy model${this._progress ? ` (${Math.round(this._progress * 100)}%)` : ''}</p>
    </div>`;
  }

  updated(changed) {
    if (changed.has('_progress')) this.renderRoot.querySelector('.meter i')?.style.setProperty('--p', String(Math.max(0.05, this._progress)));
  }
}
