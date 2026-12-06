import React, { useMemo } from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { C } from '../../design/tokens';
import { easeInOutExpo } from '../../design/easings';
import { fonts } from '../../design/typeScale';

export interface IndiaMapProps {
  /** State names to light up, in order. Must match keys of STATE_POINTS. Defaults to all. */
  highlightStates?: string[];
  dotColor?: string;
  glowColor?: string;
  durationInFrames: number;
  showLabels?: boolean;
  /** Rendered height of the map in px (width follows aspect ratio). */
  height?: number;
}

// Simplified outline as [lon, lat], clockwise from the north-west.
const OUTLINE: [number, number][] = [
  [74.0, 36.9], [75.6, 36.8], [77.8, 35.5], [78.9, 34.3], [78.0, 32.6], [79.0, 31.0],
  [80.2, 30.6], [81.0, 30.2], [80.1, 28.8], [82.0, 27.9], [84.2, 27.4], [88.1, 26.5],
  [88.1, 27.9], [89.0, 27.3], [92.0, 27.0], [94.5, 28.5], [96.2, 29.0], [97.3, 28.2],
  [96.2, 27.2], [95.0, 26.5], [94.2, 24.0], [93.3, 22.2], [92.3, 23.0], [92.3, 24.6],
  [91.0, 25.1], [89.9, 25.3], [89.8, 26.0], [88.6, 26.4], [88.2, 25.4], [88.9, 24.3],
  [88.6, 23.4], [89.0, 22.0], [88.0, 21.6], [86.9, 21.0], [86.0, 19.9], [85.0, 19.2],
  [84.0, 18.2], [82.3, 16.6], [80.9, 15.8], [80.2, 13.5], [80.3, 11.5], [79.8, 10.3],
  [79.2, 9.2], [78.2, 8.4], [77.5, 8.1], [76.5, 9.0], [75.8, 11.0], [74.8, 12.8],
  [74.0, 14.8], [73.4, 16.5], [72.8, 19.0], [72.8, 20.8], [72.0, 21.1], [70.5, 20.9],
  [69.0, 22.3], [70.2, 22.9], [68.5, 23.5], [68.2, 23.7], [70.0, 24.4], [70.8, 25.8],
  [70.0, 27.6], [72.5, 29.0], [74.0, 30.5], [74.6, 31.5], [74.5, 32.6], [74.0, 34.0],
  [74.6, 35.5],
];

export const STATE_POINTS: Record<string, [number, number]> = {
  'Jammu & Kashmir': [75.0, 33.8],
  'Himachal Pradesh': [77.3, 31.9],
  Punjab: [75.3, 31.0],
  Uttarakhand: [79.2, 30.2],
  Haryana: [76.2, 29.2],
  Delhi: [77.2, 28.6],
  Rajasthan: [74.0, 26.5],
  'Uttar Pradesh': [80.5, 26.8],
  Bihar: [85.5, 25.7],
  Assam: [92.5, 26.3],
  Gujarat: [71.5, 22.6],
  'Madhya Pradesh': [78.0, 23.5],
  Jharkhand: [85.5, 23.6],
  'West Bengal': [87.8, 23.5],
  Chhattisgarh: [82.0, 21.5],
  Odisha: [84.5, 20.5],
  Maharashtra: [75.5, 19.5],
  Telangana: [79.0, 17.8],
  'Andhra Pradesh': [79.5, 15.6],
  Goa: [74.0, 15.4],
  Karnataka: [76.2, 14.8],
  'Tamil Nadu': [78.5, 11.0],
  Kerala: [76.5, 10.3],
};

// Projection: simple equirectangular, scaled into a 620 x 660 viewBox.
const LON0 = 67.5;
const LAT1 = 37.5;
const K = 20;
const VB_W = 620;
const VB_H = 640;
const project = ([lon, lat]: [number, number]): [number, number] => [(lon - LON0) * K, (LAT1 - lat) * K];

export const IndiaMap: React.FC<IndiaMapProps> = ({
  highlightStates,
  dotColor = C.teal,
  glowColor = C.tealD,
  durationInFrames,
  showLabels = false,
  height = 900,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const states = useMemo(
    () => (highlightStates ?? Object.keys(STATE_POINTS)).filter((s) => STATE_POINTS[s]),
    [highlightStates],
  );

  const pathD = useMemo(
    () => OUTLINE.map((pt, i) => `${i === 0 ? 'M' : 'L'}${project(pt).join(' ')}`).join(' ') + ' Z',
    [],
  );

  const drawEnd = durationInFrames * 0.3;
  const draw = interpolate(frame, [0, drawEnd], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeInOutExpo,
  });
  const fillOpacity = interpolate(frame, [drawEnd * 0.6, drawEnd + 10], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  });

  const lightStart = drawEnd;
  const lightSpan = Math.max(durationInFrames * 0.6, 1);
  const perState = states.length > 1 ? lightSpan / states.length : 0;

  const width = (height * VB_W) / VB_H;

  return (
    <AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center' }}>
      <svg width={width} height={height} viewBox={`0 0 ${VB_W} ${VB_H}`} style={{ overflow: 'visible' }}>
        <defs>
          <filter id="india-glow" x="-100%" y="-100%" width="300%" height="300%">
            <feGaussianBlur stdDeviation="7" />
          </filter>
          <linearGradient id="india-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={C.wash} />
            <stop offset="100%" stopColor={C.tealSoft} />
          </linearGradient>
        </defs>

        <path d={pathD} fill="url(#india-fill)" opacity={fillOpacity * 0.85} />
        <path
          d={pathD}
          fill="none"
          stroke={dotColor}
          strokeWidth={2.5}
          strokeLinejoin="round"
          pathLength={1}
          strokeDasharray={1}
          strokeDashoffset={1 - draw}
          style={{ filter: `drop-shadow(0 0 6px ${glowColor}88)` }}
        />

        {states.map((name, i) => {
          const [cx, cy] = project(STATE_POINTS[name]);
          const local = frame - (lightStart + i * perState);
          if (local < 0) return null;
          const s = spring({ frame: local, fps, config: { damping: 10, stiffness: 180, mass: 0.6 } });
          const ring = interpolate(local, [0, 24], [0, 1], {
            extrapolateLeft: 'clamp',
            extrapolateRight: 'clamp',
          });
          const pulse = 0.75 + 0.25 * Math.sin((frame + i * 7) / 9);
          return (
            <g key={name}>
              <circle cx={cx} cy={cy} r={16 * s} fill={glowColor} opacity={0.55 * pulse} filter="url(#india-glow)" />
              <circle
                cx={cx}
                cy={cy}
                r={6 + ring * 26}
                fill="none"
                stroke={glowColor}
                strokeWidth={2}
                opacity={(1 - ring) * 0.8}
              />
              <circle cx={cx} cy={cy} r={6.5 * s} fill={dotColor} stroke={C.ink} strokeWidth={1.5} />
              {showLabels && (
                <text
                  x={cx + 12}
                  y={cy - 10}
                  fill={C.ink2}
                  fontFamily={fonts.body}
                  fontSize={13}
                  fontWeight={500}
                  opacity={interpolate(local, [6, 18], [0, 1], {
                    extrapolateLeft: 'clamp',
                    extrapolateRight: 'clamp',
                  })}
                >
                  {name}
                </text>
              )}
            </g>
          );
        })}
      </svg>
    </AbsoluteFill>
  );
};
