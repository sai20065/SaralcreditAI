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

interface FailedPanel {
  title: string;
  verdict: string;
  color: string;
}

const panels: FailedPanel[] = [
  { title: 'DIGITAL LENDERS', verdict: 'Gave loans, not understanding — at 24–36%', color: C.alert },
  { title: 'NEOBANKS', verdict: 'Served the top 5%. English-only, urban, salaried.', color: C.info },
  { title: 'GOVERNMENT PORTALS', verdict: '200 schemes behind 200 forms. In English.', color: C.gold },
];

export const S05_WhatFailed: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const panelWidth = 480;
  const panelGap = 40;

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      <AbsoluteFill style={{
        display: 'flex', alignItems: 'center', justifyContent: 'center', gap: panelGap,
      }}>
        {panels.map((panel, i) => {
          const enterFrame = i * 80;
          const localFrame = frame - enterFrame;
          const enterSpring = spring({
            frame: localFrame, fps,
            config: { damping: 14, stiffness: 120 },
          });

          // Whip pan effect: each panel slides in from the right
          const slideX = interpolate(enterSpring, [0, 1], [400, 0], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          });

          // Cross mark appears after enter
          const crossFrame = enterFrame + 120;
          const crossLocalFrame = frame - crossFrame;
          const crossSpring = spring({
            frame: crossLocalFrame, fps,
            config: { damping: 8, stiffness: 300 },
          });
          const crossOpacity = interpolate(crossLocalFrame, [0, 5], [0, 1], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          });

          // Dim after cross
          const dimOpacity = interpolate(crossLocalFrame, [10, 40], [1, 0.3], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          });

          return (
            <div key={panel.title} style={{
              width: panelWidth, height: 500,
              background: C.surface,
              border: `1px solid ${C.line}`,
              borderRadius: 20,
              padding: '48px 36px',
              display: 'flex', flexDirection: 'column',
              justifyContent: 'center', alignItems: 'center', gap: 24,
              transform: `translateX(${slideX}px)`,
              opacity: dimOpacity,
              position: 'relative',
            }}>
              <div style={{
                ...typeScale.h3, color: panel.color,
                letterSpacing: '0.08em', textAlign: 'center',
              }}>
                {panel.title}
              </div>

              <div style={{
                width: 60, height: 2, background: panel.color, opacity: 0.4,
                borderRadius: 1,
              }} />

              <div style={{
                ...typeScale.body, color: C.ink2, textAlign: 'center',
                fontSize: 22, lineHeight: 1.6,
              }}>
                {panel.verdict}
              </div>

              {/* Red X overlay */}
              {crossLocalFrame > 0 && (
                <div style={{
                  position: 'absolute', inset: 0,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  opacity: crossOpacity,
                }}>
                  <div style={{
                    fontSize: 200, fontWeight: 900,
                    color: '#EF4444',
                    transform: `scale(${0.3 + crossSpring * 0.7}) rotate(${(1 - crossSpring) * 15}deg)`,
                    textShadow: '0 0 40px rgba(239,68,68,0.5)',
                    fontFamily: typeScale.h1.fontFamily,
                  }}>
                    ✕
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </AbsoluteFill>

      {/* Closing line */}
      <Sequence from={450} durationInFrames={210}>
        <AbsoluteFill style={{
          display: 'flex', alignItems: 'flex-end', justifyContent: 'center',
          paddingBottom: 100,
        }}>
          <div style={{
            ...typeScale.h2, color: C.ink, fontStyle: 'italic',
            opacity: interpolate(frame - 450, [0, 30], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            None of them ever sat down with Kavitha.
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.4) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
