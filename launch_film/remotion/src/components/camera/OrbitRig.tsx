import React from 'react';
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from 'remotion';

export interface OrbitRigProps {
  children: React.ReactNode;
  /** Orbit radius in px: how far the subject sits from the camera (translateZ). */
  radius?: number;
  /** Degrees. */
  startAngle?: number;
  endAngle?: number;
  durationInFrames: number;
  perspective?: number;
}

const smooth = Easing.inOut(Easing.cubic);

/**
 * Simulates a camera orbiting the subject: the subject is pushed back by
 * `radius` and rotated about its own Y axis inside a CSS perspective.
 */
export const OrbitRig: React.FC<OrbitRigProps> = ({
  children,
  radius = 400,
  startAngle = -12,
  endAngle = 12,
  durationInFrames,
  perspective = 2200,
}) => {
  const frame = useCurrentFrame();
  const angle = interpolate(frame, [0, durationInFrames], [startAngle, endAngle], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: smooth,
  });

  // Compensate so the subject stays roughly the same size at rest.
  const comp = 1 + radius / perspective;

  return (
    <AbsoluteFill style={{ perspective, perspectiveOrigin: '50% 50%', overflow: 'hidden' }}>
      <AbsoluteFill
        style={{
          transformStyle: 'preserve-3d',
          transform: `translateZ(${-radius}px) rotateY(${angle}deg) scale(${comp})`,
          transformOrigin: '50% 50%',
          willChange: 'transform',
        }}
      >
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
