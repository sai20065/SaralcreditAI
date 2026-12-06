import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { C } from '../../design/tokens';
import { easeInExpo, easeOutExpo } from '../../design/easings';

export interface FilmBurnProps {
  triggerFrame: number;
  durationInFrames?: number;
}

/** Overlay: hot white edges creep in towards the centre, then recede. */
export const FilmBurn: React.FC<FilmBurnProps> = ({ triggerFrame, durationInFrames = 30 }) => {
  const frame = useCurrentFrame();
  const local = frame - triggerFrame;
  if (local < 0 || local > durationInFrames) return null;

  const half = durationInFrames / 2;
  const grow = interpolate(local, [0, half], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });
  const recede = interpolate(local, [half, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInExpo,
  });
  const amount = grow * (1 - recede); // 0..1..0

  // Slight flicker, deterministic.
  const flicker = 0.92 + 0.08 * Math.sin(local * 2.7) * Math.cos(local * 1.3);

  // Transparent inner radius shrinks as the burn creeps in.
  const clearStop = 100 - amount * 62; // % where the burn starts
  const solidStop = Math.min(100, clearStop + 28);

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', mixBlendMode: 'screen', opacity: flicker }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 75% 75% at 50% 50%, #FFFFFF00 ${clearStop - 22}%, ${C.alert}88 ${clearStop}%, #FFE9B8EE ${solidStop - 8}%, #FFFFFF ${solidStop}%)`,
        }}
      />
      <AbsoluteFill
        style={{
          boxShadow: `inset 0 0 ${60 + amount * 220}px ${amount * 60}px rgba(255,255,255,${0.35 + amount * 0.55})`,
        }}
      />
    </AbsoluteFill>
  );
};
