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
import { easeOutExpo } from '../../design/easings';

const walls = [
  "They don't know which schemes exist",
  "They can't prepare the documents",
  "The system speaks English, she thinks in Kannada",
  "Nobody checks the books until the bank does",
  "Even when they qualify, nobody tells them",
];

const DustParticle: React.FC<{ x: number; y: number; delay: number }> = ({ x, y, delay }) => {
  const frame = useCurrentFrame();
  const localFrame = frame - delay;
  const opacity = interpolate(localFrame, [0, 5, 20, 35], [0, 0.6, 0.4, 0], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const ty = interpolate(localFrame, [0, 35], [0, -40 - Math.random() * 30], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const tx = interpolate(localFrame, [0, 35], [0, (Math.random() - 0.5) * 60], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  return (
    <div style={{
      position: 'absolute', left: x + tx, top: y + ty,
      width: 3, height: 3, borderRadius: '50%',
      background: C.ink2, opacity,
    }} />
  );
};

export const S04_FiveWalls: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const wallWidth = 160;
  const wallHeight = 500;
  const wallGap = 40;
  const totalWallsWidth = walls.length * wallWidth + (walls.length - 1) * wallGap;
  const startX = (1920 - totalWallsWidth) / 2;

  // Pull back after all walls are up
  const allUpFrame = walls.length * 60 + 30;
  const pullBack = interpolate(frame, [allUpFrame, allUpFrame + 90], [1, 0.75], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: easeOutExpo,
  });

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      <AbsoluteFill style={{ transform: `scale(${pullBack})` }}>
        {/* Small figure on the left */}
        <div style={{
          position: 'absolute', left: startX - 140, bottom: 290,
          width: 40, height: 80, borderRadius: '50% 50% 10px 10px',
          background: C.gold, opacity: 0.6,
        }} />
        <div style={{
          position: 'absolute', left: startX - 136, bottom: 370,
          width: 32, height: 32, borderRadius: '50%',
          background: C.gold, opacity: 0.6,
        }} />

        {/* Bank icon on the right */}
        <div style={{
          position: 'absolute', right: startX - 140, bottom: 300,
          display: 'flex', flexDirection: 'column', alignItems: 'center',
        }}>
          <div style={{
            width: 60, height: 8, background: C.line,
            borderRadius: '4px 4px 0 0',
          }} />
          <div style={{ display: 'flex', gap: 8 }}>
            {[0, 1, 2].map(i => (
              <div key={i} style={{ width: 12, height: 50, background: C.line }} />
            ))}
          </div>
          <div style={{ width: 70, height: 6, background: C.line }} />
        </div>

        {/* Five walls */}
        {walls.map((text, i) => {
          const slamFrame = i * 60;
          const localFrame = frame - slamFrame;
          const wallSpring = spring({
            frame: localFrame, fps,
            config: { damping: 8, stiffness: 250 },
          });
          const translateY = interpolate(wallSpring, [0, 1], [wallHeight + 100, 0], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          });
          const shakeX = localFrame > 0 && localFrame < 10
            ? Math.sin(localFrame * 5) * (10 - localFrame) * 0.5 : 0;

          const wallX = startX + i * (wallWidth + wallGap);

          return (
            <React.Fragment key={i}>
              {/* Wall */}
              <div style={{
                position: 'absolute',
                left: wallX, bottom: 290,
                width: wallWidth, height: wallHeight,
                background: `linear-gradient(180deg, ${C.wash}, ${C.surface})`,
                border: `1px solid ${C.line}`,
                borderRadius: '8px 8px 0 0',
                transform: `translateY(${translateY}px) translateX(${shakeX}px)`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                padding: 16,
              }}>
                <div style={{
                  ...typeScale.caption, color: C.ink2, fontSize: 14,
                  textAlign: 'center', lineHeight: 1.5,
                  writingMode: 'vertical-rl', textOrientation: 'mixed',
                  transform: 'rotate(180deg)',
                }}>
                  {text}
                </div>
              </div>

              {/* Wall number */}
              <div style={{
                position: 'absolute',
                left: wallX + wallWidth / 2 - 16, bottom: 250,
                width: 32, height: 32, borderRadius: '50%',
                background: C.tealSoft,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                ...typeScale.label, color: C.teal, fontSize: 14,
                opacity: wallSpring,
              }}>
                {i + 1}
              </div>

              {/* Dust particles */}
              {localFrame > 0 && localFrame < 40 && Array.from({ length: 8 }, (_, j) => (
                <DustParticle
                  key={`${i}-${j}`}
                  x={wallX + Math.random() * wallWidth}
                  y={290}
                  delay={slamFrame + j * 2}
                />
              ))}
            </React.Fragment>
          );
        })}

        {/* Ground line */}
        <div style={{
          position: 'absolute', left: 0, bottom: 288,
          width: '100%', height: 2, background: C.line,
        }} />
      </AbsoluteFill>

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.4) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
