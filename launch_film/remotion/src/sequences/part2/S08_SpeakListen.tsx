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

export const S08_SpeakListen: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Push-in on the app view
  const pushIn = interpolate(frame, [0, 840], [1, 1.08], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  // Voice orb pulsing
  const orbPulse = Math.sin(frame * 0.15) * 0.1 + 1;
  const orbGlow = interpolate(Math.sin(frame * 0.1), [-1, 1], [20, 50], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Kannada text reveal
  const kannadaReveal = interpolate(frame, [60, 150], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Bill photo → ledger transition
  const billPhase = interpolate(frame, [200, 250], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Consensus diagram phase
  const consensusStart = 350;
  const sampleProgress = (i: number) => interpolate(frame - consensusStart - i * 30, [0, 60], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper, transform: `scale(${pushIn})` }}>
      {/* Left side: App mock (device frame) */}
      <div style={{
        position: 'absolute', left: 80, top: 80, width: 900, height: 920,
        background: C.paper2, borderRadius: 20,
        border: `1px solid ${C.line}`, overflow: 'hidden',
      }}>
        {/* App header */}
        <div style={{
          padding: '20px 28px', borderBottom: `1px solid ${C.line}`,
          display: 'flex', alignItems: 'center', gap: 12,
        }}>
          <div style={{
            ...typeScale.h3, fontSize: 20,
          }}>
            <span style={{ color: C.teal }}>Saral</span>
            <span style={{ color: C.gold }}>credit</span>
            <span style={{ color: C.ink }}>AI</span>
          </div>
          <div style={{
            padding: '4px 12px', background: C.tealSoft,
            borderRadius: 999, ...typeScale.label, color: C.teal, fontSize: 11,
          }}>
            Chat
          </div>
        </div>

        {/* Voice orb */}
        <div style={{
          display: 'flex', flexDirection: 'column', alignItems: 'center',
          justifyContent: 'center', padding: '60px 0',
        }}>
          <div style={{
            width: 120, height: 120, borderRadius: '50%',
            background: `radial-gradient(circle at 40% 40%, ${C.gold}, ${C.goldSoft})`,
            transform: `scale(${orbPulse})`,
            boxShadow: `0 0 ${orbGlow}px ${C.gold}60`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <div style={{ fontSize: 40, opacity: 0.8 }}>🎙</div>
          </div>

          {/* Waveform bars */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 3, marginTop: 20, height: 40,
          }}>
            {Array.from({ length: 24 }, (_, i) => {
              const h = 8 + Math.abs(Math.sin(frame * 0.2 + i * 0.5)) * 28;
              return (
                <div key={i} style={{
                  width: 4, height: h, borderRadius: 2,
                  background: C.gold, opacity: 0.6,
                }} />
              );
            })}
          </div>
        </div>

        {/* Kannada transcript */}
        <div style={{
          padding: '0 40px',
          opacity: kannadaReveal,
        }}>
          <div style={{
            background: C.surface, borderRadius: 14, padding: '16px 24px',
            border: `1px solid ${C.line}`,
          }}>
            <div style={{
              fontFamily: "'Noto Sans Kannada', sans-serif",
              fontSize: 24, color: C.ink, lineHeight: 1.6,
            }}>
              ನನ್ನ ಬಿಲ್ ಮೊತ್ತ ₹12,400 ಆಗಿದೆ
            </div>
            <div style={{
              ...typeScale.caption, color: C.ink2, fontSize: 14, marginTop: 8,
            }}>
              "My bill amount is ₹12,400"
            </div>
          </div>
        </div>

        {/* Bill → Ledger */}
        {frame >= 200 && (
          <div style={{
            padding: '20px 40px',
            opacity: billPhase,
          }}>
            <div style={{
              display: 'flex', alignItems: 'center', gap: 16,
            }}>
              <div style={{
                width: 100, height: 70, borderRadius: 9,
                background: C.wash, border: `1px solid ${C.line}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                ...typeScale.caption, color: C.ink2, fontSize: 12,
              }}>
                📄 Bill
              </div>
              <div style={{ color: C.teal, fontSize: 24 }}>→</div>
              <div style={{
                flex: 1, padding: '12px 16px', borderRadius: 9,
                background: C.surface, border: `1px solid ${C.teal}30`,
              }}>
                <div style={{ ...typeScale.caption, color: C.teal, fontSize: 13 }}>
                  Ledger Entry
                </div>
                <div style={{ ...typeScale.body, color: C.ink, fontSize: 16, marginTop: 4 }}>
                  ₹12,400 · Thread supplies · Nov 2026
                </div>
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Right side: Consensus diagram */}
      <div style={{
        position: 'absolute', right: 80, top: 160, width: 820, height: 760,
        display: 'flex', flexDirection: 'column', gap: 24,
      }}>
        <div style={{ ...typeScale.h3, color: C.ink, fontSize: 28 }}>
          Self-Consistency Sampling
        </div>

        {/* Three samples */}
        {['Sample 1', 'Sample 2', 'Sample 3'].map((label, i) => {
          const progress = sampleProgress(i);
          return (
            <div key={label} style={{
              display: 'flex', alignItems: 'center', gap: 16,
              opacity: progress,
              transform: `translateX(${(1 - progress) * 30}px)`,
            }}>
              <div style={{
                width: 100, ...typeScale.label, color: C.ink2, fontSize: 13,
              }}>
                {label}
              </div>
              <div style={{
                flex: 1, padding: '14px 20px',
                background: C.surface, borderRadius: 9,
                border: `1px solid ${C.ok}30`,
              }}>
                <span style={{ ...typeScale.body, color: C.ok, fontSize: 20, fontWeight: 600 }}>
                  ₹12,400
                </span>
              </div>
              <div style={{ color: C.ok, fontSize: 20 }}>✓</div>
            </div>
          );
        })}

        {/* Consensus result */}
        <Sequence from={consensusStart + 120} durationInFrames={720}>
          <div style={{
            padding: '20px 24px', background: `${C.ok}10`,
            border: `2px solid ${C.ok}40`, borderRadius: 14,
            opacity: interpolate(frame - (consensusStart + 120), [0, 20], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            <div style={{ ...typeScale.h3, color: C.ok, fontSize: 24 }}>
              Consensus: ₹12,400
            </div>
            <div style={{
              ...typeScale.caption, color: C.ink2, fontSize: 15, marginTop: 8,
              display: 'flex', gap: 24,
            }}>
              <span>CI: tight</span>
              <span>Entropy: 0.0 bits</span>
              <span style={{ color: C.ok }}>Auto-accepted</span>
            </div>
          </div>
        </Sequence>

        {/* Language badges */}
        <div style={{
          display: 'flex', gap: 12, marginTop: 16,
          opacity: interpolate(frame, [500, 540], [0, 1], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          }),
        }}>
          {['ಕನ್ನಡ', 'हिन्दी', 'English'].map((lang, i) => (
            <div key={lang} style={{
              padding: '8px 20px', borderRadius: 999,
              background: i === 0 ? C.tealSoft : C.surface,
              border: `1px solid ${i === 0 ? C.teal : C.line}30`,
              ...typeScale.caption, color: i === 0 ? C.teal : C.ink2, fontSize: 15,
            }}>
              {lang}
            </div>
          ))}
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
