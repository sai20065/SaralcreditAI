import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { easeOutExpo } from '../../design/easings';

export interface PushInProps {
  children: React.ReactNode;
  startScale?: number;
  endScale?: number;
  durationInFrames: number;
  /** Transform origin, e.g. '50% 50%' or '30% 60%'. */
  origin?: string;
}

export const PushIn: React.FC<PushInProps> = ({
  children,
  startScale = 1,
  endScale = 1.15,
  durationInFrames,
  origin = '50% 50%',
}) => {
  const frame = useCurrentFrame();
  const scale = interpolate(frame, [0, durationInFrames], [startScale, endScale], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <AbsoluteFill style={{ transform: `scale(${scale})`, transformOrigin: origin, willChange: 'transform' }}>
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
