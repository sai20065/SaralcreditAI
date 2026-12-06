import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { C } from '../../design/tokens';
import { fonts, typeScale } from '../../design/typeScale';

export interface StatSlamProps {
  value: string;
  label: string;
  color?: string;
  /** Frames before the slam. */
  delay?: number;
  /** Peak shake in px. */
  shakeAmount?: number;
  valueSize?: number;
}

export const StatSlam: React.FC<StatSlamProps> = ({
  value,
  label,
  color = C.gold,
  delay = 0,
  shakeAmount = 18,
  valueSize = 220,
}) => {
  const frame = useCurrentFrame() - delay;
  const { fps } = useVideoConfig();

  const s = spring({
    frame,
    fps,
    config: { damping: 14, stiffness: 260, mass: 0.9 },
  });

  const scale = interpolate(s, [0, 1], [3, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const rotate = interpolate(s, [0, 1], [-7, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const opacity = interpolate(frame, [0, 3], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });

  // Impact is when the spring first reaches ~1; approximate with a fixed frame.
  const impact = 6;
  const shakeEnv = interpolate(frame, [impact, impact + 14], [1, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const active = frame >= impact ? shakeEnv * shakeEnv : 0;
  const shakeX = Math.sin(frame * 3.1) * shakeAmount * active;
  const shakeY = Math.cos(frame * 4.3) * shakeAmount * 0.7 * active;

  const labelOpacity = interpolate(frame, [impact + 4, impact + 16], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const labelY = interpolate(frame, [impact + 4, impact + 16], [20, 0], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  // Shockwave ring at impact.
  const ring = interpolate(frame, [impact, impact + 18], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill
      style={{
        justifyContent: 'center',
        alignItems: 'center',
        transform: `translate(${shakeX}px, ${shakeY}px)`,
      }}
    >
      <div
        style={{
          position: 'absolute',
          width: 500 + ring * 900,
          height: 500 + ring * 900,
          borderRadius: '50%',
          border: `3px solid ${color}`,
          opacity: frame >= impact ? (1 - ring) * 0.5 : 0,
        }}
      />
      <div style={{ textAlign: 'center' }}>
        <div
          style={{
            ...typeScale.stat,
            fontSize: valueSize,
            lineHeight: 1,
            color,
            opacity,
            transform: `scale(${scale}) rotate(${rotate}deg)`,
            textShadow: `0 0 60px ${color}55`,
            fontVariantNumeric: 'tabular-nums',
          }}
        >
          {value}
        </div>
        <div
          style={{
            fontFamily: fonts.body,
            fontWeight: 500,
            fontSize: 36,
            color: C.ink2,
            marginTop: 24,
            opacity: labelOpacity,
            transform: `translateY(${labelY}px)`,
            letterSpacing: '0.01em',
          }}
        >
          {label}
        </div>
      </div>
    </AbsoluteFill>
  );
};
