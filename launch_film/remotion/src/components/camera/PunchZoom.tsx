import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { easeOutExpo, snapIn } from '../../design/easings';
import { HEIGHT, WIDTH } from '../../design/tokens';

export interface PunchZoomProps {
  children: React.ReactNode;
  triggerFrame: number;
  targetScale?: number;
  /** Focus point in px (composition coordinates). Defaults to centre. */
  targetX?: number;
  targetY?: number;
  holdFrames?: number;
  /** Frames for the snap-in zoom. */
  zoomInFrames?: number;
  /** Frames for the return. */
  zoomOutFrames?: number;
  /** Kept for API symmetry with other rigs; the move is fully described by the other frame props. */
  durationInFrames?: number;
}

export const PunchZoom: React.FC<PunchZoomProps> = ({
  children,
  triggerFrame,
  targetScale = 2.5,
  targetX = WIDTH / 2,
  targetY = HEIGHT / 2,
  holdFrames = 45,
  zoomInFrames = 8,
  zoomOutFrames = 18,
}) => {
  const frame = useCurrentFrame();
  const inEnd = triggerFrame + zoomInFrames;
  const holdEnd = inEnd + holdFrames;
  const outEnd = holdEnd + zoomOutFrames;

  const zoomIn = interpolate(frame, [triggerFrame, inEnd], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: snapIn,
  });
  const zoomOut = interpolate(frame, [holdEnd, outEnd], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });
  // Net amount of zoom: rises with zoomIn, falls with zoomOut.
  const amount = zoomIn * (1 - zoomOut);
  const scale = 1 + (targetScale - 1) * amount;

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      <AbsoluteFill
        style={{
          transform: `scale(${scale})`,
          transformOrigin: `${targetX}px ${targetY}px`,
          willChange: 'transform',
        }}
      >
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
