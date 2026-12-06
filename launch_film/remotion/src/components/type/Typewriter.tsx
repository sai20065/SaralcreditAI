import React from 'react';
import { useCurrentFrame } from 'remotion';
import { C } from '../../design/tokens';

export interface TypewriterProps {
  lines: string[];
  /** Frames per character. */
  typingSpeed?: number;
  /** Frames to pause between finishing a line and starting the next. */
  lineDelay?: number;
  color?: string;
  cursorColor?: string;
  fontSize?: number;
  /** Frames before typing starts. */
  delay?: number;
  style?: React.CSSProperties;
}

const MONO = "'JetBrains Mono', 'Fira Code', Consolas, 'Courier New', monospace";

export const Typewriter: React.FC<TypewriterProps> = ({
  lines,
  typingSpeed = 2,
  lineDelay = 15,
  color = C.ink,
  cursorColor = C.teal,
  fontSize = 32,
  delay = 0,
  style,
}) => {
  const frame = useCurrentFrame();
  const t = frame - delay;

  // Build a start-frame schedule for every line.
  const schedule: { start: number; end: number }[] = [];
  let cursor = 0;
  for (const line of lines) {
    const end = cursor + line.length * typingSpeed;
    schedule.push({ start: cursor, end });
    cursor = end + lineDelay;
  }

  // The cursor sits on the line currently being typed (or the last line once done).
  let activeLine = lines.length - 1;
  for (let i = 0; i < schedule.length; i++) {
    if (t < schedule[i].end + lineDelay || i === schedule.length - 1) {
      activeLine = i;
      break;
    }
  }
  if (t < 0) activeLine = 0;

  const typing = t >= 0 && t < (schedule[activeLine]?.end ?? 0);
  // Solid while typing, blinking when idle (about 1 Hz at 30fps).
  const blinkOn = typing || Math.floor(Math.max(t, 0) / 15) % 2 === 0;

  return (
    <div
      style={{
        fontFamily: MONO,
        fontSize,
        lineHeight: 1.6,
        color,
        whiteSpace: 'pre-wrap',
        ...style,
      }}
    >
      {lines.map((line, i) => {
        const { start } = schedule[i];
        const chars = Math.max(0, Math.min(line.length, Math.floor((t - start) / typingSpeed)));
        const started = t >= start;
        const showCursor = i === activeLine;
        return (
          <div key={i} style={{ minHeight: fontSize * 1.6 }}>
            {started || i === activeLine ? line.slice(0, chars) : ''}
            {showCursor && (
              <span
                style={{
                  display: 'inline-block',
                  width: fontSize * 0.55,
                  height: fontSize * 1.05,
                  marginLeft: 2,
                  verticalAlign: 'text-bottom',
                  backgroundColor: cursorColor,
                  opacity: blinkOn ? 1 : 0,
                }}
              />
            )}
          </div>
        );
      })}
    </div>
  );
};
