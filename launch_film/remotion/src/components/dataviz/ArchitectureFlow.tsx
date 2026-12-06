import React from 'react';
import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from 'remotion';
import { C, HEIGHT, RADII, WIDTH } from '../../design/tokens';
import { easeInOutExpo, easeOutExpo } from '../../design/easings';
import { fonts } from '../../design/typeScale';

export interface ArchitectureFlowProps {
  durationInFrames: number;
  /** Override node titles / details if needed. */
  nodes?: FlowNode[];
}

export interface FlowNode {
  title: string;
  detail: string[];
  color: string;
}

const DEFAULT_NODES: FlowNode[] = [
  { title: 'Channels', detail: ['WhatsApp', 'Voice call', 'Web'], color: C.info },
  { title: 'Language', detail: ['ಕನ್ನಡ', 'हिन्दी', 'English'], color: C.tealD },
  { title: 'Agents', detail: ['Intake', 'Credit', 'Schemes'], color: C.teal },
  { title: 'Verifier', detail: ['Rule check', 'Source proof'], color: C.gold },
  { title: 'Output', detail: ['Loan report', 'Scheme match'], color: C.ok },
];

const NODE_W = 270;
const NODE_H = 250;
const GAP = (WIDTH - 2 * 90 - 5 * NODE_W) / 4;
const CY = HEIGHT / 2;

export const ArchitectureFlow: React.FC<ArchitectureFlowProps> = ({ durationInFrames, nodes = DEFAULT_NODES }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const n = nodes.length;
  // Each node + its incoming connector occupies one slot of the timeline.
  const slot = (durationInFrames * 0.75) / n;
  const nodeX = (i: number) => 90 + i * (NODE_W + GAP);

  const travelStart = slot * n;

  return (
    <AbsoluteFill>
      <svg width={WIDTH} height={HEIGHT} viewBox={`0 0 ${WIDTH} ${HEIGHT}`}>
        <defs>
          <filter id="flow-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="8" />
          </filter>
        </defs>

        {/* Connectors */}
        {nodes.slice(0, -1).map((_, i) => {
          const x1 = nodeX(i) + NODE_W;
          const x2 = nodeX(i + 1);
          const start = slot * (i + 1) - slot * 0.45;
          const p = interpolate(frame, [start, start + slot * 0.6], [0, 1], {
            extrapolateLeft: 'clamp',
            extrapolateRight: 'clamp',
            easing: easeInOutExpo,
          });
          // Packet travelling along the line once everything has been drawn.
          const loop = ((frame - travelStart - i * 6) % 54) / 54;
          const showPacket = frame >= travelStart && loop >= 0;
          const px = x1 + (x2 - x1) * easeOutExpo(Math.max(0, Math.min(1, loop)));
          return (
            <g key={i}>
              <line
                x1={x1}
                y1={CY}
                x2={x2}
                y2={CY}
                stroke={C.line}
                strokeWidth={3}
                pathLength={1}
                strokeDasharray={1}
                strokeDashoffset={1 - p}
              />
              <line
                x1={x1}
                y1={CY}
                x2={x2}
                y2={CY}
                stroke={nodes[i + 1].color}
                strokeWidth={3}
                strokeLinecap="round"
                pathLength={1}
                strokeDasharray={1}
                strokeDashoffset={1 - p}
              />
              {/* arrow head */}
              <path
                d={`M${x2 - 14} ${CY - 9} L${x2} ${CY} L${x2 - 14} ${CY + 9}`}
                fill="none"
                stroke={nodes[i + 1].color}
                strokeWidth={3}
                strokeLinecap="round"
                strokeLinejoin="round"
                opacity={p > 0.95 ? 1 : 0}
              />
              {showPacket && p >= 1 && (
                <circle cx={px} cy={CY} r={7} fill={C.ink} opacity={1 - Math.max(0, loop - 0.85) / 0.15} />
              )}
            </g>
          );
        })}

        {/* Nodes */}
        {nodes.map((node, i) => {
          const local = frame - slot * i;
          if (local < 0) return null;
          const s = spring({ frame: local, fps, config: { damping: 13, stiffness: 170, mass: 0.7 } });
          const x = nodeX(i);
          const y = CY - NODE_H / 2;
          const scale = interpolate(s, [0, 1], [0.7, 1], { extrapolateLeft: 'clamp' });
          const opacity = interpolate(local, [0, 8], [0, 1], {
            extrapolateLeft: 'clamp',
            extrapolateRight: 'clamp',
          });
          const detailOpacity = interpolate(local, [10, 22], [0, 1], {
            extrapolateLeft: 'clamp',
            extrapolateRight: 'clamp',
          });
          return (
            <g
              key={node.title}
              opacity={opacity}
              transform={`translate(${x + NODE_W / 2} ${CY}) scale(${scale}) translate(${-(x + NODE_W / 2)} ${-CY})`}
            >
              <rect
                x={x}
                y={y}
                width={NODE_W}
                height={NODE_H}
                rx={RADII.lg}
                fill={node.color}
                opacity={0.18}
                filter="url(#flow-glow)"
              />
              <rect
                x={x}
                y={y}
                width={NODE_W}
                height={NODE_H}
                rx={RADII.lg}
                fill={C.surface}
                stroke={node.color}
                strokeWidth={2.5}
              />
              <text
                x={x + 28}
                y={y + 44}
                fill={node.color}
                fontFamily={fonts.body}
                fontWeight={600}
                fontSize={16}
                letterSpacing="0.1em"
              >
                {String(i + 1).padStart(2, '0')}
              </text>
              <text x={x + 28} y={y + 98} fill={C.ink} fontFamily={fonts.display} fontWeight={700} fontSize={42}>
                {node.title}
              </text>
              {node.detail.map((d, di) => (
                <text
                  key={d}
                  x={x + 28}
                  y={y + 148 + di * 32}
                  fill={C.ink2}
                  fontFamily={/[ಀ-೿]/.test(d) ? fonts.kannada : /[ऀ-ॿ]/.test(d) ? fonts.devanagari : fonts.body}
                  fontSize={22}
                  fontWeight={500}
                  opacity={detailOpacity}
                >
                  {d}
                </text>
              ))}
            </g>
          );
        })}
      </svg>
    </AbsoluteFill>
  );
};
