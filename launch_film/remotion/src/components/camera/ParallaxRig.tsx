import React from 'react';
import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from 'remotion';

export interface ParallaxLayer {
  children: React.ReactNode;
  /** Relative speed. 0 = locked to camera (far background), 1 = base movement, 2 = twice as fast (foreground). */
  speed: number;
}

export interface ParallaxRigProps {
  layers: ParallaxLayer[];
  direction?: 'horizontal' | 'vertical';
  durationInFrames: number;
  /** Total pixels a speed-1 layer travels over the duration. */
  baseMovement?: number;
}

const smooth = Easing.inOut(Easing.cubic);

export const ParallaxRig: React.FC<ParallaxRigProps> = ({
  layers,
  direction = 'horizontal',
  durationInFrames,
  baseMovement = 240,
}) => {
  const frame = useCurrentFrame();
  const t = interpolate(frame, [0, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: smooth,
  });
  const base = -baseMovement * t;

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      {layers.map((layer, i) => {
        const offset = base * layer.speed;
        // Slight overscale so moving layers never reveal their edges.
        const overscale = 1 + Math.min(0.3, (Math.abs(layer.speed) * baseMovement * 2) / 1920);
        const translate =
          direction === 'horizontal' ? `translateX(${offset}px)` : `translateY(${offset}px)`;
        return (
          <AbsoluteFill
            key={i}
            style={{ transform: `${translate} scale(${overscale})`, willChange: 'transform' }}
          >
            {layer.children}
          </AbsoluteFill>
        );
      })}
    </AbsoluteFill>
  );
};
