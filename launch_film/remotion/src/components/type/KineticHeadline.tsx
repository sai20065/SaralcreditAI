import React from 'react';
import { interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { C } from '../../design/tokens';
import { typeScale } from '../../design/typeScale';

export interface KineticHeadlineProps {
  text: string;
  color?: string;
  /** A typeScale entry, e.g. typeScale.hero. */
  style?: React.CSSProperties;
  /** Frames between consecutive words. */
  stagger?: number;
  /** Frame (within the parent sequence) the first word lands. */
  delay?: number;
  align?: 'left' | 'center' | 'right';
  /** Words (case-insensitive, punctuation stripped) to render in the accent colour. */
  accentWords?: string[];
  accentColor?: string;
}

export const KineticHeadline: React.FC<KineticHeadlineProps> = ({
  text,
  color = C.ink,
  style = typeScale.h1,
  stagger = 5,
  delay = 0,
  align = 'left',
  accentWords = [],
  accentColor = C.gold,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const words = text.split(/\s+/).filter(Boolean);
  const accents = accentWords.map((w) => w.toLowerCase());

  const fontSize = typeof style.fontSize === 'number' ? style.fontSize : 72;

  return (
    <div
      style={{
        ...style,
        color,
        display: 'flex',
        flexWrap: 'wrap',
        columnGap: fontSize * 0.28,
        rowGap: fontSize * 0.05,
        justifyContent: align === 'center' ? 'center' : align === 'right' ? 'flex-end' : 'flex-start',
        textAlign: align,
      }}
    >
      {words.map((word, i) => {
        const localFrame = frame - delay - i * stagger;
        const s = spring({
          frame: localFrame,
          fps,
          config: { damping: 11, stiffness: 220, mass: 0.7 },
        });
        const opacity = interpolate(localFrame, [0, 4], [0, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        const y = interpolate(s, [0, 1], [fontSize * 0.9, 0], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        const scale = interpolate(s, [0, 1], [1.6, 1], {
          extrapolateLeft: 'clamp',
          extrapolateRight: 'clamp',
        });
        const clean = word.toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
        const isAccent = accents.includes(clean);
        return (
          <span
            key={`${word}-${i}`}
            style={{
              display: 'inline-block',
              opacity,
              transform: `translateY(${y}px) scale(${scale})`,
              transformOrigin: '50% 100%',
              color: isAccent ? accentColor : color,
              willChange: 'transform, opacity',
            }}
          >
            {word}
          </span>
        );
      })}
    </div>
  );
};
