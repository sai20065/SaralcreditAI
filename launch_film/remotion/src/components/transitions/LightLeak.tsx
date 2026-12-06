import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { C } from '../../design/tokens';
import { easeInOutExpo } from '../../design/easings';

export interface LightLeakProps {
  triggerFrame: number;
  durationInFrames?: number;
  color?: string;
  /** Peak opacity 0-1. */
  peak?: number;
}

/** Overlay: a warm radial wash that sweeps left to right and fades. Place above your footage. */
export const LightLeak: React.FC<LightLeakProps> = ({
  triggerFrame,
  durationInFrames = 36,
  color = C.gold,
  peak = 0.85,
}) => {
  const frame = useCurrentFrame();
  const local = frame - triggerFrame;
  if (local < 0 || local > durationInFrames) return null;

  const t = interpolate(local, [0, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInOutExpo,
  });
  // Bell-shaped opacity: in over the first 35%, out over the rest.
  const opacity =
    interpolate(local / durationInFrames, [0, 0.35, 1], [0, peak, 0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'clamp',
    });

  const cx = -20 + t * 140; // % across the frame
  const cy = 45 + Math.sin(t * Math.PI) * 10;

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', mixBlendMode: 'screen', opacity }}>
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 55% 85% at ${cx}% ${cy}%, #FFFFFFCC 0%, ${color}EE 22%, ${color}66 48%, ${color}00 75%)`,
        }}
      />
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse 35% 60% at ${cx - 14}% ${cy + 8}%, ${C.alert}AA 0%, ${C.alert}00 70%)`,
        }}
      />
    </AbsoluteFill>
  );
};
