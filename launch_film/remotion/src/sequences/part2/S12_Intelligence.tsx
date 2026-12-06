import React from 'react';
import {
  AbsoluteFill,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
  spring,
} from 'remotion';
import { C } from '../../design/tokens';
import { typeScale } from '../../design/typeScale';
import { easeOutExpo } from '../../design/easings';

const metrics = [
  { label: 'Shannon Entropy', value: '2.1 bits', sub: 'Customer mix diversity', color: C.teal },
  { label: 'Benford p-value', value: 'p = 0.42', sub: 'Digit distribution normal', color: C.ok },
  { label: 'Structural Break', value: 'Aug 2026', sub: 'Margin shift detected', color: C.alert },
  { label: 'Bootstrap CI', value: '₹11.2K–₹19.8K', sub: 'Monthly margin 95% band', color: C.gold },
];

export const S12_Intelligence: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const pushIn = interpolate(frame, [0, 540], [1, 1.06], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper, transform: `scale(${pushIn})` }}>
      {/* Header */}
      <div style={{
        padding: '48px 80px 0', display: 'flex', alignItems: 'center', gap: 16,
        opacity: interpolate(frame, [0, 20], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
      }}>
        <div style={{ ...typeScale.h2, color: C.teal, fontSize: 36 }}>Intelligence</div>
        <div style={{ ...typeScale.caption, color: C.ink2 }}>
          The same mathematics Wall Street uses
        </div>
      </div>

      {/* 2x2 metric cards */}
      <div style={{
        display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 24,
        padding: '40px 80px',
      }}>
        {metrics.map((m, i) => {
          const delay = 40 + i * 30;
          const s = spring({ frame: frame - delay, fps, config: { damping: 14, stiffness: 120 } });
          return (
            <div key={m.label} style={{
              padding: '32px 28px', background: C.surface,
              border: `1px solid ${m.color}30`, borderRadius: 20,
              opacity: s, transform: `translateY(${(1 - s) * 20}px)`,
            }}>
              <div style={{ ...typeScale.label, color: m.color, fontSize: 13, marginBottom: 16 }}>
                {m.label}
              </div>
              <div style={{ ...typeScale.h1, color: m.color, fontSize: 48, marginBottom: 8 }}>
                {m.value}
              </div>
              <div style={{ ...typeScale.body, color: C.ink2, fontSize: 16 }}>
                {m.sub}
              </div>
            </div>
          );
        })}
      </div>

      {/* Animated sparkline / CI band visualization */}
      <div style={{
        position: 'absolute', bottom: 80, left: 80, right: 80, height: 200,
        opacity: interpolate(frame, [200, 240], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
      }}>
        <svg width="100%" height="100%" viewBox="0 0 1760 200">
          {/* CI band */}
          <path
            d={`M 0 140 ${Array.from({ length: 88 }, (_, i) => {
              const x = i * 20;
              const upper = 60 + Math.sin(i * 0.3) * 20 + Math.random() * 10;
              return `L ${x} ${upper}`;
            }).join(' ')} L 1760 60 L 1760 160 ${Array.from({ length: 88 }, (_, i) => {
              const x = (87 - i) * 20;
              const lower = 100 + Math.sin((87 - i) * 0.3) * 20 + Math.random() * 10;
              return `L ${x} ${lower}`;
            }).join(' ')} Z`}
            fill={`${C.gold}20`} stroke="none"
          />
          {/* Margin line */}
          <path
            d={`M 0 100 ${Array.from({ length: Math.min(Math.round(frame / 3), 88) }, (_, i) => {
              const x = i * 20;
              const y = 80 + Math.sin(i * 0.3) * 20;
              return `L ${x} ${y}`;
            }).join(' ')}`}
            fill="none" stroke={C.gold} strokeWidth={3}
          />
          {/* Structural break line */}
          {frame >= 300 && (
            <line x1={1200} y1={0} x2={1200} y2={200}
              stroke={C.alert} strokeWidth={2} strokeDasharray="8,4"
              opacity={interpolate(frame - 300, [0, 20], [0, 0.6], {
                extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
              })}
            />
          )}
          {frame >= 300 && (
            <text x={1210} y={30} fill={C.alert} fontSize={14} fontFamily={typeScale.body.fontFamily}>
              Aug 2026
            </text>
          )}
        </svg>
      </div>

      {/* Benford bars */}
      <div style={{
        position: 'absolute', top: 80, right: 80, width: 300,
        opacity: interpolate(frame, [160, 200], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
      }}>
        <div style={{ ...typeScale.label, color: C.ok, fontSize: 11, marginBottom: 12 }}>
          Benford Distribution
        </div>
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 4, height: 80 }}>
          {[30.1, 17.6, 12.5, 9.7, 7.9, 6.7, 5.8, 5.1, 4.6].map((expected, i) => {
            const actual = expected + (Math.random() - 0.5) * 3;
            const barH = interpolate(frame - 170 - i * 5, [0, 20], [0, actual * 2], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            return (
              <div key={i} style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
                <div style={{
                  width: '100%', height: barH, borderRadius: 3,
                  background: C.ok,
                }} />
                <div style={{ ...typeScale.caption, color: C.ink2, fontSize: 10 }}>{i + 1}</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.3) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
