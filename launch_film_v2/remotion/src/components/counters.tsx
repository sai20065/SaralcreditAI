import React from 'react';
import { useCurrentFrame, useVideoConfig, interpolate, spring } from 'remotion';
import { C, FONT, TYPE, WEIGHT, GRAD } from '../design/tokens';
import { outExpo, SPRING_SNAP } from '../design/easings';

const fmtIN = (n: number) => Math.round(n).toLocaleString('en-IN');

// ---- CounterUp: animated number in Indian grouping ----
export const CounterUp: React.FC<{
  from?: number; to: number; durationInFrames?: number; startFrame?: number;
  prefix?: string; suffix?: string; size?: number; color?: string; gradient?: string;
}> = ({
  from = 0, to, durationInFrames = 60, startFrame = 0,
  prefix = '', suffix = '', size = TYPE.headline, color = C.ink, gradient,
}) => {
  const frame = useCurrentFrame();
  const v = interpolate(frame - startFrame, [0, durationInFrames], [from, to], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo,
  });
  const txt = `${prefix}${fmtIN(v)}${suffix}`;
  const base: React.CSSProperties = { fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: size, fontVariantNumeric: 'tabular-nums' };
  if (gradient) {
    return <span style={{ ...base, backgroundImage: gradient, WebkitBackgroundClip: 'text', backgroundClip: 'text', WebkitTextFillColor: 'transparent', color: 'transparent' }}>{txt}</span>;
  }
  return <span style={{ ...base, color }}>{txt}</span>;
};

// ---- StatSlam: a stat label + big number slamming in with a shake ----
export const StatSlam: React.FC<{
  value: string; label?: string; startFrame?: number; color?: string; gradient?: string;
}> = ({ value, label, startFrame = 0, color = C.ink, gradient = GRAD.product }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lf = frame - startFrame;
  const s = spring({ frame: lf, fps, config: SPRING_SNAP });
  const shake = lf >= 0 && lf < 9 ? Math.sin(lf * 3) * (9 - lf) : 0;
  const o = interpolate(lf, [0, 5], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  // Scale font down for long strings so it never touches the frame edges.
  const size = value.length > 14 ? 110 : value.length > 9 ? 150 : TYPE.headlineMax;
  return (
    <div style={{
      display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16,
      transform: `translateX(${shake}px) scale(${0.4 + s * 0.6})`, opacity: o,
      maxWidth: 1700, textAlign: 'center',
    }}>
      <span style={{
        fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: size,
        backgroundImage: gradient, WebkitBackgroundClip: 'text', backgroundClip: 'text',
        WebkitTextFillColor: 'transparent', color: 'transparent', lineHeight: 1.05,
      }}>{value}</span>
      {label && (
        <span style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.subhead, color }}>{label}</span>
      )}
    </div>
  );
};
