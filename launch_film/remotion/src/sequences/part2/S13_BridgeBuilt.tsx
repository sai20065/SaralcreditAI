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

const wallLabels = [
  'Scheme access',
  'Documents',
  'Language',
  'Books check',
  'Qualification',
];

export const S13_BridgeBuilt: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Split screen: owner left, bank right, converging
  const splitGap = interpolate(frame, [0, 120], [400, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  // Bridge line of light
  const bridgeOpacity = interpolate(frame, [100, 140], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const bridgeWidth = interpolate(frame, [100, 160], [0, 1920], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  // Walls falling
  const wallsFallStart = 140;

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* Split screen */}
      <div style={{
        position: 'absolute', left: 0, top: 0, width: '50%', height: '100%',
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
        transform: `translateX(-${splitGap / 2}px)`,
      }}>
        {/* Owner's phone */}
        <div style={{
          width: 200, height: 360, borderRadius: 24,
          background: C.paper2, border: `2px solid ${C.line}`,
          display: 'flex', flexDirection: 'column', alignItems: 'center',
          justifyContent: 'center', gap: 8, padding: 20,
        }}>
          <div style={{ ...typeScale.caption, color: C.teal, fontSize: 12 }}>Journey Tracker</div>
          {/* Progress steps */}
          {Array.from({ length: 5 }, (_, i) => {
            const filled = interpolate(frame, [20 + i * 15, 30 + i * 15], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            return (
              <div key={i} style={{
                width: '80%', height: 8, borderRadius: 4,
                background: C.wash, overflow: 'hidden',
              }}>
                <div style={{
                  width: `${filled * 100}%`, height: '100%',
                  background: C.ok, borderRadius: 4,
                }} />
              </div>
            );
          })}
          <div style={{ ...typeScale.caption, color: C.ok, fontSize: 11, marginTop: 4 }}>
            ✓ Ready for bank
          </div>
        </div>
        <div style={{ ...typeScale.caption, color: C.ink2, marginTop: 16 }}>Owner</div>
      </div>

      <div style={{
        position: 'absolute', right: 0, top: 0, width: '50%', height: '100%',
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
        transform: `translateX(${splitGap / 2}px)`,
      }}>
        {/* Bank sealed view */}
        <div style={{
          width: 280, height: 360, borderRadius: 20,
          background: C.surface, border: `1px solid ${C.ok}30`,
          padding: 24, display: 'flex', flexDirection: 'column', gap: 12,
        }}>
          <div style={{ ...typeScale.h3, color: C.ok, fontSize: 18 }}>Sealed File</div>
          <div style={{ ...typeScale.caption, color: C.ink2, fontSize: 12 }}>Kavitha's Tailoring</div>
          {['Turnover', 'Margin', 'Credit Band', 'Schemes'].map((item, i) => (
            <div key={item} style={{
              display: 'flex', justifyContent: 'space-between',
              padding: '8px 0', borderBottom: `1px solid ${C.line}`,
              ...typeScale.body, color: C.ink, fontSize: 13,
            }}>
              <span>{item}</span>
              <span style={{ color: C.teal }}>✓</span>
            </div>
          ))}
          <div style={{
            padding: '6px 12px', borderRadius: 999,
            background: `${C.ok}15`, ...typeScale.label, color: C.ok, fontSize: 10,
            textAlign: 'center', marginTop: 'auto',
          }}>
            EVERY NUMBER SOURCED
          </div>
        </div>
        <div style={{ ...typeScale.caption, color: C.ink2, marginTop: 16 }}>Bank</div>
      </div>

      {/* Bridge line of light */}
      <div style={{
        position: 'absolute', top: '50%', left: (1920 - bridgeWidth) / 2,
        width: bridgeWidth, height: 3,
        background: `linear-gradient(90deg, ${C.teal}, ${C.gold}, ${C.teal})`,
        opacity: bridgeOpacity, boxShadow: `0 0 20px ${C.teal}60`,
        borderRadius: 2,
      }} />

      {/* Five walls falling */}
      {frame >= wallsFallStart && (
        <div style={{
          position: 'absolute', bottom: 60, width: '100%',
          display: 'flex', justifyContent: 'center', gap: 24,
        }}>
          {wallLabels.map((label, i) => {
            const fallDelay = wallsFallStart + i * 15;
            const fallProgress = interpolate(frame - fallDelay, [0, 20], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            return (
              <div key={label} style={{
                padding: '8px 16px', borderRadius: 9,
                background: `${C.ok}10`, border: `1px solid ${C.ok}20`,
                ...typeScale.caption, color: C.ok, fontSize: 13,
                opacity: fallProgress,
                transform: `translateY(${(1 - fallProgress) * -30}px)`,
              }}>
                ✓ {label}
              </div>
            );
          })}
        </div>
      )}

      {/* "Five walls. One bridge." */}
      <div style={{
        position: 'absolute', bottom: 120, width: '100%', textAlign: 'center',
        opacity: interpolate(frame, [200, 230], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
      }}>
        <div style={{ ...typeScale.h2, color: C.ink, fontSize: 36 }}>
          Five walls. <span style={{ color: C.teal }}>One bridge.</span>
        </div>
      </div>

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.4) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
