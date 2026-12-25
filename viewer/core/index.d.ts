// Types for the shared Muscle Explorer engine (viewer/core). Hand-maintained alongside the JS.

export type Role = 'primary' | 'secondary' | 'stabilizer';
export type Side = 'left' | 'right' | 'center';
export type BodyLayer = 'superficial' | 'deep' | 'all';
export type CameraPreset = 'front' | 'back' | 'left' | 'right' | 'three_quarter' | 'three_quarter_back';
export type PhaseType = 'concentric' | 'eccentric' | 'hold' | 'isometric' | 'inhale' | 'exhale';
export type Vec3 = [number, number, number];

export interface MuscleGeometry { centroid: Vec3; min: Vec3; max: Vec3; axis: Vec3; length: number }

export interface Muscle {
  id: string;
  name: string;
  commonName: string;
  group: string;
  layer: 'superficial' | 'deep';
  kind: 'muscle' | 'connective';
  region: string | null;
  paired: boolean;
  sides: Side[];
  description: string;
  origin: string;
  insertion: string;
  actions: string[];
  review: boolean;
  reviewNote?: string;
  bones: string[];
  geometry: Partial<Record<Side, MuscleGeometry>> | null;
  exercises: Record<Role, string[]>;
  /** Single-surface bodies only: false when the asset has no mesh for this muscle. */
  mesh?: boolean;
  meshSides?: Side[];
  /** Visible muscle this one is drawn on when it has no mesh (null = no surface is lit; text only). */
  standIn?: string | null;
  /** 'under': the stand-in covers this muscle. 'beside': the stand-in is the nearest visible surface. */
  standInRelation?: 'under' | 'beside' | null;
}

/** Where a muscle is drawn on the loaded body (MuscleDatabase.placement). */
export interface MusclePlacement {
  id: string;
  /** 'mesh': its own mesh. 'cover': drawn on `cover` in the deep style. 'none': not drawn, name it in text. */
  drawn: 'mesh' | 'cover' | 'none';
  cover: string | null;
  relation: 'under' | 'beside' | null;
  /** Text the viewer appends to labels, e.g. "deep, under Trapezius, middle part" ('' for 'mesh'). */
  note: string;
}

/** One highlighted muscle as drawn (MuscleExplorer.describeHighlights, 'highlights' event). */
export interface HighlightInfo {
  /** Node or base id as highlighted. */
  id: string;
  role: Role;
  drawn: 'mesh' | 'cover' | 'none';
  /** Node ids of the meshes lit for it (its own, or its cover's). */
  on: string[];
  cover: string | null;
  relation: 'under' | 'beside' | null;
  /** Display label, e.g. "Rhomboid major (deep, under Trapezius, middle part)". */
  label: string;
}

/** What the loaded asset contains (muscles.json "asset"; absent = layered model with a skeleton mesh). */
export interface AssetInfo { body?: string; layers: ('superficial' | 'deep')[]; skeleton: boolean; surface?: boolean; fibres?: boolean }

export interface MusclesJson {
  version: number;
  asset?: AssetInfo;
  groups: { id: string; name: string }[];
  regions: string[];
  attribution: { work: string; author: string; license: string; url: string; text: string }[];
  muscles: Muscle[];
}

export interface ExerciseVariation {
  id: string;
  name: string;
  note: string;
  promote?: Partial<Record<Role, string[]>>;
  demote?: Partial<Record<Role, string[]>>;
  remove?: string[];
}

export interface Exercise {
  id: string;
  name: string;
  category: string;
  equipment: string;
  clip: string | null;
  camera: CameraPreset;
  librarySlugs: string[];
  summary: string;
  muscles: Record<Role, string[]>;
  variations?: ExerciseVariation[];
  notes?: string;
  sources?: string[];
}

export interface ExercisesJson { version: number; disclaimer: string; exercises: Exercise[] }

export interface ClipMeta {
  id: string;
  name: string;
  duration: number;
  fps: number;
  frames: number;
  loop: boolean;
  static: boolean;
  phases: { type: PhaseType; start: number; end: number }[];
  props: string[];
  bounds: { center: Vec3; radius: number };
}

export interface Playback {
  clip: string;
  playing: boolean;
  time: number;
  duration: number;
  progress: number;
  speed: number;
  phase: PhaseType | null;
}

export class MuscleDatabase {
  constructor(json: MusclesJson);
  muscles: Muscle[];
  groups: { id: string; name: string }[];
  attribution: MusclesJson['attribution'];
  get(id: string): Muscle | null;
  has(id: string): boolean;
  baseOf(id: string): string | null;
  sideOf(id: string): Side | null;
  nodeIds(id: string): string[];
  expand(ids: string[]): string[];
  inGroup(group: string): Muscle[];
  inRegion(slug: string): Muscle[];
  onLayer(layer: 'superficial' | 'deep'): Muscle[];
  search(query: string, limit?: number): Muscle[];
  placement(id: string): MusclePlacement | null;
  /** Name (+ side), plus the placement note for muscles drawn on a cover unless {placement: false}. */
  label(id: string, opt?: { placement?: boolean }): string;
}

export class ExerciseDatabase {
  constructor(json: ExercisesJson, muscles: MuscleDatabase, clips?: ClipMeta[]);
  disclaimer: string;
  exercises: Exercise[];
  clips: Map<string, ClipMeta>;
  get(id: string): Exercise | null;
  list(): Exercise[];
  animated(): Exercise[];
  clip(exerciseId: string): ClipMeta | null;
  roles(exerciseId: string, variationId?: string | null): Record<Role, string[]>;
  highlights(exerciseId: string, variationId?: string | null): Map<string, Role>;
  forMuscle(id: string): Record<Role, Exercise[]>;
  search(query: string, limit?: number): Exercise[];
  highlightsFromRegions(primary?: string[], secondary?: string[], opt?: { includeDeep?: boolean }): Map<string, Role>;
}

export function validateExercises(json: ExercisesJson, muscles: MuscleDatabase): string[];
export const ROLES: Role[];
export const SIDES: Side[];

export interface OrbitRig {
  azimuth: number;
  polar: number;
  distance: number;
  autoRotate: number;
  interacting: boolean;
  velocity: { azimuth: number; polar: number };
  rotate(dAzimuth: number, dPolar: number): void;
  zoom(factor: number): void;
  pan(dx: number, dy: number): void;
  /** With framing, also move to that target and distance (MuscleExplorer.setCameraPreset passes the body's). */
  setPreset(name: CameraPreset, duration?: number, framing?: { target: { x: number; y: number; z: number }; distance: number } | null): boolean;
  reset(duration?: number): void;
}

export interface ExplorerAssets {
  baseUrl?: string;
  clipsUrl?: string;
  lod?: 'high' | 'mobile';
  /** Map a relative file ("body.mobile.glb", "clips/squat.glb") to whatever loadBuffer understands. */
  resolve?: (file: string) => string;
  loadBuffer?: (url: string, onProgress?: (loaded: number, total: number) => void) => Promise<ArrayBuffer>;
  meshoptDecoder?: unknown;
}

export interface ExplorerOptions {
  canvas: unknown;
  context?: unknown;
  data: { muscles: MusclesJson; exercises: ExercisesJson; clips?: ClipMeta[] };
  assets: ExplorerAssets;
  /** deep = stripe colour of the deep style (a deep muscle drawn on the muscle covering it). */
  theme?: Partial<Record<'primary' | 'secondary' | 'stabilizer' | 'deep' | 'selected' | 'hover' | 'rim' | 'background', string>>;
  environment?: boolean;
  /** Muscle-fibre detail texture, computed at start-up (default true). */
  fibres?: boolean;
  /** Its width in pixels (default 1024). */
  fibreSize?: number;
  /** Belly swelling as a muscle shortens: 1 keeps its volume (default), 0 = off, above 1 exaggerates. */
  bulge?: number;
  maxPixelRatio?: number;
  antialias?: boolean;
  initialPreset?: CameraPreset;
  onAfterRender?: () => void;
  /** A ready renderer to use instead of creating a WebGLRenderer (custom pipelines, tests). */
  renderer?: unknown;
}

export interface ExplorerState {
  ready: boolean;
  layer: BodyLayer;
  deepLoaded: boolean;
  selected: string | null;
  hovered: string | null;
  exercise: string | null;
  variation: string | null;
  highlights: Map<string, Role>;
  isolation: { ids: Set<string>; mode: 'fade' | 'hide' } | null;
  pulse: boolean;
  playback: Playback | null;
}

export interface ExplorerEvents {
  progress: { stage: 'model' | 'deep' | 'clip'; loaded: number; total: number };
  ready: Record<string, never>;
  error: { error: Error; contextLost?: boolean };
  select: { id: string | null; base: string | null };
  hover: { id: string | null };
  exercise: { id: string | null; variation: string | null };
  highlights: { map: Map<string, Role>; items: HighlightInfo[] };
  layer: { layer: BodyLayer; loading: boolean };
  isolate: ExplorerState['isolation'];
  camera: { preset: string };
  playback: Playback | null;
  frame: { label: { id: string; x: number; y: number; visible: boolean } | null };
}

export class MuscleExplorer {
  constructor(options: ExplorerOptions);
  readonly state: ExplorerState;
  readonly muscleDb: MuscleDatabase;
  readonly exerciseDb: ExerciseDatabase;
  readonly rig: OrbitRig;
  /** layers present (the layer switch only makes sense when deep is true), skeleton mesh present */
  readonly capabilities: { layers: ('superficial' | 'deep')[]; deep: boolean; skeleton: boolean; surface: boolean; fibres: boolean };
  on<K extends keyof ExplorerEvents>(name: K, cb: (payload: ExplorerEvents[K]) => void): () => void;
  getState(): ExplorerState;
  load(): Promise<void>;
  selectMuscle(id: string | null, opt?: { focus?: boolean }): string | null;
  hoverMuscle(id: string | null): void;
  highlightMuscles(ids: string[] | Map<string, Role> | Record<string, Role>, roles?: Role | Role[]): Map<string, Role>;
  clearHighlights(): Map<string, Role>;
  /** How each highlighted muscle is drawn: own mesh, on a cover in the deep style, or not at all. */
  describeHighlights(): HighlightInfo[];
  setExercise(id: string | null, opt?: { variation?: string | null; play?: boolean; camera?: boolean }): Promise<Exercise | null>;
  playAnimation(clipId: string, opt?: { loop?: boolean; speed?: number; fade?: number }): Promise<boolean>;
  pause(): void;
  resume(): void;
  togglePlay(): void;
  seek(fraction: number): void;
  setSpeed(speed: number): void;
  resetPose(): void;
  setBodyLayer(layer: BodyLayer): Promise<void>;
  isolate(ids: string[], opt?: { mode?: 'fade' | 'hide' }): void;
  isolateGroup(group: string, opt?: { mode?: 'fade' | 'hide' }): void;
  isolateHighlighted(opt?: { mode?: 'fade' | 'hide' }): void;
  clearIsolation(): void;
  setPulse(on: boolean): void;
  setAutoRotate(radPerSec: number): void;
  resetView(): void;
  /** Turn to a preset and frame the whole body (or the current clip), replacing any close-up or zoom. */
  setCameraPreset(name: CameraPreset, opt?: { duration?: number }): void;
  focusOn(id: string): void;
  pick(x: number, y: number): string | null;
  setSize(width: number, height: number, pixelRatio?: number): void;
  setInsets(insets: { left?: number; right?: number; top?: number; bottom?: number }): void;
  noteUserCamera(): void;
  start(): void;
  stop(): void;
  update(dt: number, time?: number): boolean;
  dispose(): void;
}

export const CAMERA_PRESETS: Record<CameraPreset, { azimuth: number; polar: number }>;
export const DEFAULT_THEME: Record<string, string>;
export const ROLE_STYLE: Record<Role, { tint: number; glow: number; pulse: number; hatch: number }>;
