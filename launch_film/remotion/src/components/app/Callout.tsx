import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { C, HEIGHT, RADII, WIDTH } from '../../design/tokens';
import { easeInExpo, easeOutExpo } from '../../design/easings';
import { fonts } from '../../design/typeScale';

export interface CalloutProps {
  /** Target point (composition px) the arrow points at. */
  x: number;
  y: number;
  label: string;
  color?: string;
  durationInFrames?: number;
  /** Where the label sits relative to the target. Defaults to up-and-away from the nearest edge. */
  labelDx?: number;
  labelDy?: number;
  delay?: number;
}

const DRAW_FRAMES = 14;
const OUT_FRAMES = 10;

export const Callout: React.FC<CalloutProps> = ({
  x,
  y,
  label,
  color = C.gold,
  durationInFrames = 90,
  labelDx,
  labelDy,
  delay = 0,
}) => {
  const frame = useCurrentFrame() - delay;
  const { fps } = useVideoConfig();

  // Default: put the label towards the horizontal centre side so it never leaves the frame.
  const dx = labelDx ?? (x < WIDTH / 2 ? 260 : -260);
  const dy = labelDy ?? (y < HEIGHT / 2 ? 140 : -140);
  const ax = x + dx; // line starts here (label anchor)
  const ay = y + dy;

  if (frame < 0 || frame > durationInFrames) return null;

  const draw = interpolate(frame, [0, DRAW_FRAMES], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });
  const out = interpolate(frame, [durationInFrames - OUT_FRAMES, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInExpo,
  });

  const labelIn = interpolate(frame, [DRAW_FRAMES - 2, DRAW_FRAMES + 10], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });
  const dot = spring({ frame: frame - DRAW_FRAMES + 6, fps, config: { damping: 10, stiffness: 200, mass: 0.5 } });
  const pulse = interpolate((frame % 30) / 30, [0, 1], [0, 1]);

  // Line drawn from the label anchor toward the target.
  const lx = ax + (x - ax) * draw;
  const ly = ay + (y - ay) * draw;

  const labelAlign = dx >= 0 ? 'left' : 'right';

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', opacity: 1 - out }}>
      <svg width={WIDTH} height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} style={{ position: 'absolute' }}>
        <line x1={ax} y1={ay} x2={lx} y2={ly} stroke={color} strokeWidth={3} strokeLinecap="round" />
        <circle cx={x} cy={y} r={7 * Math.max(0, dot)} fill={color} />
        <circle cx={x} cy={y} r={7 + pulse * 22} fill="none" stroke={color} strokeWidth={2} opacity={(1 - pulse) * 0.7 * dot} />
      </svg>
      <div
        style={{
          position: 'absolute',
          left: labelAlign === 'left' ? ax : undefined,
          right: labelAlign === 'right' ? WIDTH - ax : undefined,
          top: ay - 26,
          transform: `translateY(${(1 - labelIn) * 12}px)`,
          opacity: labelIn,
          padding: '10px 22px',
          fontFamily: fonts.body,
          fontWeight: 600,
          fontSize: 26,
          color: C.paper,
          backgroundColor: color,
          borderRadius: RADII.pill,
          whiteSpace: 'nowrap',
          boxShadow: `0 8px 30px ${color}55`,
        }}
      >
        {label}
      </div>
    </AbsoluteFill>
  );
};
