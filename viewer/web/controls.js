// DOM input adapter: turns pointer / wheel / keyboard events into engine calls.
// Touch: one finger orbits, two fingers pinch-zoom and pan, tap selects, double-tap focuses.
// Mouse: drag orbits, wheel zooms, right- or shift-drag pans, hover highlights, click selects.
// Keyboard (canvas focused): arrows orbit, +/- zoom, 0 resets the view, Escape clears the selection.

const TAP_MOVE = 7;      // px
const TAP_TIME = 400;    // ms

/**
 * @param {HTMLCanvasElement} canvas
 * @param {import('../core/MuscleExplorer.js').MuscleExplorer} explorer
 * @param {{hover?: boolean, select?: boolean, zoom?: boolean, onTap?: (id: string|null) => void}} [opt]
 * @returns {() => void} detach
 */
export function attachControls(canvas, explorer, opt = {}) {
  const rig = explorer.rig;
  const pointers = new Map();
  let down = null;          // {x, y, t, moved}
  let pinch = null;         // {dist, cx, cy}
  let lastTap = 0;
  let lastTapAt = { x: 0, y: 0 };
  let hoverQueued = null;
  let hoverRaf = 0;
  const canHover = opt.hover !== false && window.matchMedia('(hover: hover) and (pointer: fine)').matches;

  const local = (e) => {
    const r = canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top, w: r.width, h: r.height };
  };

  const onDown = (e) => {
    canvas.setPointerCapture?.(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 1) {
      down = { x: e.clientX, y: e.clientY, t: performance.now(), moved: false, pan: e.button === 2 || e.shiftKey };
      rig.interacting = true;
      rig.velocity.azimuth = rig.velocity.polar = 0;
    } else if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { dist: Math.hypot(a.x - b.x, a.y - b.y), cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2 };
      if (down) down.moved = true;
    }
  };

  const onMove = (e) => {
    const p = pointers.get(e.pointerId);
    if (!p) {
      if (canHover && e.pointerType === 'mouse') queueHover(e);
      return;
    }
    const dx = e.clientX - p.x;
    const dy = e.clientY - p.y;
    p.x = e.clientX;
    p.y = e.clientY;
    const h = canvas.clientHeight || 1;
    if (pointers.size === 1 && down) {
      if (!down.moved && Math.hypot(e.clientX - down.x, e.clientY - down.y) > TAP_MOVE) down.moved = true;
      if (!down.moved) return;
      if (down.pan) rig.pan(dx / h, dy / h);
      else rig.rotate((-dx / h) * 3.2, (-dy / h) * 2.4);
      explorer.noteUserCamera();
    } else if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      const cx = (a.x + b.x) / 2;
      const cy = (a.y + b.y) / 2;
      if (opt.zoom !== false && dist > 0) rig.zoom(pinch.dist / dist);
      rig.pan((cx - pinch.cx) / h, (cy - pinch.cy) / h);
      pinch = { dist, cx, cy };
      explorer.noteUserCamera();
    }
  };

  const onUp = (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (pointers.size === 0) {
      rig.interacting = false;
      const d = down;
      down = null;
      if (d && !d.moved && performance.now() - d.t < TAP_TIME && e.type === 'pointerup') tap(e);
    }
  };

  const tap = (e) => {
    const { x, y } = local(e);
    const id = explorer.pick(x, y);
    const now = performance.now();
    // a double tap is two quick taps in the same place; quick taps on two different muscles are two selections
    const double = now - lastTap < 320 && Math.hypot(x - lastTapAt.x, y - lastTapAt.y) < 24;
    lastTap = double ? 0 : now;
    lastTapAt = { x, y };
    if (opt.onTap) opt.onTap(id, { double });
    if (opt.select === false) return;
    if (double && id) { explorer.selectMuscle(id); explorer.focusOn(id); }
    else if (double) explorer.resetView();
    else explorer.selectMuscle(id === explorer.state.selected ? null : id);
  };

  const queueHover = (e) => {
    hoverQueued = local(e);
    if (hoverRaf) return;
    hoverRaf = requestAnimationFrame(() => {
      hoverRaf = 0;
      if (!hoverQueued || pointers.size) return;
      const id = explorer.pick(hoverQueued.x, hoverQueued.y);
      explorer.hoverMuscle(id);
      canvas.classList.toggle('is-pointing', !!id);
    });
  };

  const onLeave = () => {
    hoverQueued = null;
    explorer.hoverMuscle(null);
    canvas.classList.remove('is-pointing');
  };

  const onWheel = (e) => {
    if (opt.zoom === false) return;
    // let the page scroll unless the user is clearly zooming (ctrl/pinch) or the viewer owns the viewport
    if (opt.wheel === 'ctrl' && !e.ctrlKey) return;
    e.preventDefault();
    rig.zoom(Math.exp(e.deltaY * (e.ctrlKey ? 0.01 : 0.0012)));
    explorer.noteUserCamera();
  };

  const onKey = (e) => {
    const step = 0.12;
    switch (e.key) {
      case 'ArrowLeft': rig.rotate(-step, 0); break;
      case 'ArrowRight': rig.rotate(step, 0); break;
      case 'ArrowUp': rig.rotate(0, -step * 0.7); break;
      case 'ArrowDown': rig.rotate(0, step * 0.7); break;
      case '+': case '=': rig.zoom(0.88); break;
      case '-': case '_': rig.zoom(1.14); break;
      case '0': explorer.resetView(); break;
      case 'Escape': explorer.selectMuscle(null); break;
      default: return;
    }
    rig.velocity.azimuth = rig.velocity.polar = 0;
    explorer.noteUserCamera();
    e.preventDefault();
  };

  const noMenu = (e) => e.preventDefault();
  canvas.addEventListener('pointerdown', onDown);
  canvas.addEventListener('pointermove', onMove);
  canvas.addEventListener('pointerup', onUp);
  canvas.addEventListener('pointercancel', onUp);
  canvas.addEventListener('pointerleave', onLeave);
  canvas.addEventListener('wheel', onWheel, { passive: false });
  canvas.addEventListener('keydown', onKey);
  canvas.addEventListener('contextmenu', noMenu);

  return () => {
    if (hoverRaf) cancelAnimationFrame(hoverRaf);
    canvas.removeEventListener('pointerdown', onDown);
    canvas.removeEventListener('pointermove', onMove);
    canvas.removeEventListener('pointerup', onUp);
    canvas.removeEventListener('pointercancel', onUp);
    canvas.removeEventListener('pointerleave', onLeave);
    canvas.removeEventListener('wheel', onWheel);
    canvas.removeEventListener('keydown', onKey);
    canvas.removeEventListener('contextmenu', noMenu);
  };
}
