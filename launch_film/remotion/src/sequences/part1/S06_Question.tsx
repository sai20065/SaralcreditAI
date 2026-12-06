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

const lines = [
  { text: 'Startups have venture capital.', color: C.ink },
  { text: 'Corporations have the stock market.', color: C.ink },
  { text: 'What do sixty-three million small businesses have?', color: C.teal },
];

export const S06_Question: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Each line appears with a gap (pause lines from VO)
  const lineTimings = [
    { start: 0, duration: 82 },    // ~2.7s
    { start: 142, duration: 93 },   // after 2s pause
    { start: 295, duration: 185 },  // after 2s pause, to end
  ];

  // Cursor blink for the last line
  const cursorBlink = Math.floor(frame / 15) % 2 === 0;

  // Logo particle assembly starts at the end
  const logoPhaseStart = 400;
  const logoOpacity = interpolate(frame, [logoPhaseStart, logoPhaseStart + 30], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: '#000000' }}>
      {/* Three lines, typewriter style on pure black */}
      <AbsoluteFill style={{
        display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
        gap: 40,
      }}>
        {lines.map((line, i) => {
          const timing = lineTimings[i];
          const localFrame = frame - timing.start;
          const charCount = line.text.length;
          const typingDuration = charCount * 1.5; // frames per char
          const charsVisible = interpolate(localFrame, [0, typingDuration], [0, charCount], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          });
          const isActive = localFrame >= 0;
          const isComplete = localFrame >= typingDuration;

          if (!isActive) return null;

          return (
            <div key={i} style={{
              ...typeScale.h2, color: line.color,
              fontSize: i === 2 ? 44 : 40,
              fontWeight: i === 2 ? 700 : 400,
              maxWidth: 1200, textAlign: 'center',
              lineHeight: 1.4,
            }}>
              {line.text.slice(0, Math.floor(charsVisible))}
              {/* Cursor on the last line while it's typing */}
              {i === 2 && !isComplete && (
                <span style={{
                  display: 'inline-block', width: 3, height: '1em',
                  background: C.teal, marginLeft: 4,
                  opacity: cursorBlink ? 1 : 0, verticalAlign: 'middle',
                }} />
              )}
              {/* Blinking cursor after complete on last line */}
              {i === 2 && isComplete && (
                <span style={{
                  display: 'inline-block', width: 3, height: '1em',
                  background: C.teal, marginLeft: 4,
                  opacity: cursorBlink ? 1 : 0, verticalAlign: 'middle',
                }} />
              )}
            </div>
          );
        })}
      </AbsoluteFill>

      {/* Logo particle converge at end */}
      {frame >= logoPhaseStart && (
        <AbsoluteFill style={{
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          opacity: logoOpacity,
        }}>
          {/* Particles converging */}
          {Array.from({ length: 50 }, (_, i) => {
            const angle = (i / 50) * Math.PI * 2;
            const radius = interpolate(frame - logoPhaseStart, [0, 60], [400, 0], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            const px = 960 + Math.cos(angle) * radius;
            const py = 540 + Math.sin(angle) * radius;
            return (
              <div key={i} style={{
                position: 'absolute', left: px, top: py,
                width: 4, height: 4, borderRadius: '50%',
                background: i % 3 === 0 ? C.gold : C.teal,
                opacity: 0.8,
              }} />
            );
          })}
        </AbsoluteFill>
      )}

      {/* PART 2 card at the very end */}
      <Sequence from={450} durationInFrames={30}>
        <AbsoluteFill style={{
          backgroundColor: '#000', display: 'flex',
          alignItems: 'center', justifyContent: 'center',
        }}>
          <div style={{
            ...typeScale.label, color: C.ink2, fontSize: 18,
            letterSpacing: '0.3em',
            opacity: interpolate(frame - 450, [0, 15], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            PART TWO
          </div>
        </AbsoluteFill>
      </Sequence>
    </AbsoluteFill>
  );
};
