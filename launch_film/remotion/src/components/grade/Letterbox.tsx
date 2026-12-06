import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { HEIGHT, WIDTH } from '../../design/tokens';
import { easeOutExpo } from '../../design/easings';

export interface LetterboxProps {
  /** Target aspect ratio, e.g. 2.35. */
  ratio?: number;
  /** If > 0, bars slide in over this many frames. */
  animateInFrames?: number;
}

export const Letterbox: React.FC<LetterboxProps> = ({ ratio = 2.35, animateInFrames = 0 }) => {
  const frame = useCurrentFrame();
  const target = Math.max(0, (HEIGHT - WIDTH / ratio) / 2);
  const barHeight =
    animateInFrames > 0
      ? interpolate(frame, [0, animateInFrames], [0, target], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
          easing: easeOutExpo,
        })
      : target;

  return (
    <AbsoluteFill style={{ pointerEvents: 'none' }}>
      <div style={{ position: 'absolute', top: 0, left: 0, right: 0, height: barHeight, backgroundColor: '#000' }} />
      <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, height: barHeight, backgroundColor: '#000' }} />
    </AbsoluteFill>
  );
};
