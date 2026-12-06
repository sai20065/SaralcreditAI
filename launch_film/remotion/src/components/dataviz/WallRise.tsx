import React from 'react';
import { AbsoluteFill, interpolate, random, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { C, HEIGHT, RADII } from '../../design/tokens';
import { fonts } from '../../design/typeScale';

export interface WallRiseProps {
  label: string;
  /** Position/order of the wall (0-based). Drives horizontal slot and stagger. */
  index: number;
  color?: string;
  wallWidth?: number;
  wallHeight?: number;
  /** Left edge override in px. Default spreads walls across the frame. */
  x?: number;
  /** Frames between consecutive wall indices. */
  stagger?: number;
}

const PARTICLES = 28;
const LIFE = 36;
const RISE_FRAMES = 14;

export const WallRise: React.FC<WallRiseProps> = ({
  label,
  index,
  color = C.alert,
  wallWidth = 280,
  wallHeight = 620,
  x,
  stagger = 14,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const left = x ?? 200 + index * (wallWidth + 80);
  const baseY = HEIGHT - 80; // ground line
  const delay = index * stagger;

  // Wall slides up from fully hidden below ground (translateY 100% -> 0) with a heavy slam.
  const wallOffset = (f: number): number => {
    const s = spring({
      frame: f - delay,
      fps,
      config: { damping: 15, stiffness: 140, mass: 1.1 },
    });
    return interpolate(s, [0, 1], [wallHeight, 0], {
      extrapolateLeft: 'clamp',
      extrapolateRight: 'extend',
    });
  };

  const offset = wallOffset(frame);
  const topY = baseY - wallHeight;
  const visible = frame >= delay;

  const impactFrame = delay + RISE_FRAMES;
  const impactFlash = interpolate(frame, [impactFrame, impactFrame + 10], [0.6, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const labelOpacity = interpolate(frame, [delay + 6, delay + 18], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{ pointerEvents: 'none' }}>
      {/* Wall (clipped at the ground so it emerges from below) */}
      <div
        style={{
          position: 'absolute',
          left,
          top: topY,
          width: wallWidth,
          height: wallHeight,
          // Clip only below the ground line so the slam overshoot can rise above the top.
          clipPath: 'inset(-300px -20px 0px -20px)',
          opacity: visible ? 1 : 0,
        }}
      >
        <div
          style={{
            position: 'absolute',
            left: 0,
            right: 0,
            top: 0,
            height: wallHeight + 120,
            transform: `translateY(${offset}px)`,
            background: `linear-gradient(180deg, ${C.wash} 0%, ${C.surface} 55%, ${C.paper2} 100%)`,
            borderTop: `6px solid ${color}`,
            borderLeft: `2px solid ${C.line}`,
            borderRight: `2px solid ${C.line}`,
            borderTopLeftRadius: RADII.sm,
            borderTopRightRadius: RADII.sm,
            boxShadow: `inset 0 40px 80px ${color}${Math.round(impactFlash * 255)
              .toString(16)
              .padStart(2, '0')}`,
          }}
        >
          <div
            style={{
              fontFamily: fonts.display,
              fontWeight: 700,
              fontSize: 56,
              color,
              opacity: 0.35 * labelOpacity,
              padding: '28px 28px 0',
            }}
          >
            {String(index + 1).padStart(2, '0')}
          </div>
          <div
            style={{
              fontFamily: fonts.display,
              fontWeight: 600,
              fontSize: 38,
              lineHeight: 1.15,
              color: C.ink,
              opacity: labelOpacity,
              padding: '12px 28px 0',
            }}
          >
            {label}
          </div>
          {/* Brick-like seams */}
          {Array.from({ length: 9 }).map((_, i) => (
            <div
              key={i}
              style={{
                position: 'absolute',
                left: 0,
                right: 0,
                top: 250 + i * 40,
                height: 2,
                backgroundColor: C.line,
                opacity: 0.5,
              }}
            />
          ))}
        </div>
      </div>

      {/* Dust particles: kicked off the wall's leading edge while rising, plus a burst on impact */}
      {Array.from({ length: PARTICLES }).map((_, i) => {
        const seed = `wall-${index}-${i}`;
        const burst = i >= PARTICLES * 0.6;
        const startF = burst
          ? impactFrame
          : delay + Math.floor(random(`${seed}-t`) * RISE_FRAMES);
        const age = frame - startF;
        if (age < 0 || age > LIFE) return null;

        const life = age / LIFE;
        const x0 = left + random(`${seed}-x`) * wallWidth;
        const y0 = burst ? topY + 10 : baseY - wallHeight + wallOffset(startF);
        const vx = (random(`${seed}-vx`) - 0.5) * (burst ? 8 : 3);
        const vy = -(0.8 + random(`${seed}-vy`) * (burst ? 3.2 : 1.6));
        const size = 4 + random(`${seed}-s`) * (burst ? 12 : 8);
        const px = x0 + vx * age;
        const py = y0 + vy * age * (1 - life * 0.4);
        const alpha = (1 - life) * (burst ? 0.55 : 0.4);

        return (
          <div
            key={i}
            style={{
              position: 'absolute',
              left: px - size / 2,
              top: py - size / 2,
              width: size * (1 + life),
              height: size * (1 + life),
              borderRadius: '50%',
              backgroundColor: C.ink2,
              opacity: alpha,
              filter: `blur(${1 + life * 3}px)`,
            }}
          />
        );
      })}
    </AbsoluteFill>
  );
};
