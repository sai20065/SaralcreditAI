import voTimings from './voTimings.json';
import { FPS } from '../design/tokens';

type VOT = Record<string, { file: string; duration: number; frames60: number; text: string }>;
const VO = voTimings as VOT;

export const voFrames = (id: string): number => VO[id]?.frames60 ?? 0;
export const voFile = (id: string): string => VO[id]?.file ?? '';
export const voText = (id: string): string => VO[id]?.text ?? '';

// A scene is driven by a VO line: its length = VO length + lead-in + tail padding.
export interface Scene {
  id: string;
  voId?: string;        // narration clip (omit for music-only beats)
  lead: number;         // frames of visual before VO starts
  tail: number;         // frames held after VO ends
  fixed?: number;       // for music-only scenes: explicit length (frames)
}

export interface PlacedScene extends Scene {
  start: number;        // start frame within the set
  voStart: number;      // frame VO audio begins (absolute within set)
  voLen: number;        // VO length in frames
  length: number;       // total scene length in frames
  end: number;
}

// Lay scenes end-to-end; each scene length = lead + voLen + tail (or fixed).
export const layout = (scenes: Scene[]): PlacedScene[] => {
  let cursor = 0;
  return scenes.map((s) => {
    const voLen = s.voId ? voFrames(s.voId) : 0;
    const length = s.fixed ?? s.lead + voLen + s.tail;
    const placed: PlacedScene = {
      ...s,
      start: cursor,
      voStart: cursor + s.lead,
      voLen,
      length,
      end: cursor + length,
    };
    cursor += length;
    return placed;
  });
};

export const totalFrames = (placed: PlacedScene[]): number =>
  placed.length ? placed[placed.length - 1].end : 0;

export const SET_TARGET = FPS * 120; // 7200

// Lay out then stretch each scene's tail so the set hits `target` frames exactly.
export const layoutFit = (scenes: Scene[], target = SET_TARGET): PlacedScene[] => {
  const base = scenes.map((s) => ({
    ...s,
    voLen: s.voId ? voFrames(s.voId) : 0,
    rawLen: s.fixed ?? s.lead + (s.voId ? voFrames(s.voId) : 0) + s.tail,
  }));
  const rawTotal = base.reduce((a, b) => a + b.rawLen, 0);
  const deficit = Math.max(0, target - rawTotal);
  // Distribute the deficit proportional to each scene's raw length, so the
  // rhythm is preserved (short beats stay tight, footage beats breathe).
  const extras = base.map((s) => Math.floor((deficit * s.rawLen) / rawTotal));
  const assigned = extras.reduce((a, b) => a + b, 0);
  extras[extras.length - 1] += deficit - assigned; // remainder on the last scene
  let cursor = 0;
  return base.map((s, i) => {
    const extra = extras[i];
    const length = s.rawLen + extra;
    const placed: PlacedScene = {
      id: s.id, voId: s.voId, lead: s.lead, tail: s.tail + extra, fixed: s.fixed,
      start: cursor, voStart: cursor + s.lead, voLen: s.voLen, length, end: cursor + length,
    };
    cursor += length;
    return placed;
  });
};
