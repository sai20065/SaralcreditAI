import React, { useLayoutEffect, useRef } from 'react';
import { AbsoluteFill, useCurrentFrame } from 'remotion';

export interface FilmGrainProps {
  /**
   * 0-1. Default 0.03 gives a barely-there grain; the value is scaled x10 into
   * layer opacity, so 0.1 is already strong.
   */
  intensity?: number;
  /** Grain refresh rate multiplier (1 = new noise every frame, 0.5 = every other frame). */
  speed?: number;
}

const GW = 480;
const GH = 270;

export const FilmGrain: React.FC<FilmGrainProps> = ({ intensity = 0.03, speed = 1 }) => {
  const frame = useCurrentFrame();
  const ref = useRef<HTMLCanvasElement>(null);
  const seedFrame = Math.floor(frame * speed);

  useLayoutEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const img = ctx.createImageData(GW, GH);
    const data = img.data;

    // Deterministic per-frame noise (xorshift) so renders are reproducible.
    let s = (seedFrame * 2654435761 + 12345) >>> 0 || 1;
    for (let i = 0; i < data.length; i += 4) {
      s ^= s << 13;
      s >>>= 0;
      s ^= s >>> 17;
      s ^= s << 5;
      s >>>= 0;
      const v = s & 255;
      data[i] = v;
      data[i + 1] = v;
      data[i + 2] = v;
      data[i + 3] = 255;
    }
    ctx.putImageData(img, 0, 0);
  }, [seedFrame]);

  return (
    <AbsoluteFill style={{ pointerEvents: 'none', mixBlendMode: 'overlay', opacity: Math.min(1, intensity * 10) }}>
      <canvas
        ref={ref}
        width={GW}
        height={GH}
        style={{ width: '100%', height: '100%', imageRendering: 'auto' }}
      />
    </AbsoluteFill>
  );
};
