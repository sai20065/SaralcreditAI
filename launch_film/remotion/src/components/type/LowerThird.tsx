import React from 'react';
import { interpolate, useCurrentFrame } from 'remotion';
import { C, RADII } from '../../design/tokens';
import { easeInExpo, easeOutExpo } from '../../design/easings';
import { fonts } from '../../design/typeScale';

export interface LowerThirdProps {
  name: string;
  subtitle: string;
  accentColor?: string;
  /** Total frames the element is on screen (slide in + hold + slide out). */
  durationInFrames?: number;
  /** Frames before it starts sliding in. */
  delay?: number;
  left?: number;
  bottom?: number;
}

const IN_FRAMES = 18;
const OUT_FRAMES = 14;

export const LowerThird: React.FC<LowerThirdProps> = ({
  name,
  subtitle,
  accentColor = C.teal,
  durationInFrames = 120,
  delay = 0,
  left = 96,
  bottom = 120,
}) => {
  const frame = useCurrentFrame() - delay;

  const inP = interpolate(frame, [0, IN_FRAMES], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });
  const outP = interpolate(frame, [durationInFrames - OUT_FRAMES, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInExpo,
  });

  if (frame < 0 || frame > durationInFrames) return null;

  // Bar draws first, text panel follows slightly behind.
  const barW = 8;
  const panelX = interpolate(inP, [0, 1], [-640, 0]) + outP * -640;
  const barScaleY = interpolate(frame, [0, 10], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  }) * (1 - outP);
  const textOpacity = interpolate(frame, [6, 16], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  }) * (1 - outP);

  return (
    <div
      style={{
        position: 'absolute',
        left,
        bottom,
        display: 'flex',
        alignItems: 'stretch',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          width: barW,
          backgroundColor: accentColor,
          borderRadius: RADII.sm,
          transform: `scaleY(${barScaleY})`,
          transformOrigin: '50% 100%',
          boxShadow: `0 0 24px ${accentColor}66`,
        }}
      />
      <div
        style={{
          transform: `translateX(${panelX}px)`,
          opacity: textOpacity,
          padding: '14px 32px 14px 24px',
          background: `linear-gradient(90deg, ${C.surface}F2, ${C.surface}B3)`,
          borderTopRightRadius: RADII.md,
          borderBottomRightRadius: RADII.md,
        }}
      >
        <div
          style={{
            fontFamily: fonts.display,
            fontWeight: 700,
            fontSize: 44,
            lineHeight: 1.1,
            color: C.ink,
          }}
        >
          {name}
        </div>
        <div
          style={{
            fontFamily: fonts.body,
            fontWeight: 500,
            fontSize: 24,
            lineHeight: 1.4,
            color: accentColor,
            letterSpacing: '0.02em',
            marginTop: 4,
          }}
        >
          {subtitle}
        </div>
      </div>
    </div>
  );
};
