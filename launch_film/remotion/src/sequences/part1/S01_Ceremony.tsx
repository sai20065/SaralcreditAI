import React from 'react';
import {
  AbsoluteFill,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
  spring,
  Sequence,
  Audio,
  staticFile,
} from 'remotion';
import { C } from '../../design/tokens';
import { fonts, typeScale } from '../../design/typeScale';
import { easeOutExpo, easeInOutExpo } from '../../design/easings';

const GoldParticle: React.FC<{ delay: number; x: number; y: number; size: number }> = ({
  delay, x, y, size,
}) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame - delay, [0, 20, 60, 80], [0, 0.8, 0.8, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const ty = interpolate(frame - delay, [0, 80], [0, -60], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  return (
    <div style={{
      position: 'absolute', left: x, top: y + ty,
      width: size, height: size, borderRadius: '50%',
      background: C.gold, opacity, filter: `blur(${size > 4 ? 1 : 0}px)`,
    }} />
  );
};

export const S01_Ceremony: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Shot 1.1: Black → gold particles + counter (0–180 frames = 0–6s)
  const counterValue = interpolate(frame, [0, 150], [0, 120000], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const counterFormatted = `₹${Math.round(counterValue).toLocaleString('en-IN')}`;
  const counterScale = interpolate(frame, [0, 30], [1.3, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });
  const counterOpacity = interpolate(frame, [0, 20], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Shot 1.3: Kinetic text (180–360 frames)
  const textItems = ['VENTURE CAPITAL', 'ANGEL INVESTORS', 'SERIES A'];
  const textStartFrame = 180;

  // Shot 1.5: Hard cut to silence — sewing machine (480–660 frames)
  const silenceStart = 480;
  const silenceOpacity = interpolate(frame, [silenceStart, silenceStart + 3], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Camera: slow push-in on the counter
  const pushInScale = interpolate(frame, [0, 180], [1, 1.08], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  // Generate particles
  const particles = Array.from({ length: 40 }, (_, i) => ({
    delay: i * 2,
    x: 200 + Math.sin(i * 1.7) * 700 + 460,
    y: 300 + Math.cos(i * 2.3) * 200 + 240,
    size: 2 + (i % 5) * 1.5,
  }));

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* Shot 1.1–1.2: Gold particles + counter */}
      <Sequence from={0} durationInFrames={180} name="GoldCounter">
        <AbsoluteFill style={{ transform: `scale(${pushInScale})` }}>
          {particles.map((p, i) => (
            <GoldParticle key={i} {...p} />
          ))}
          <div style={{
            position: 'absolute', top: '35%', width: '100%', textAlign: 'center',
            opacity: counterOpacity, transform: `scale(${counterScale})`,
          }}>
            <div style={{
              ...typeScale.stat, color: C.gold,
              fontSize: 100, letterSpacing: '-0.02em',
            }}>
              {counterFormatted} Cr
            </div>
            <div style={{
              ...typeScale.caption, color: C.ink2,
              marginTop: 16, opacity: 0.7,
            }}>
              raised by Indian startups in 2024
            </div>
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* Shot 1.3: Kinetic type slam */}
      <Sequence from={180} durationInFrames={180} name="KineticText">
        <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 24 }}>
          {textItems.map((text, i) => {
            const localFrame = frame - 180;
            const delay = i * 40;
            const s = spring({ frame: localFrame - delay, fps, config: { damping: 12, stiffness: 180 } });
            const opacity = interpolate(localFrame - delay, [0, 10], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            return (
              <div key={text} style={{
                ...typeScale.h1, color: i === 2 ? C.teal : C.ink,
                opacity, transform: `scale(${0.5 + s * 0.5}) translateY(${(1 - s) * 40}px)`,
                letterSpacing: '0.05em',
              }}>
                {text}
              </div>
            );
          })}
        </AbsoluteFill>
      </Sequence>

      {/* Shot 1.4: Stock ticker feel */}
      <Sequence from={360} durationInFrames={120} name="IPOTicker">
        <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          {(() => {
            const localFrame = frame - 360;
            const tiltY = interpolate(localFrame, [0, 120], [20, -20], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            const ipoOpacity = interpolate(localFrame, [0, 15], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            const ipoCounter = interpolate(localFrame, [0, 90], [0, 160000], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            });
            return (
              <div style={{ opacity: ipoOpacity, transform: `translateY(${tiltY}px)`, textAlign: 'center' }}>
                <div style={{ ...typeScale.stat, color: C.teal, fontSize: 90 }}>
                  ₹{Math.round(ipoCounter).toLocaleString('en-IN')} Cr
                </div>
                <div style={{ ...typeScale.caption, color: C.ink2, marginTop: 12 }}>
                  raised in IPOs
                </div>
              </div>
            );
          })()}
        </AbsoluteFill>
      </Sequence>

      {/* Shot 1.5: Hard cut to silence — sewing machine still */}
      <Sequence from={silenceStart} durationInFrames={180} name="SilenceMoment">
        <AbsoluteFill style={{
          backgroundColor: C.paper, opacity: silenceOpacity,
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>
          {/* Minimal sewing machine icon — geometric */}
          <div style={{ position: 'relative', width: 300, height: 200 }}>
            <div style={{
              position: 'absolute', bottom: 0, width: '100%', height: 4,
              background: C.line, borderRadius: 2,
            }} />
            <div style={{
              position: 'absolute', bottom: 4, left: '50%', transform: 'translateX(-50%)',
              width: 180, height: 120, borderRadius: `${14}px ${14}px 0 0`,
              border: `2px solid ${C.line}`, borderBottom: 'none',
            }} />
            <div style={{
              position: 'absolute', top: 20, left: '50%', transform: 'translateX(-50%)',
              width: 2, height: 40, background: C.ink2,
            }} />
            <div style={{
              position: 'absolute', top: 60, left: '50%', transform: 'translateX(-50%)',
              width: 8, height: 8, borderRadius: '50%',
              background: C.gold, boxShadow: `0 0 20px ${C.gold}40`,
            }} />
          </div>
          <div style={{
            position: 'absolute', bottom: 200,
            ...typeScale.caption, color: C.ink2, opacity: 0.5,
            fontStyle: 'italic',
          }}>
            silence
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* Film grain overlay */}
      <AbsoluteFill style={{
        background: `url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' seed='${frame}' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E")`,
        opacity: 0.03, mixBlendMode: 'overlay', pointerEvents: 'none',
      }} />

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.5) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
