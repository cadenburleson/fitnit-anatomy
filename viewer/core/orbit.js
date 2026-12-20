// Camera rig: orbit / zoom / pan with inertia and animated presets.
// It is input-agnostic: adapters (DOM pointer events, React Native gestures)
// call rotate() / zoom() / pan() with deltas, so the same rig runs everywhere.
import * as THREE from 'three';

const DEG = Math.PI / 180;

/** Azimuth 0 = facing the model's front; positive = toward the model's left side. Polar 90 = eye level. */
export const CAMERA_PRESETS = {
  front: { azimuth: 0, polar: 86 },
  back: { azimuth: 180, polar: 86 },
  left: { azimuth: 90, polar: 86 },
  right: { azimuth: -90, polar: 86 },
  three_quarter: { azimuth: 32, polar: 80 },
  three_quarter_back: { azimuth: 148, polar: 80 },
};

const easeOut = (t) => 1 - Math.pow(1 - t, 3);

export class OrbitRig {
  /** @param {THREE.PerspectiveCamera} camera */
  constructor(camera) {
    this.camera = camera;
    this.target = new THREE.Vector3(0, 0.9, 0);
    this.azimuth = 0;
    this.polar = 86 * DEG;
    this.distance = 4;
    this.minDistance = 0.45;
    this.maxDistance = 9;
    this.minPolar = 6 * DEG;
    this.maxPolar = 174 * DEG;
    this.velocity = { azimuth: 0, polar: 0 };
    this.autoRotate = 0;          // rad/s
    this.dirty = true;
    this._anim = null;
    this._home = null;
    this.interacting = false;
  }

  /** Remember the framing that resetView() returns to. */
  setHome(target, distance, preset = 'three_quarter') {
    const p = CAMERA_PRESETS[preset];
    this._home = { target: target.clone(), distance, azimuth: p.azimuth * DEG, polar: p.polar * DEG };
  }

  /**
   * Distance at which a bounding sphere fits the part of the viewport that is free of UI.
   * @param {number} radius
   * @param {number} freeW  free width  / viewport height
   * @param {number} freeH  free height / viewport height (1 = whole viewport)
   */
  distanceFor(radius, freeW, freeH = 1) {
    const t = Math.tan((this.camera.fov * DEG) / 2);
    const half = Math.min(Math.atan(t * freeH), Math.atan(t * freeW));
    return (radius / Math.sin(half)) * 1.04;
  }

  rotate(dAzimuth, dPolar) {
    this._anim = null;
    this.azimuth += dAzimuth;
    this.polar = THREE.MathUtils.clamp(this.polar + dPolar, this.minPolar, this.maxPolar);
    this.velocity.azimuth = dAzimuth;
    this.velocity.polar = dPolar;
    this.dirty = true;
  }

  /** factor > 1 zooms out. */
  zoom(factor) {
    this._anim = null;
    this.distance = THREE.MathUtils.clamp(this.distance * factor, this.minDistance, this.maxDistance);
    this.dirty = true;
  }

  /** Pan in screen space; dx/dy are fractions of the viewport height. */
  pan(dx, dy) {
    this._anim = null;
    const scale = 2 * this.distance * Math.tan((this.camera.fov * DEG) / 2);
    const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, 0);
    const up = new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, 1);
    this.target.addScaledVector(right, -dx * scale).addScaledVector(up, dy * scale);
    this.dirty = true;
  }

  /** Animate to a pose. Any subset of {target, distance, azimuth, polar} (radians). */
  animateTo(to, duration = 0.7) {
    const from = { target: this.target.clone(), distance: this.distance, azimuth: this.azimuth, polar: this.polar };
    const goal = { target: to.target ? to.target.clone() : from.target, distance: to.distance ?? from.distance, azimuth: to.azimuth ?? from.azimuth, polar: to.polar ?? from.polar };
    // take the short way round
    goal.azimuth = from.azimuth + THREE.MathUtils.euclideanModulo(goal.azimuth - from.azimuth + Math.PI, 2 * Math.PI) - Math.PI;
    this.velocity.azimuth = this.velocity.polar = 0;
    if (duration <= 0) {
      Object.assign(this, { distance: goal.distance, azimuth: goal.azimuth, polar: goal.polar });
      this.target.copy(goal.target);
      this._anim = null;
    } else {
      this._anim = { from, goal, t: 0, duration };
    }
    this.dirty = true;
  }

  /**
   * Turn to a preset. With framing ({target, distance}) the camera also moves to that target and distance;
   * without it only the angles change and the current zoom and pan are kept.
   */
  setPreset(name, duration = 0.7, framing = null) {
    const p = CAMERA_PRESETS[name];
    if (!p) return false;
    this.animateTo({ azimuth: p.azimuth * DEG, polar: p.polar * DEG, ...(framing || {}) }, duration);
    return true;
  }

  reset(duration = 0.7) {
    if (this._home) this.animateTo(this._home, duration);
  }

  /** @returns {boolean} true if the camera moved this frame */
  update(dt) {
    let moved = this.dirty;
    if (this._anim) {
      const a = this._anim;
      a.t = Math.min(1, a.t + dt / a.duration);
      const k = easeOut(a.t);
      this.target.lerpVectors(a.from.target, a.goal.target, k);
      this.distance = THREE.MathUtils.lerp(a.from.distance, a.goal.distance, k);
      this.azimuth = THREE.MathUtils.lerp(a.from.azimuth, a.goal.azimuth, k);
      this.polar = THREE.MathUtils.lerp(a.from.polar, a.goal.polar, k);
      if (a.t >= 1) this._anim = null;
      moved = true;
    } else if (!this.interacting) {
      const v = this.velocity;
      if (Math.abs(v.azimuth) > 1e-5 || Math.abs(v.polar) > 1e-5) {
        this.azimuth += v.azimuth;
        this.polar = THREE.MathUtils.clamp(this.polar + v.polar, this.minPolar, this.maxPolar);
        const damp = Math.pow(0.0025, dt);   // frame-rate independent inertia
        v.azimuth *= damp;
        v.polar *= damp;
        moved = true;
      } else if (this.autoRotate) {
        this.azimuth += this.autoRotate * dt;
        moved = true;
      }
    }
    if (moved) {
      const sp = Math.sin(this.polar);
      this.camera.position.set(
        this.target.x + this.distance * sp * Math.sin(this.azimuth),
        this.target.y + this.distance * Math.cos(this.polar),
        this.target.z + this.distance * sp * Math.cos(this.azimuth),
      );
      this.camera.lookAt(this.target);
      this.camera.updateMatrixWorld();
    }
    this.dirty = false;
    return moved;
  }
}
