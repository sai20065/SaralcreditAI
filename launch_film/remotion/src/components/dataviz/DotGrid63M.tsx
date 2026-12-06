import React, { useLayoutEffect, useMemo, useRef } from 'react';
import { AbsoluteFill, interpolate, random, useCurrentFrame } from 'remotion';
import { C } from '../../design/tokens';
import { easeInOutExpo, easeOutBack, easeOutExpo } from '../../design/easings';
import { fonts } from '../../design/typeScale';

export interface DotGrid63MProps {
  /** The real number being represented (e.g. 63_000_000). Each grid dot stands for targetCount / totalDots people. */
  targetCount?: number;
  dotColor?: string;
  /** Colour of the 3 lead "portrait" dots. */
  leadColor?: string;
  durationInFrames: number;
  showCounter?: boolean;
}

const W = 1920;
const H = 1080;
const COLS = 96;
const ROWS = 54;
const SPACING = 20;
const OFFSET_X = (W - (COLS - 1) * SPACING) / 2;
const OFFSET_Y = (H - (ROWS - 1) * SPACING) / 2;

interface GridDot {
  x: number;
  y: number;
  /** 0..1 moment (in grid progress) at which the dot starts appearing. */
  appear: number;
}

const buildGrid = (): GridDot[] => {
  const dots: GridDot[] = [];
  const maxDist = Math.hypot(W / 2, H / 2);
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const x = OFFSET_X + c * SPACING;
      const y = OFFSET_Y + r * SPACING;
      const dist = Math.hypot(x - W / 2, y - H / 2) / maxDist;
      const noise = random(`dot-${r}-${c}`);
      // Radial bloom from centre with some scatter so it reads as multiplication, not a wipe.
      dots.push({ x, y, appear: dist * 0.72 + noise * 0.22 });
    }
  }
  return dots;
};

export const DotGrid63M: React.FC<DotGrid63MProps> = ({
  targetCount = 63_000_000,
  dotColor = C.teal,
  leadColor = C.gold,
  durationInFrames,
  showCounter = true,
}) => {
  const frame = useCurrentFrame();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const grid = useMemo(buildGrid, []);

  const introEnd = durationInFrames * 0.2;
  const gridEnd = durationInFrames * 0.92;

  // Lead dots: grow in with overshoot, hold, then shrink into the grid.
  const leadIn = interpolate(frame, [0, introEnd * 0.5], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutBack,
  });
  const leadOut = interpolate(frame, [introEnd, introEnd + durationInFrames * 0.12], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInOutExpo,
  });
  const gridProgress = interpolate(frame, [introEnd, gridEnd], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, W, H);

    // Grid dots
    ctx.fillStyle = dotColor;
    const fadeSpan = 0.1;
    for (let i = 0; i < grid.length; i++) {
      const d = grid[i];
      const t = (gridProgress * (1 + fadeSpan) - d.appear) / fadeSpan;
      if (t <= 0) continue;
      const k = t >= 1 ? 1 : 1 - Math.pow(1 - t, 3);
      ctx.globalAlpha = 0.25 + 0.75 * k;
      ctx.beginPath();
      ctx.arc(d.x, d.y, 6.5 * k, 0, Math.PI * 2);
      ctx.fill();
    }

    // Lead dots (the three portraits)
    const leadRadius = 46 * leadIn * (1 - leadOut * 0.85);
    const leadAlpha = 1 - leadOut * 0.7;
    if (leadRadius > 0.5) {
      const spread = 150 * (1 - leadOut * 0.4);
      for (let i = -1; i <= 1; i++) {
        const cx = W / 2 + i * spread;
        const cy = H / 2;
        const glow = ctx.createRadialGradient(cx, cy, 0, cx, cy, leadRadius * 2.4);
        glow.addColorStop(0, `${leadColor}66`);
        glow.addColorStop(1, `${leadColor}00`);
        ctx.globalAlpha = leadAlpha;
        ctx.fillStyle = glow;
        ctx.beginPath();
        ctx.arc(cx, cy, leadRadius * 2.4, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = leadColor;
        ctx.beginPath();
        ctx.arc(cx, cy, leadRadius, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    ctx.globalAlpha = 1;
  }, [grid, gridProgress, leadIn, leadOut, dotColor, leadColor]);

  const count = Math.round(interpolate(gridProgress, [0, 1], [3, targetCount]));
  const counterOpacity = interpolate(frame, [introEnd, introEnd + 20], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill>
      <canvas
        ref={canvasRef}
        width={W}
        height={H}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
      />
      {showCounter && (
        <AbsoluteFill style={{ justifyContent: 'flex-end', alignItems: 'center', paddingBottom: 56 }}>
          <div
            style={{
              fontFamily: fonts.display,
              fontWeight: 700,
              fontSize: 72,
              color: C.ink,
              opacity: counterOpacity,
              fontVariantNumeric: 'tabular-nums',
              padding: '8px 36px',
              borderRadius: 999,
              background: `${C.paper}CC`,
              textShadow: `0 0 30px ${C.paper}`,
            }}
          >
            {count.toLocaleString('en-IN')}
          </div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};
