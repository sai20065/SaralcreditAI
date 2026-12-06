import React from 'react';
import { AbsoluteFill, interpolate, useCurrentFrame } from 'remotion';
import { easeInOutExpo } from '../../design/easings';
import { WIDTH } from '../../design/tokens';

export interface WhipPanProps {
  /** Outgoing content (visible before the whip). */
  children: React.ReactNode;
  /** Incoming content (visible after the whip). Optional: without it the pan simply exits. */
  next?: React.ReactNode;
  triggerFrame: number;
  direction?: 'left' | 'right';
  durationInFrames?: number;
}

/**
 * Fast lateral pan. Content travels `direction`, with a horizontal stretch and
 * blur that peak mid-whip to fake motion blur.
 */
export const WhipPan: React.FC<WhipPanProps> = ({
  children,
  next,
  triggerFrame,
  direction = 'left',
  durationInFrames = 10,
}) => {
  const frame = useCurrentFrame();
  const sign = direction === 'left' ? -1 : 1;

  const p = interpolate(frame, [triggerFrame, triggerFrame + durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInOutExpo,
  });

  // Motion intensity peaks mid-whip (bell curve on progress).
  const motion = Math.sin(p * Math.PI);
  const stretch = 1 + motion * 0.25;
  const blur = motion * 24;

  const outX = sign * p * WIDTH;
  const inX = sign * (p - 1) * WIDTH;

  const layerStyle = (x: number): React.CSSProperties => ({
    transform: `translateX(${x}px) scaleX(${stretch})`,
    filter: blur > 0.5 ? `blur(${blur}px)` : undefined,
    willChange: 'transform, filter',
  });

  return (
    <AbsoluteFill style={{ overflow: 'hidden' }}>
      {p < 1 && <AbsoluteFill style={layerStyle(outX)}>{children}</AbsoluteFill>}
      {next !== undefined && p > 0 && <AbsoluteFill style={layerStyle(inX)}>{next}</AbsoluteFill>}
    </AbsoluteFill>
  );
};
