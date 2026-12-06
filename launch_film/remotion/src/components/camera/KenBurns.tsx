import React from 'react';
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from 'remotion';

export interface KenBurnsProps {
  children: React.ReactNode;
  startScale?: number;
  endScale?: number;
  /** Pan offsets in pixels (applied before scale, so they move with the zoom). */
  startX?: number;
  startY?: number;
  endX?: number;
  endY?: number;
  durationInFrames: number;
}

const smooth = Easing.inOut(Easing.cubic);

export const KenBurns: React.FC<KenBurnsProps> = ({
  children,
  startScale = 1,
  endScale = 1.12,
  startX = 0,
  startY = 0,
  endX = 0,
  endY = 0,
  durationInFrames,
}) => {
  const frame = useCurrentFrame();
  const t = interpolate(frame, [0, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: smooth,
  });
  const scale = startScale + (endScale - startScale) * t;
  const x = startX + (endX - startX) * t;
  const y = startY + (endY - startY) * t;

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <AbsoluteFill
        style={{
          transform: `scale(${scale}) translate(${x}px, ${y}px)`,
          transformOrigin: '50% 50%',
          willChange: 'transform',
        }}
      >
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
