import React from 'react';
import {
  AbsoluteFill,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
  spring,
  Sequence,
} from 'remotion';
import { C } from '../../design/tokens';
import { typeScale } from '../../design/typeScale';
import { easeOutExpo } from '../../design/easings';

interface Portrait {
  name: string;
  trade: string;
  city: string;
  state: string;
  color: string;
}

const portraits: Portrait[] = [
  { name: 'KAVITHA', trade: 'Tailoring', city: 'Hubli', state: 'Karnataka', color: C.gold },
  { name: 'RAVI', trade: 'Kirana', city: 'Pune', state: 'Maharashtra', color: C.teal },
  { name: 'MEENA', trade: 'Street Food', city: 'Varanasi', state: 'UP', color: C.alert },
];

const PortraitCard: React.FC<{
  portrait: Portrait; index: number; localFrame: number; fps: number;
}> = ({ portrait, index, localFrame, fps }) => {
  const enterDelay = index * 50;
  const s = spring({ frame: localFrame - enterDelay, fps, config: { damping: 14, stiffness: 120 } });
  const opacity = interpolate(localFrame - enterDelay, [0, 15], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  const dollyX = interpolate(localFrame - enterDelay, [0, 200], [index === 1 ? -20 : 0, index === 1 ? 20 : 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const pushIn = interpolate(localFrame - enterDelay, [0, 200], [1, 1.05], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  return (
    <div style={{
      flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', gap: 24, opacity,
      transform: `scale(${0.8 + s * 0.2}) translateX(${dollyX}px) scale(${pushIn})`,
    }}>
      {/* Abstract portrait circle */}
      <div style={{
        width: 200, height: 200, borderRadius: '50%',
        background: `radial-gradient(circle at 40% 40%, ${portrait.color}30, ${C.surface})`,
        border: `3px solid ${portrait.color}40`,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        boxShadow: `0 0 60px ${portrait.color}15`,
      }}>
        <div style={{
          fontSize: 72, fontFamily: typeScale.h1.fontFamily,
          fontWeight: 700, color: portrait.color, opacity: 0.6,
        }}>
          {portrait.name[0]}
        </div>
      </div>

      {/* Lower third */}
      <div style={{
        background: `${C.surface}CC`,
        border: `1px solid ${portrait.color}30`,
        borderRadius: 14, padding: '16px 28px',
        backdropFilter: 'blur(8px)',
        textAlign: 'center',
      }}>
        <div style={{
          ...typeScale.h3, color: portrait.color,
          fontSize: 28, letterSpacing: '0.08em',
        }}>
          {portrait.name}
        </div>
        <div style={{ ...typeScale.body, color: C.ink2, fontSize: 18, marginTop: 4 }}>
          {portrait.trade} · {portrait.city}, {portrait.state}
        </div>
      </div>
    </div>
  );
};

export const S02_RealIndia: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Shot 2.4: Dots multiply (after portraits, ~frame 500+)
  const dotsPhaseStart = 500;
  const dotCount = interpolate(frame, [dotsPhaseStart, dotsPhaseStart + 200], [3, 2000], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const dotsOpacity = interpolate(frame, [dotsPhaseStart, dotsPhaseStart + 30], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const pullBack = interpolate(frame, [dotsPhaseStart, dotsPhaseStart + 200], [1, 0.4], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  // Counter that shows during dot phase
  const counterVal = interpolate(frame, [dotsPhaseStart, dotsPhaseStart + 200], [3, 63000000], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  const portraitsFade = interpolate(frame, [dotsPhaseStart - 30, dotsPhaseStart], [1, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* Three portraits */}
      <AbsoluteFill style={{
        display: 'flex', flexDirection: 'row', padding: '80px 120px',
        opacity: portraitsFade,
      }}>
        {portraits.map((p, i) => (
          <PortraitCard key={p.name} portrait={p} index={i} localFrame={frame} fps={fps} />
        ))}
      </AbsoluteFill>

      {/* Dot grid pull-back */}
      {frame >= dotsPhaseStart - 10 && (
        <AbsoluteFill style={{ opacity: dotsOpacity }}>
          <div style={{
            position: 'absolute', top: '50%', left: '50%',
            transform: `translate(-50%, -50%) scale(${pullBack})`,
            width: 1600, height: 900,
            display: 'flex', flexWrap: 'wrap', justifyContent: 'center', alignContent: 'center',
            gap: 2,
          }}>
            {Array.from({ length: Math.min(Math.round(dotCount), 2000) }, (_, i) => (
              <div key={i} style={{
                width: 3, height: 3, borderRadius: '50%',
                background: i < 3 ? C.gold : C.teal,
                opacity: i < 3 ? 1 : 0.4,
              }} />
            ))}
          </div>

          {/* Counter overlay */}
          <div style={{
            position: 'absolute', bottom: 120, width: '100%', textAlign: 'center',
          }}>
            <div style={{ ...typeScale.stat, color: C.teal, fontSize: 80 }}>
              {Math.round(counterVal).toLocaleString('en-IN')}
            </div>
            <div style={{ ...typeScale.caption, color: C.ink2, marginTop: 8 }}>
              MSMEs across India
            </div>
          </div>
        </AbsoluteFill>
      )}

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.4) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
