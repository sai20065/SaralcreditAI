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

const archNodes = [
  { label: 'Channels', x: 160, y: 480, desc: 'Voice · Chat · Photo' },
  { label: 'Language', x: 480, y: 480, desc: 'Kannada · Hindi · English' },
  { label: 'Agents', x: 800, y: 480, desc: '36 specialist agents' },
  { label: 'Verifier', x: 1120, y: 480, desc: 'Code-verified facts' },
  { label: 'Output', x: 1440, y: 480, desc: 'Docs · Plans · Intelligence' },
];

const badges = [
  { text: '36 agents', color: C.teal },
  { text: '601 tests', color: C.ok },
  { text: '4 models', color: C.gold },
  { text: '0 paid APIs', color: C.alert },
];

export const S07_Answer: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Phase 1: Logo converge (0–240 frames = 8s of music-only)
  const logoScale = spring({
    frame, fps, config: { damping: 12, stiffness: 80 },
  });
  const logoOpacity = interpolate(frame, [60, 120], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const taglineOpacity = interpolate(frame, [150, 200], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Phase 2: Architecture (240+ frames)
  const archStart = 240;
  const parallaxOffset = interpolate(frame, [archStart, archStart + 360], [100, -100], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // Logo fade as architecture enters
  const logoFade = interpolate(frame, [archStart - 30, archStart], [1, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* Logo phase */}
      <AbsoluteFill style={{ opacity: logoFade }}>
        {/* Particle convergence */}
        {frame < 150 && Array.from({ length: 60 }, (_, i) => {
          const angle = (i / 60) * Math.PI * 2;
          const radius = interpolate(frame, [0, 120], [600, 0], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
          });
          return (
            <div key={i} style={{
              position: 'absolute',
              left: 960 + Math.cos(angle) * radius - 3,
              top: 440 + Math.sin(angle) * radius - 3,
              width: 6, height: 6, borderRadius: '50%',
              background: i % 2 === 0 ? C.teal : C.gold,
              opacity: interpolate(frame, [0, 120], [0.8, 0], {
                extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
              }),
            }} />
          );
        })}

        {/* Logo text */}
        <AbsoluteFill style={{
          display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center', gap: 20,
          opacity: logoOpacity,
          transform: `scale(${0.6 + logoScale * 0.4})`,
        }}>
          <div style={{
            ...typeScale.h1, fontSize: 80, letterSpacing: '-0.02em',
          }}>
            <span style={{ color: C.teal }}>Saral</span>
            <span style={{ color: C.gold }}>credit</span>
            <span style={{ color: C.ink }}>AI</span>
          </div>
          <div style={{
            ...typeScale.h3, color: C.ink2, fontWeight: 400,
            opacity: taglineOpacity,
          }}>
            Credit access that speaks your language
          </div>
        </AbsoluteFill>
      </AbsoluteFill>

      {/* Architecture phase */}
      {frame >= archStart - 10 && (
        <AbsoluteFill style={{
          opacity: interpolate(frame, [archStart, archStart + 30], [0, 1], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          }),
        }}>
          {/* Parallax dolly across architecture */}
          <div style={{
            position: 'absolute', top: 0, left: parallaxOffset,
            width: '100%', height: '100%',
          }}>
            {/* Connection lines */}
            <svg style={{ position: 'absolute', top: 0, left: 0, width: '100%', height: '100%' }}>
              {archNodes.slice(0, -1).map((node, i) => {
                const next = archNodes[i + 1];
                const lineDelay = archStart + (i + 1) * 40;
                const lineProgress = interpolate(frame - lineDelay, [0, 30], [0, 1], {
                  extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
                });
                const endX = node.x + 100 + (next.x - 100 - node.x - 100) * lineProgress;
                return (
                  <line key={i}
                    x1={node.x + 100} y1={node.y}
                    x2={endX} y2={next.y}
                    stroke={C.teal} strokeWidth={2} opacity={0.4}
                  />
                );
              })}
            </svg>

            {/* Nodes */}
            {archNodes.map((node, i) => {
              const nodeDelay = archStart + i * 40;
              const nodeSpring = spring({
                frame: frame - nodeDelay, fps,
                config: { damping: 14, stiffness: 150 },
              });
              return (
                <div key={node.label} style={{
                  position: 'absolute', left: node.x, top: node.y - 60,
                  width: 200, textAlign: 'center',
                  transform: `scale(${nodeSpring}) translateY(${(1 - nodeSpring) * 20}px)`,
                  opacity: nodeSpring,
                }}>
                  <div style={{
                    width: 80, height: 80, borderRadius: 20,
                    background: `${C.tealSoft}`,
                    border: `2px solid ${C.teal}40`,
                    margin: '0 auto 12px',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                  }}>
                    <div style={{
                      ...typeScale.h3, color: C.teal, fontSize: 24,
                    }}>
                      {node.label[0]}
                    </div>
                  </div>
                  <div style={{ ...typeScale.caption, color: C.ink, fontSize: 16, fontWeight: 600 }}>
                    {node.label}
                  </div>
                  <div style={{ ...typeScale.caption, color: C.ink2, fontSize: 13, marginTop: 4 }}>
                    {node.desc}
                  </div>
                </div>
              );
            })}
          </div>

          {/* Badges */}
          <div style={{
            position: 'absolute', bottom: 100,
            width: '100%', display: 'flex', justifyContent: 'center', gap: 24,
          }}>
            {badges.map((badge, i) => {
              const badgeDelay = archStart + 200 + i * 20;
              const badgeOpacity = interpolate(frame - badgeDelay, [0, 15], [0, 1], {
                extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
              });
              return (
                <div key={badge.text} style={{
                  padding: '10px 24px',
                  background: `${badge.color}15`,
                  border: `1px solid ${badge.color}30`,
                  borderRadius: 999,
                  ...typeScale.caption, color: badge.color, fontSize: 16, fontWeight: 600,
                  opacity: badgeOpacity,
                }}>
                  {badge.text}
                </div>
              );
            })}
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
