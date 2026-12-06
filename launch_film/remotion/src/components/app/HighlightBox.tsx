import React from 'react';
import { interpolate, useCurrentFrame, useVideoConfig } from 'remotion';
import { C, RADII } from '../../design/tokens';
import { easeOutExpo } from '../../design/easings';

export interface HighlightBoxProps {
  x: number;
  y: number;
  width: number;
  height: number;
  color?: string;
  /** Pulses per second. */
  pulseSpeed?: number;
  borderWidth?: number;
  delay?: number;
}

export const HighlightBox: React.FC<HighlightBoxProps> = ({
  x,
  y,
  width,
  height,
  color = C.teal,
  pulseSpeed = 1,
  borderWidth = 4,
  delay = 0,
}) => {
  const frame = useCurrentFrame() - delay;
  const { fps } = useVideoConfig();

  const appear = interpolate(frame, [0, 12], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });
  if (frame < 0) return null;

  const phase = (frame / fps) * pulseSpeed * Math.PI * 2;
  const wave = 0.5 + 0.5 * Math.sin(phase); // 0..1
  const opacity = (0.55 + 0.45 * wave) * appear;
  const grow = 6 * wave;
  const scale = interpolate(appear, [0, 1], [1.08, 1]);

  return (
    <div
      style={{
        position: 'absolute',
        left: x - grow,
        top: y - grow,
        width: width + grow * 2,
        height: height + grow * 2,
        boxSizing: 'border-box',
        border: `${borderWidth}px solid ${color}`,
        borderRadius: RADII.md,
        opacity,
        transform: `scale(${scale})`,
        boxShadow: `0 0 ${20 + wave * 24}px ${color}88, inset 0 0 ${16 + wave * 16}px ${color}33`,
        pointerEvents: 'none',
      }}
    />
  );
};
