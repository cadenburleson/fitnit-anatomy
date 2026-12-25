// React Native adapter for the Muscle Explorer engine (Expo: expo-gl + react-native-gesture-handler).
//
// The same engine, data and animation clips as the website run here on a native GL surface. Geometry comes
// from the `dist/app/anatomy/` GLBs, which are quantized but not meshopt-compressed because Hermes has no WebAssembly.
//
//   <MuscleExplorerView files={ANATOMY_FILES} data={ANATOMY_DATA} exercise="squat"
//       onReady={(explorer) => ...} onSelect={(id) => ...} onPlayback={(pb) => ...} />
//
// Deep muscles that an exercise works glow through the surface; deep.mobile.glb is read the first time one is needed.
// onHighlights receives `items` (one HighlightInfo per highlighted muscle) for a list next to the model.
//
// One finger orbits, pinch zooms, two fingers pan, tap selects, double tap zooms to the muscle.
import React, { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import { ActivityIndicator, PixelRatio, StyleSheet, Text, View, type LayoutChangeEvent, type StyleProp, type ViewStyle } from 'react-native';
import { GLView, type ExpoWebGLRenderingContext } from 'expo-gl';
import { Asset } from 'expo-asset';
import { File } from 'expo-file-system';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import { MuscleExplorer, type ClipMeta, type ExercisesJson, type HighlightInfo, type MusclesJson, type Playback, type Role } from '../core/index';

export interface AnatomyData { muscles: MusclesJson; exercises: ExercisesJson; clips: ClipMeta[] }

export interface MuscleExplorerViewProps {
  /** Metro asset ids keyed by relative path: "body.mobile.glb", "deep.mobile.glb", "clips/squat.glb", ... */
  files: Record<string, number>;
  data: AnatomyData;
  /** Exercise id from exercises.json: highlights by role and plays its clip. */
  exercise?: string | null;
  variation?: string | null;
  /** Muscle ids to highlight as primary (when no exercise is given). */
  muscles?: string[];
  /** Fitnit region slugs for exercises that only know regions (chest, biceps, gluteal ...). */
  regionsPrimary?: string[];
  regionsSecondary?: string[];
  paused?: boolean;
  autoRotate?: boolean;
  /** UI drawn over the view, in points, so the model is framed in the free area. */
  insets?: { top?: number; bottom?: number; left?: number; right?: number };
  onReady?: (explorer: MuscleExplorer) => void;
  onSelect?: (id: string | null) => void;
  onPlayback?: (playback: Playback | null) => void;
  /** map: node id -> role as requested; items: how each one is drawn (own mesh, deep on a cover, or not at all). */
  onHighlights?: (map: Map<string, Role>, items: HighlightInfo[]) => void;
  onError?: (error: Error) => void;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
}

export interface MuscleExplorerHandle { explorer: MuscleExplorer | null }

async function readAsset(moduleId: number): Promise<ArrayBuffer> {
  const asset = Asset.fromModule(moduleId);
  if (!asset.localUri) await asset.downloadAsync();
  const uri = asset.localUri ?? asset.uri;
  return new File(uri).arrayBuffer();
}

/** expo-gl logs a warning for every pixelStorei parameter it does not implement; three.js sets them on each upload. */
function quietPixelStore(gl: ExpoWebGLRenderingContext) {
  const original = gl.pixelStorei.bind(gl);
  const supported = new Set<number>([gl.UNPACK_FLIP_Y_WEBGL]);
  gl.pixelStorei = ((pname: number, param: number | boolean) => {
    if (supported.has(pname)) original(pname, param as number);
  }) as typeof gl.pixelStorei;
}

export const MuscleExplorerView = forwardRef<MuscleExplorerHandle, MuscleExplorerViewProps>(function MuscleExplorerView(props, ref) {
  const { files, data, exercise, variation, muscles, regionsPrimary, regionsSecondary, paused, autoRotate, insets, style } = props;
  const explorerRef = useRef<MuscleExplorer | null>(null);
  const sizeRef = useRef({ w: 1, h: 1 });
  const cb = useRef(props);
  cb.current = props;
  const [phase, setPhase] = useState<'loading' | 'ready' | 'error'>('loading');
  const [message, setMessage] = useState('');

  useImperativeHandle(ref, () => ({ get explorer() { return explorerRef.current; } }), []);

  const applyContent = useCallback(() => {
    const ex = explorerRef.current;
    if (!ex || !ex.state.ready) return;
    ex.setAutoRotate(autoRotate ? 0.25 : 0);
    if (exercise && ex.exerciseDb.get(exercise)) {
      ex.setExercise(exercise, { variation: variation ?? null, play: !paused });
    } else if (muscles && muscles.length) {
      ex.setExercise(null, { camera: false });
      ex.highlightMuscles(muscles.filter((id) => ex.muscleDb.has(id)), 'primary');
    } else if ((regionsPrimary && regionsPrimary.length) || (regionsSecondary && regionsSecondary.length)) {
      ex.setExercise(null, { camera: false });
      ex.highlightMuscles(ex.exerciseDb.highlightsFromRegions(regionsPrimary ?? [], regionsSecondary ?? []));
    } else {
      ex.setExercise(null);
    }
  }, [exercise, variation, muscles, regionsPrimary, regionsSecondary, paused, autoRotate]);

  useEffect(() => { applyContent(); }, [applyContent]);
  useEffect(() => { explorerRef.current?.setInsets(insets ?? {}); }, [insets?.top, insets?.bottom, insets?.left, insets?.right]);
  useEffect(() => () => { explorerRef.current?.dispose(); explorerRef.current = null; }, []);

  const onContextCreate = useCallback(async (gl: ExpoWebGLRenderingContext) => {
    try {
      quietPixelStore(gl);
      const scale = PixelRatio.get();
      const canvas = {
        width: gl.drawingBufferWidth,
        height: gl.drawingBufferHeight,
        clientWidth: gl.drawingBufferWidth / scale,
        clientHeight: gl.drawingBufferHeight / scale,
        style: {},
        addEventListener() {},
        removeEventListener() {},
        getContext: () => gl,
      };
      const explorer = new MuscleExplorer({
        canvas,
        context: gl,
        data,
        assets: {
          lod: 'mobile',
          resolve: (file) => file,
          loadBuffer: (file) => {
            const id = files[file];
            if (id === undefined) return Promise.reject(new Error(`Anatomy asset not bundled: ${file}`));
            return readAsset(id);
          },
        },
        antialias: false,          // GLView does MSAA itself (msaaSamples)
        environment: false,        // direct lights only: PMREM needs float render targets some devices lack
        fibreSize: 512,            // computed in JS at start-up: keep it quick on a phone
        maxPixelRatio: 3,
        onAfterRender: () => gl.endFrameEXP(),
      });
      explorerRef.current = explorer;
      explorer.on('select', ({ id }) => cb.current.onSelect?.(id));
      explorer.on('playback', (pb) => cb.current.onPlayback?.(pb ? { ...pb } : null));
      explorer.on('highlights', ({ map, items }) => cb.current.onHighlights?.(map, items));
      explorer.on('error', ({ error }) => cb.current.onError?.(error));
      if (sizeRef.current.w <= 1) sizeRef.current = { w: gl.drawingBufferWidth / scale, h: gl.drawingBufferHeight / scale };
      explorer.setSize(sizeRef.current.w, sizeRef.current.h, gl.drawingBufferWidth / sizeRef.current.w);
      explorer.setInsets(cb.current.insets ?? {});
      await explorer.load();
      setPhase('ready');
      cb.current.onReady?.(explorer);
      applyContent();
    } catch (e) {
      const error = e instanceof Error ? e : new Error(String(e));
      setMessage(error.message);
      setPhase('error');
      cb.current.onError?.(error);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onLayout = useCallback((e: LayoutChangeEvent) => {
    const { width, height } = e.nativeEvent.layout;
    sizeRef.current = { w: Math.max(1, width), h: Math.max(1, height) };
    explorerRef.current?.setSize(sizeRef.current.w, sizeRef.current.h, PixelRatio.get());
  }, []);

  const gesture = useMemo(() => {
    const rig = () => explorerRef.current?.rig;
    const begin = () => { const r = rig(); if (r) { r.interacting = true; r.velocity.azimuth = 0; r.velocity.polar = 0; } };
    const end = () => { const r = rig(); if (r) r.interacting = false; };
    const orbit = Gesture.Pan().runOnJS(true).maxPointers(1).minDistance(6)
      .onBegin(begin)
      .onChange((e) => { const h = sizeRef.current.h; rig()?.rotate((-e.changeX / h) * 3.2, (-e.changeY / h) * 2.4); explorerRef.current?.noteUserCamera(); })
      .onFinalize(end);
    const pan = Gesture.Pan().runOnJS(true).minPointers(2)
      .onChange((e) => { const h = sizeRef.current.h; rig()?.pan(e.changeX / h, e.changeY / h); explorerRef.current?.noteUserCamera(); });
    const pinch = Gesture.Pinch().runOnJS(true)
      .onChange((e) => { if (e.scaleChange > 0) rig()?.zoom(1 / e.scaleChange); explorerRef.current?.noteUserCamera(); });
    const doubleTap = Gesture.Tap().runOnJS(true).numberOfTaps(2).maxDistance(12)
      .onEnd((e, ok) => {
        const ex = explorerRef.current;
        if (!ok || !ex) return;
        const id = ex.pick(e.x, e.y);
        if (id) { ex.selectMuscle(id); ex.focusOn(id); } else ex.resetView();
      });
    const tap = Gesture.Tap().runOnJS(true).maxDistance(10).requireExternalGestureToFail(doubleTap)
      .onEnd((e, ok) => {
        const ex = explorerRef.current;
        if (!ok || !ex) return;
        const id = ex.pick(e.x, e.y);
        ex.selectMuscle(id === ex.state.selected ? null : id);
      });
    return Gesture.Simultaneous(Gesture.Simultaneous(pinch, pan), Gesture.Exclusive(orbit, doubleTap, tap));
  }, []);

  return (
    <View style={[styles.root, style]} onLayout={onLayout}>
      <GestureDetector gesture={gesture}>
        <View style={StyleSheet.absoluteFill} accessible accessibilityRole="image"
          accessibilityLabel={props.accessibilityLabel ?? '3D muscle model. Drag to rotate, pinch to zoom, tap a muscle to select it.'}>
          <GLView style={StyleSheet.absoluteFill} msaaSamples={4} onContextCreate={onContextCreate} />
        </View>
      </GestureDetector>
      {phase !== 'ready' && (
        <View style={styles.status} pointerEvents="none">
          {phase === 'loading' ? <ActivityIndicator color="#49DE80" /> : null}
          <Text style={styles.statusText}>{phase === 'loading' ? 'Loading the anatomy model' : message || 'The 3D model could not be loaded.'}</Text>
        </View>
      )}
    </View>
  );
});

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#0a0a0a', overflow: 'hidden' },
  status: { position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center', gap: 10, padding: 24 },
  statusText: { color: '#9ca3af', fontSize: 14, textAlign: 'center' },
});
