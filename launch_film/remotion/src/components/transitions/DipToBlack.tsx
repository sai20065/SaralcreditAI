import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { easeInExpo, easeOutExpo } from '../../design/easings';

export interface DipToBlackProps {
  triggerFrame: number;
  /** Total frames: fade to black over the first half, back from black over the second. */
  dipDuration?: number;
  color?: string;
}

/** Overlay: place above your footage, and swap scenes at the midpoint (triggerFrame + dipDuration / 2). */
export const DipToBlack: React.FC<DipToBlackProps> = ({ triggerFrame, dipDuration = 30, color = '#000000' }) => {
  const frame = useCurrentFrame();
  const local = frame - triggerFrame;
  if (local < 0 || local > dipDuration) return null;

  const half = dipDuration / 2;
  const opacity =
    local <= half
      ? interpolate(local, [0, half], [0, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
          easing: easeInExpo,
        })
      : interpolate(local, [half, dipDuration], [1, 0], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
          easing: easeOutExpo,
        });

  return <AbsoluteFill style={{ backgroundColor: color, opacity, pointerEvents: 'none' }} />;
};
