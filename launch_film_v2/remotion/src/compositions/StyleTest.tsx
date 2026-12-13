import React from 'react';
import { AbsoluteFill, Sequence, Series, Video, Audio, staticFile, useCurrentFrame, interpolate } from 'remotion';
import { C, GRAD, FONT, TYPE, WEIGHT, FPS } from '../design/tokens';
import { ensureFonts } from '../design/fonts';
import {
  KineticHeadline, ScrimText, GradientWord, StatSlam, CounterUp,
  AuroraBackground, FilmGrain, Vignette, LightLeak,
  BrowserFrame, AppClip, Cursor, ClickRipple, ZoomTo, Callout, SelectionBox,
} from '../components';

ensureFonts();

// ---- Segment 1: Set-1 look — kinetic type over graded stock (6s / 360f) ----
const Seg1: React.FC = () => {
  const frame = useCurrentFrame();
  const kb = interpolate(frame, [0, 360], [1.08, 1.18]); // ken burns on footage
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg }}>
      {/* Footage layer (graded + grain live only here) */}
      <AbsoluteFill style={{ transform: `scale(${kb})`, filter: 'saturate(0.55) contrast(1.05) brightness(0.4)' }}>
        <Video src={staticFile('stock/sewing_machine.mp4')} style={{ width: '100%', height: '100%', objectFit: 'cover' }} volume={0} loop />
      </AbsoluteFill>
      <FilmGrain intensity={0.07} />
      <Vignette intensity={0.6} />
      {/* Scrim behind the type so white headline always clears 7:1 over footage (spec §8) */}
      <AbsoluteFill style={{ background: 'radial-gradient(60% 55% at 50% 50%, rgba(5,7,13,0.78), transparent 75%)' }} />
      {/* Text layer — ABOVE grade and scrim */}
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 120 }}>
        <KineticHeadline text="STARTUPS RAISE ON A" startFrame={10} size={TYPE.headline} />
        <div style={{ height: 24 }} />
        <KineticHeadline text="PITCH DECK" startFrame={40} size={TYPE.headlineMax} gradientLastWord gradient={GRAD.product} />
      </AbsoluteFill>
      <LightLeak startFrame={300} durationInFrames={40} />
    </AbsoluteFill>
  );
};

// ---- Segment 2: Set-2 look — real app clip, browser frame, cursor, zoom, callout (8s / 480f) ----
const cursorPath = [
  { frame: 0, x: 960, y: 540 },
  { frame: 60, x: 720, y: 620 },
  { frame: 150, x: 720, y: 620, click: true },
  { frame: 300, x: 1100, y: 300 },
  { frame: 480, x: 1100, y: 300 },
];
const Seg2: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill>
      <AuroraBackground />
      {/* App clip in browser frame, centered, floating */}
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <ZoomTo x={38} y={62} scale={1.5} inFrame={150} holdFrames={90} outFrames={40} inDur={24}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', width: '100%', height: '100%' }}>
            <BrowserFrame url="saralcredit.ai/ui" width={1560} height={880}>
              <Video src={staticFile('recordings/chat_tour.mp4')} style={{ width: '100%', height: '100%', objectFit: 'cover' }} volume={0} loop />
            </BrowserFrame>
          </div>
        </ZoomTo>
      </AbsoluteFill>
      {/* Cursor + ripple (redrawn from path) */}
      <Cursor path={cursorPath} />
      <ClickRipple x={720} y={620} startFrame={150} />
      {/* Callout + selection box */}
      {frame > 60 && frame < 150 && (
        <SelectionBox x={10} y={20} w={22} h={10} tag="Close the month" startFrame={60} />
      )}
      <Callout x={38} y={30} labelX={66} labelY={18} text="Real app · dark theme · Kannada" startFrame={300} />
      {/* Caption on scrim (text ALWAYS on scrim over UI) */}
      <Sequence from={20}>
        <AbsoluteFill style={{ display: 'flex', alignItems: 'flex-end', justifyContent: 'center', paddingBottom: 70 }}>
          <ScrimText startFrame={0}>
            <span style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.callout, color: C.ink }}>
              Speak in Kannada. Snap a bill. It's in the books.
            </span>
          </ScrimText>
        </AbsoluteFill>
      </Sequence>
    </AbsoluteFill>
  );
};

// ---- Segment 3: stat slam (6s / 360f) ----
const Seg3: React.FC = () => {
  return (
    <AbsoluteFill>
      <AuroraBackground hueShift={20} />
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 60 }}>
        <div style={{ display: 'flex', gap: 100, alignItems: 'baseline' }}>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
            <CounterUp from={0} to={840} durationInFrames={70} startFrame={10} gradient={GRAD.product} size={TYPE.headlineMax} />
            <span style={{ fontFamily: FONT.body, fontSize: TYPE.subhead, color: C.ink }}>tests pass</span>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
            <CounterUp from={0} to={1283} durationInFrames={70} startFrame={30} gradient={GRAD.product} size={TYPE.headlineMax} />
            <span style={{ fontFamily: FONT.body, fontSize: TYPE.subhead, color: C.ink }}>official clauses</span>
          </div>
        </div>
        <StatSlam value="4 models · 3 languages" startFrame={120} />
      </AbsoluteFill>
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  );
};

export const StyleTest: React.FC = () => {
  return (
    <AbsoluteFill style={{ backgroundColor: C.bg }}>
      <Series>
        <Series.Sequence durationInFrames={360}><Seg1 /></Series.Sequence>
        <Series.Sequence durationInFrames={480}><Seg2 /></Series.Sequence>
        <Series.Sequence durationInFrames={360}><Seg3 /></Series.Sequence>
      </Series>
      {/* Scratch VO under the cut */}
      <Sequence from={10}><Audio src={staticFile('audio/style_s1.SCRATCH.mp3')} volume={0.9} /></Sequence>
      <Sequence from={370}><Audio src={staticFile('audio/style_s2.SCRATCH.mp3')} volume={0.9} /></Sequence>
    </AbsoluteFill>
  );
};
