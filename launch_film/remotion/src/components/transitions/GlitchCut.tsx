import React from 'react';
import { AbsoluteFill, interpolate, random, useCurrentFrame } from 'remotion';
import { HEIGHT } from '../../design/tokens';

export interface GlitchCutProps {
  children: React.ReactNode;
  triggerFrame: number;
  /** Length of the glitch in frames. */
  glitchFrames?: number;
  /** Max horizontal channel offset in px. */
  maxOffset?: number;
  slices?: number;
}

const CHANNELS = [
  { id: 'glitch-r', matrix: '1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0', dir: -1 },
  { id: 'glitch-g', matrix: '0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0', dir: 0 },
  { id: 'glitch-b', matrix: '0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0', dir: 1 },
] as const;

/**
 * Wrap the footage you want to glitch. For `glitchFrames` frames starting at
 * `triggerFrame`, it renders three channel-isolated copies (screen-blended back
 * to full colour) with per-channel offsets and horizontally displaced slices.
 */
export const GlitchCut: React.FC<GlitchCutProps> = ({
  children,
  triggerFrame,
  glitchFrames = 6,
  maxOffset = 36,
  slices = 6,
}) => {
  const frame = useCurrentFrame();
  const local = frame - triggerFrame;
  const active = local >= 0 && local < glitchFrames;

  if (!active) {
    return <AbsoluteFill>{children}</AbsoluteFill>;
  }

  // Intensity ramps up then collapses so the cut feels violent but resolves.
  const k = interpolate(local, [0, 1, glitchFrames - 1], [0.5, 1, 0.2], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });
  const sliceH = HEIGHT / slices;

  return (
    <AbsoluteFill style={{ backgroundColor: '#000', overflow: 'hidden' }}>
      <svg width={0} height={0} style={{ position: 'absolute' }}>
        <defs>
          {CHANNELS.map((c) => (
            <filter key={c.id} id={c.id} colorInterpolationFilters="sRGB">
              <feColorMatrix type="matrix" values={c.matrix} />
            </filter>
          ))}
        </defs>
      </svg>

      {CHANNELS.map((c) => {
        const channelShift = c.dir * maxOffset * k * (0.6 + 0.4 * random(`gc-ch-${c.id}-${local}`));
        return (
          <AbsoluteFill key={c.id} style={{ mixBlendMode: 'screen', filter: `url(#${c.id})` }}>
            {Array.from({ length: slices }).map((_, s) => {
              const r = random(`gc-slice-${local}-${s}`);
              const displaced = r > 0.45;
              const sliceShift = displaced ? (random(`gc-shift-${local}-${s}`) - 0.5) * 2 * maxOffset * 2.2 * k : 0;
              const top = s * sliceH;
              return (
                <AbsoluteFill
                  key={s}
                  style={{
                    clipPath: `inset(${top}px 0px ${HEIGHT - top - sliceH}px 0px)`,
                    transform: `translateX(${channelShift + sliceShift}px)`,
                  }}
                >
                  {children}
                </AbsoluteFill>
              );
            })}
          </AbsoluteFill>
        );
      })}
    </AbsoluteFill>
  );
};
