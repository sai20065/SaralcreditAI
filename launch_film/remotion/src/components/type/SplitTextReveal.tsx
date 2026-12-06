import React from 'react';
import { interpolate, useCurrentFrame } from 'remotion';
import { C } from '../../design/tokens';
import { easeOutExpo } from '../../design/easings';
import { typeScale } from '../../design/typeScale';

export interface SplitTextRevealProps {
  text: string;
  color?: string;
  /** Total frames over which every character finishes revealing. */
  durationInFrames?: number;
  style?: React.CSSProperties;
  align?: 'left' | 'center' | 'right';
}

/** Characters reveal from the centre of the string outward. */
export const SplitTextReveal: React.FC<SplitTextRevealProps> = ({
  text,
  color = C.ink,
  durationInFrames = 45,
  style = typeScale.h2,
  align = 'center',
}) => {
  const frame = useCurrentFrame();
  const total = text.length;
  const centre = (total - 1) / 2;
  const maxDist = Math.max(centre, 1);
  const perCharFrames = Math.max(8, durationInFrames * 0.45);
  const spread = durationInFrames - perCharFrames;
  const fontSize = typeof style.fontSize === 'number' ? style.fontSize : 48;

  const words = text.split(' ');
  let cursor = 0;

  return (
    <div
      style={{
        ...style,
        color,
        textAlign: align,
        display: 'flex',
        flexWrap: 'wrap',
        justifyContent: align === 'center' ? 'center' : align === 'right' ? 'flex-end' : 'flex-start',
        columnGap: fontSize * 0.28,
      }}
    >
      {words.map((word, wi) => {
        const startIndex = cursor;
        cursor += word.length + 1; // +1 for the space
        return (
          <span key={wi} style={{ display: 'inline-block', whiteSpace: 'nowrap' }}>
            {Array.from(word).map((ch, ci) => {
              const idx = startIndex + ci;
              const dist = Math.abs(idx - centre) / maxDist;
              const start = dist * spread;
              const p = interpolate(frame, [start, start + perCharFrames], [0, 1], {
                extrapolateLeft: 'clamp',
                extrapolateRight: 'clamp',
                easing: easeOutExpo,
              });
              return (
                <span
                  key={ci}
                  style={{
                    display: 'inline-block',
                    opacity: p,
                    transform: `translateY(${(1 - p) * fontSize * 0.5}px)`,
                    filter: p < 1 ? `blur(${(1 - p) * 6}px)` : undefined,
                  }}
                >
                  {ch}
                </span>
              );
            })}
          </span>
        );
      })}
    </div>
  );
};
