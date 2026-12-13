import React from 'react';
import { useCurrentFrame, useVideoConfig, interpolate, spring, AbsoluteFill } from 'remotion';
import { C, GRAD, FONT, TYPE, WEIGHT } from '../design/tokens';
import { outExpo, SPRING_SNAP } from '../design/easings';

// ---- GradientWord: a single highlight word in a gradient, headline size only ----
export const GradientWord: React.FC<{
  children: string;
  gradient?: string;
  size?: number;
}> = ({ children, gradient = GRAD.product, size = TYPE.headline }) => (
  <span
    style={{
      fontFamily: FONT.display,
      fontWeight: WEIGHT.display,
      fontSize: size,
      backgroundImage: gradient,
      WebkitBackgroundClip: 'text',
      backgroundClip: 'text',
      WebkitTextFillColor: 'transparent',
      color: 'transparent',
    }}
  >
    {children}
  </span>
);

// ---- KineticHeadline: words slam in one at a time (white on black) ----
export const KineticHeadline: React.FC<{
  text: string;
  startFrame?: number;
  stagger?: number;
  size?: number;
  gradientLastWord?: boolean;
  gradient?: string;
  align?: 'center' | 'flex-start';
}> = ({
  text, startFrame = 0, stagger = 6, size = TYPE.headline,
  gradientLastWord = false, gradient = GRAD.product, align = 'center',
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const words = text.split(' ');
  // Gap must scale with the word size (em against parent default 16px would collapse).
  const gapPx = Math.round(size * 0.28);
  return (
    <div style={{
      display: 'flex', flexWrap: 'wrap', columnGap: gapPx, rowGap: Math.round(size * 0.12),
      justifyContent: align === 'center' ? 'center' : 'flex-start',
      alignItems: 'baseline', maxWidth: 1760, lineHeight: 1.02,
    }}>
      {words.map((w, i) => {
        const delay = startFrame + i * stagger;
        const s = spring({ frame: frame - delay, fps, config: SPRING_SNAP });
        const o = interpolate(frame - delay, [0, 6], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
        const isLast = i === words.length - 1;
        return (
          <span key={i} style={{
            display: 'inline-block',
            transform: `translateY(${(1 - s) * 40}px) scale(${0.85 + s * 0.15})`,
            opacity: o,
          }}>
            {gradientLastWord && isLast
              ? <GradientWord gradient={gradient} size={size}>{w}</GradientWord>
              : <span style={{ fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: size, color: C.ink }}>{w}</span>}
          </span>
        );
      })}
    </div>
  );
};

// ---- ScrimText: any text over footage/UI sits on a dark scrim (spec §8) ----
export const ScrimText: React.FC<{
  children: React.ReactNode;
  startFrame?: number;
  style?: React.CSSProperties;
}> = ({ children, startFrame = 0, style }) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame - startFrame, [0, 12], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const y = interpolate(frame - startFrame, [0, 18], [16, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo });
  return (
    <div style={{
      background: C.scrim, padding: 24, borderRadius: 20,
      opacity: o, transform: `translateY(${y}px)`, ...style,
    }}>
      {children}
    </div>
  );
};

// ---- ChapterWord: big single word (TIME / MONEY / STRESS) ----
export const ChapterWord: React.FC<{ word: string; startFrame?: number; color?: string }> = ({
  word, startFrame = 0, color = C.ink,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - startFrame, fps, config: SPRING_SNAP });
  const o = interpolate(frame - startFrame, [0, 8], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <div style={{
      fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: TYPE.headlineMax,
      letterSpacing: '0.04em', color, opacity: o,
      transform: `scale(${0.8 + s * 0.2})`,
    }}>
      {word}
    </div>
  );
};

// ---- LowerThird: name + title bar sliding in ----
export const LowerThird: React.FC<{
  name: string; subtitle: string; startFrame?: number; accent?: string;
}> = ({ name, subtitle, startFrame = 0, accent = C.teal }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - startFrame, fps, config: { damping: 18, stiffness: 120 } });
  const x = interpolate(s, [0, 1], [-60, 0]);
  return (
    <div style={{
      position: 'absolute', left: 80, bottom: 120,
      transform: `translateX(${x}px)`, opacity: s,
      display: 'flex', alignItems: 'stretch', gap: 0,
    }}>
      <div style={{ width: 8, background: accent, borderRadius: 4 }} />
      <div style={{ background: C.scrim, padding: '20px 32px', borderRadius: '0 20px 20px 0' }}>
        <div style={{ fontFamily: FONT.display, fontWeight: WEIGHT.displayMed, fontSize: TYPE.subhead, color: C.ink, lineHeight: 1 }}>{name}</div>
        <div style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.label, color: C.ink, marginTop: 10, opacity: 0.9 }}>{subtitle}</div>
      </div>
    </div>
  );
};

// ---- IllustrativeTag: bottom-left tag whenever Kavitha appears (spec §3.6) ----
export const IllustrativeTag: React.FC<{ startFrame?: number }> = ({ startFrame = 0 }) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame - startFrame, [0, 12], [0, 0.92], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <div style={{
      position: 'absolute', left: 60, bottom: 60, opacity: o,
      background: C.scrim, padding: '12px 20px', borderRadius: 999,
      fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.label, color: C.ink,
      display: 'flex', alignItems: 'center', gap: 10,
    }}>
      <span style={{ width: 10, height: 10, borderRadius: 999, background: C.amber, display: 'inline-block' }} />
      Illustrative story
    </div>
  );
};

// ---- SimulatedRibbon: SIMULATED whenever filing/submission appears (spec §3.5) ----
export const SimulatedRibbon: React.FC<{ startFrame?: number }> = ({ startFrame = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - startFrame, fps, config: SPRING_SNAP });
  return (
    <div style={{
      position: 'absolute', top: 70, right: -60, transform: `rotate(12deg) scale(${s})`,
      background: C.amber, color: C.bg, fontFamily: FONT.display, fontWeight: WEIGHT.display,
      fontSize: TYPE.label, letterSpacing: '0.12em', padding: '12px 80px',
      boxShadow: '0 8px 30px rgba(0,0,0,0.5)',
    }}>
      SIMULATED
    </div>
  );
};
