import React from 'react';
import {
  AbsoluteFill,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
  spring,
  Sequence,
} from 'remotion';
import { C } from '../../design/tokens';
import { typeScale } from '../../design/typeScale';
import { easeOutExpo, snapIn } from '../../design/easings';

interface CostBeat {
  label: string;
  stat: string;
  sub: string;
  color: string;
  icon: string;
}

const beats: CostBeat[] = [
  { label: 'TIME', stat: '33 DAYS', sub: 'away from the shop', color: C.gold, icon: '⏳' },
  { label: 'MONEY', stat: '₹8,000–₹25,000', sub: 'in agent fees', color: C.alert, icon: '💸' },
  { label: 'STRESS', stat: '73% REJECTED', sub: '45% never apply', color: '#EF4444', icon: '✕' },
  { label: 'HUMAN', stat: '2 more machines', sub: '3 more jobs — never created', color: C.ink, icon: '—' },
];

const StatSlamBeat: React.FC<{
  beat: CostBeat; localFrame: number; fps: number;
}> = ({ beat, localFrame, fps }) => {
  const slamSpring = spring({ frame: localFrame, fps, config: { damping: 10, stiffness: 200 } });
  const shakeX = localFrame < 8 ? Math.sin(localFrame * 3) * (8 - localFrame) : 0;
  const shakeY = localFrame < 8 ? Math.cos(localFrame * 4) * (8 - localFrame) * 0.5 : 0;
  const opacity = interpolate(localFrame, [0, 5], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  return (
    <AbsoluteFill style={{
      display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center',
      transform: `translate(${shakeX}px, ${shakeY}px)`,
      opacity,
    }}>
      {/* Label */}
      <div style={{
        ...typeScale.label, color: beat.color, fontSize: 20,
        letterSpacing: '0.15em', marginBottom: 24, opacity: 0.7,
      }}>
        {beat.label}
      </div>

      {/* Big stat */}
      <div style={{
        ...typeScale.stat, color: beat.color,
        fontSize: beat.label === 'HUMAN' ? 64 : 100,
        transform: `scale(${0.3 + slamSpring * 0.7})`,
        textAlign: 'center', lineHeight: 1.1,
      }}>
        {beat.stat}
      </div>

      {/* Sub line */}
      <div style={{
        ...typeScale.h3, color: C.ink2, fontSize: 28,
        marginTop: 20, opacity: interpolate(localFrame, [15, 30], [0, 0.6], {
          extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
        }),
        fontStyle: beat.label === 'HUMAN' ? 'italic' : 'normal',
      }}>
        {beat.sub}
      </div>

      {/* Background accent pulse */}
      <div style={{
        position: 'absolute', width: 600, height: 600, borderRadius: '50%',
        background: `radial-gradient(circle, ${beat.color}08, transparent)`,
        transform: `scale(${0.5 + slamSpring * 1.5})`,
        opacity: 0.5,
      }} />
    </AbsoluteFill>
  );
};

export const S03_InflectionPoint: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Each beat gets ~300 frames (10s) with the HUMAN beat longer
  const beatTimings = [
    { start: 0, duration: 240 },     // TIME
    { start: 240, duration: 180 },    // MONEY
    { start: 420, duration: 300 },    // STRESS
    { start: 720, duration: 480 },    // HUMAN
  ];

  // Camera: slow push-in across the whole sequence
  const globalPush = interpolate(frame, [0, 1200], [1, 1.06], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper, transform: `scale(${globalPush})` }}>
      {beats.map((beat, i) => (
        <Sequence key={beat.label} from={beatTimings[i].start} durationInFrames={beatTimings[i].duration}>
          <StatSlamBeat beat={beat} localFrame={frame - beatTimings[i].start} fps={fps} />
        </Sequence>
      ))}

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 40%, rgba(0,0,0,0.5) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
