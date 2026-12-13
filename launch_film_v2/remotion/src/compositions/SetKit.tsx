import React from 'react';
import {
  AbsoluteFill, Series, Sequence, Audio, Video, staticFile, useCurrentFrame, interpolate,
} from 'remotion';
import { C, FONT, TYPE, WEIGHT } from '../design/tokens';
import { FilmGrain, Vignette } from '../components';
import { PlacedScene, voFile } from '../data/timing';
import { outExpo } from '../design/easings';

// A scene render function receives its placement (so visual beats key off p.lead = VO start).
export type SceneRender = (p: PlacedScene) => React.ReactNode;

// ---- Footage: graded + darkened stock under a radial scrim (keeps overlays ≥7:1) ----
export const Footage: React.FC<{
  src: string; kenBurns?: [number, number]; brightness?: number; scrim?: boolean; grain?: number;
}> = ({ src, kenBurns = [1.08, 1.18], brightness = 0.42, scrim = true, grain = 0.07 }) => {
  const frame = useCurrentFrame();
  const kb = interpolate(frame, [0, 300], [kenBurns[0], kenBurns[1]], { extrapolateRight: 'extend' });
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg }}>
      <AbsoluteFill style={{ transform: `scale(${kb})`, filter: `saturate(0.6) contrast(1.05) brightness(${brightness})` }}>
        <Video src={staticFile(src)} style={{ width: '100%', height: '100%', objectFit: 'cover' }} volume={0} loop />
      </AbsoluteFill>
      <FilmGrain intensity={grain} />
      <Vignette intensity={0.6} />
      {scrim && <AbsoluteFill style={{ background: 'radial-gradient(62% 58% at 50% 50%, rgba(5,7,13,0.80), transparent 78%)' }} />}
    </AbsoluteFill>
  );
};

// ---- Caption: body text on a dark scrim, fades in; sits low-center by default ----
export const Caption: React.FC<{
  children: React.ReactNode; startFrame?: number; lang?: keyof typeof FONT;
  position?: 'bottom' | 'center'; size?: number;
}> = ({ children, startFrame = 0, lang = 'body', position = 'bottom', size = TYPE.callout }) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame - startFrame, [0, 14], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const y = interpolate(frame - startFrame, [0, 18], [16, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo });
  return (
    <AbsoluteFill style={{
      display: 'flex', alignItems: position === 'bottom' ? 'flex-end' : 'center',
      justifyContent: 'center', padding: position === 'bottom' ? '0 0 90px' : 0,
    }}>
      <div style={{
        background: C.scrim, padding: '22px 34px', borderRadius: 20, maxWidth: 1500,
        opacity: o, transform: `translateY(${y}px)`, textAlign: 'center',
      }}>
        <span style={{ fontFamily: FONT[lang], fontWeight: WEIGHT.body, fontSize: size, color: C.ink, lineHeight: 1.25 }}>
          {children}
        </span>
      </div>
    </AbsoluteFill>
  );
};

// ---- FadeBlack: dip to / up from black over the scene edges ----
export const FadeEdges: React.FC<{ length: number; inFrames?: number; outFrames?: number }> = ({
  length, inFrames = 18, outFrames = 24,
}) => {
  const frame = useCurrentFrame();
  const oIn = inFrames > 0 ? interpolate(frame, [0, inFrames], [1, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 0;
  const oOut = outFrames > 0 ? interpolate(frame, [length - outFrames, length], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 0;
  return <AbsoluteFill style={{ backgroundColor: '#000', opacity: Math.max(oIn, oOut), pointerEvents: 'none' }} />;
};

// ---- renderSet: lay scenes end-to-end; place each VO at its absolute voStart ----
export const renderSet = (placed: PlacedScene[], fns: Record<string, SceneRender>, voVol = 0.95) => (
  <AbsoluteFill style={{ backgroundColor: C.bg }}>
    <Series>
      {placed.map((p) => (
        <Series.Sequence key={p.id} durationInFrames={p.length}>
          <AbsoluteFill>{fns[p.id](p)}</AbsoluteFill>
        </Series.Sequence>
      ))}
    </Series>
    {placed.filter((p) => p.voId).map((p) => (
      <Sequence key={`vo-${p.id}`} from={p.voStart}>
        <Audio src={staticFile(`audio/${voFile(p.voId!)}`)} volume={voVol} />
      </Sequence>
    ))}
  </AbsoluteFill>
);
