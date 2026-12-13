import React from 'react';
import { useCurrentFrame, useVideoConfig, interpolate, AbsoluteFill, random } from 'remotion';
import { C } from '../design/tokens';
import { outExpo, inOutExpo } from '../design/easings';

// ---- AuroraBackground: slow drifting dark-teal/violet aurora on near-black ----
export const AuroraBackground: React.FC<{ hueShift?: number }> = ({ hueShift = 0 }) => {
  const frame = useCurrentFrame();
  const t = frame / 60;
  const x1 = 30 + Math.sin(t * 0.3) * 15;
  const y1 = 30 + Math.cos(t * 0.23) * 12;
  const x2 = 70 + Math.cos(t * 0.19) * 15;
  const y2 = 65 + Math.sin(t * 0.27) * 12;
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg }}>
      <AbsoluteFill style={{
        background: `radial-gradient(40% 50% at ${x1}% ${y1}%, rgba(46,230,214,0.12), transparent 70%),
                     radial-gradient(45% 55% at ${x2}% ${y2}%, rgba(139,92,246,0.12), transparent 70%)`,
        filter: `hue-rotate(${hueShift}deg)`,
      }} />
    </AbsoluteFill>
  );
};

// ---- FilmGrain: animated noise, FOOTAGE LAYERS ONLY (never over text) ----
export const FilmGrain: React.FC<{ intensity?: number }> = ({ intensity = 0.06 }) => {
  const frame = useCurrentFrame();
  const seed = frame % 8;
  return (
    <AbsoluteFill style={{
      opacity: intensity, mixBlendMode: 'overlay', pointerEvents: 'none',
      backgroundImage: `url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='200' height='200'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' seed='${seed}' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")`,
      backgroundSize: '400px 400px',
    }} />
  );
};

// ---- Vignette ----
export const Vignette: React.FC<{ intensity?: number }> = ({ intensity = 0.5 }) => (
  <AbsoluteFill style={{
    background: `radial-gradient(ellipse at center, transparent 45%, rgba(0,0,0,${intensity}) 100%)`,
    pointerEvents: 'none',
  }} />
);

// ---- LightLeak: warm sweep across the frame ----
export const LightLeak: React.FC<{ startFrame: number; durationInFrames?: number; color?: string }> = ({
  startFrame, durationInFrames = 20, color = C.amber,
}) => {
  const frame = useCurrentFrame();
  const lf = frame - startFrame;
  if (lf < 0 || lf > durationInFrames) return null;
  const p = lf / durationInFrames;
  const x = interpolate(p, [0, 1], [-30, 130]);
  const o = interpolate(p, [0, 0.5, 1], [0, 0.5, 0]);
  return (
    <AbsoluteFill style={{
      background: `radial-gradient(35% 120% at ${x}% 50%, ${color}, transparent 60%)`,
      mixBlendMode: 'screen', opacity: o, pointerEvents: 'none',
    }} />
  );
};

// ---- WhipPan: wraps current + next, pans fast with motion-blur stretch ----
export const WhipPan: React.FC<{
  startFrame: number; durationInFrames?: number; children: React.ReactNode; next?: React.ReactNode; direction?: 'left' | 'right';
}> = ({ startFrame, durationInFrames = 10, children, next, direction = 'left' }) => {
  const frame = useCurrentFrame();
  const lf = frame - startFrame;
  const dir = direction === 'left' ? -1 : 1;
  if (lf < 0) return <>{children}</>;
  if (lf > durationInFrames) return <>{next ?? children}</>;
  const p = lf / durationInFrames;
  const eased = interpolate(p, [0, 1], [0, 1], { easing: inOutExpo });
  const blur = Math.sin(p * Math.PI) * 24;
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{ transform: `translateX(${eased * 100 * dir}%)`, filter: `blur(${blur}px)` }}>{children}</AbsoluteFill>
      {next && <AbsoluteFill style={{ transform: `translateX(${(eased - 1) * 100 * dir * -1}%)`, filter: `blur(${blur}px)` }}>{next}</AbsoluteFill>}
    </AbsoluteFill>
  );
};

// ---- MaskWipe: a diagonal reveal of children ----
export const MaskWipe: React.FC<{ startFrame: number; durationInFrames?: number; children: React.ReactNode }> = ({
  startFrame, durationInFrames = 18, children,
}) => {
  const frame = useCurrentFrame();
  const lf = frame - startFrame;
  const p = interpolate(lf, [0, durationInFrames], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo });
  return (
    <AbsoluteFill style={{ clipPath: `polygon(0 0, ${p * 140}% 0, ${p * 140 - 40}% 100%, 0 100%)` }}>
      {children}
    </AbsoluteFill>
  );
};
