import React from 'react';
import { AbsoluteFill, useCurrentFrame, interpolate } from 'remotion';
import { C, GRAD, FONT, TYPE, WEIGHT } from '../design/tokens';
import { ensureFonts } from '../design/fonts';
import {
  KineticHeadline, StatSlam, CounterUp, ChapterWord, LowerThird, IllustrativeTag,
  AuroraBackground, Vignette, DotField,
} from '../components';
import { Scene, PlacedScene, layoutFit } from '../data/timing';
import { Footage, Caption, FadeEdges, renderSet, SceneRender } from './SetKit';

ensureFonts();

export const SET1_SCENES: Scene[] = [
  { id: 's1_01', voId: 's1_01', lead: 24, tail: 48 },
  { id: 's1_02', voId: 's1_02', lead: 18, tail: 42 },
  { id: 's1_03', voId: 's1_03', lead: 18, tail: 54 },
  { id: 's1_04', voId: 's1_04', lead: 18, tail: 48 },
  { id: 's1_05', voId: 's1_05', lead: 16, tail: 30 },
  { id: 's1_06', voId: 's1_06', lead: 16, tail: 30 },
  { id: 's1_07', voId: 's1_07', lead: 16, tail: 30 },
  { id: 's1_08', voId: 's1_08', lead: 18, tail: 48 },
  { id: 's1_09', voId: 's1_09', lead: 24, tail: 120 },
];
export const SET1_PLACED = layoutFit(SET1_SCENES);

// Small reusable: a failing channel card that dims with a ✕
const ChannelCard: React.FC<{ title: string; verdict: string; startFrame: number; x: string }> = ({
  title, verdict, startFrame, x,
}) => {
  const frame = useCurrentFrame();
  const appear = interpolate(frame - startFrame, [0, 14], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const dim = interpolate(frame - startFrame, [30, 44], [1, 0.32], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const crossS = interpolate(frame - startFrame, [30, 42], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <div style={{
      position: 'absolute', left: x, top: '50%', transform: `translate(-50%,-50%)`, width: 440,
      opacity: appear * dim,
    }}>
      <div style={{
        background: 'rgba(255,255,255,0.04)', border: `1px solid ${C.teal}33`, borderRadius: 20,
        padding: '40px 32px', textAlign: 'center', position: 'relative',
      }}>
        <div style={{ fontFamily: FONT.display, fontWeight: WEIGHT.displayMed, fontSize: 46, color: C.ink, marginBottom: 20 }}>{title}</div>
        <div style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.label, color: C.ink, opacity: 0.85, lineHeight: 1.3 }}>{verdict}</div>
        <div style={{
          position: 'absolute', top: -28, right: -28, width: 64, height: 64, borderRadius: 999,
          background: C.coral, display: 'flex', alignItems: 'center', justifyContent: 'center',
          fontSize: 44, color: C.bg, transform: `scale(${crossS})`,
        }}>✕</div>
      </div>
    </div>
  );
};

const F: Record<string, SceneRender> = {
  // The ceremony the small business never gets invited to.
  s1_01: (p) => (
    <AbsoluteFill>
      <Footage src="stock/confetti_stage.mp4" brightness={0.4} />
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 120 }}>
        <KineticHeadline text="A STARTUP RAISES ON A" startFrame={p.lead} size={TYPE.headline} />
        <div style={{ height: 22 }} />
        <KineticHeadline text="PITCH DECK" startFrame={p.lead + 30} size={TYPE.headlineMax} gradientLastWord gradient={GRAD.product} />
      </AbsoluteFill>
    </AbsoluteFill>
  ),
  // Meet Kavitha.
  s1_02: (p) => (
    <AbsoluteFill>
      <Footage src="stock/tailor_working.mp4" brightness={0.5} />
      <LowerThird name="Kavitha" subtitle="Tailoring unit · Hubli, Karnataka" startFrame={p.lead} />
      <Caption startFrame={p.lead + 70}>Her business runs on a shoebox of bills.</Caption>
      <IllustrativeTag startFrame={10} />
    </AbsoluteFill>
  ),
  // What she actually needs.
  s1_03: (p) => (
    <AbsoluteFill>
      <Footage src="stock/sewing_machine.mp4" brightness={0.4} kenBurns={[1.1, 1.22]} />
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <StatSlam value="₹3.5 lakh" label="2 more machines · 3 more jobs" startFrame={p.lead + 120} gradient={GRAD.product} />
      </AbsoluteFill>
      <IllustrativeTag startFrame={10} />
    </AbsoluteFill>
  ),
  // The scale: 8 crore like her.
  s1_04: (p) => (
    <AbsoluteFill>
      <AuroraBackground />
      <DotField startFrame={p.lead} cols={54} rows={28} />
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 28 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 18 }}>
          <CounterUp from={0} to={8} durationInFrames={60} startFrame={p.lead + 30} gradient={GRAD.product} size={TYPE.headlineMax} />
          <span style={{ fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: 120, color: C.ink }}>crore+</span>
        </div>
        <Caption startFrame={p.lead + 150} position="bottom">
          registered small businesses — nearly a third of India's economy. No investor is coming. Their growth capital is a bank loan.
        </Caption>
      </AbsoluteFill>
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  ),
  // TIME
  s1_05: (p) => (
    <AbsoluteFill>
      <Footage src="stock/bank_queue.mp4" brightness={0.46} />
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <ChapterWord word="TIME" startFrame={p.lead} color={C.ink} />
      </AbsoluteFill>
      <Caption startFrame={p.lead + 40}>Getting a loan costs her weeks away from the shop.</Caption>
    </AbsoluteFill>
  ),
  // MONEY
  s1_06: (p) => (
    <AbsoluteFill>
      <Footage src="stock/cash_counting.mp4" brightness={0.46} />
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <ChapterWord word="MONEY" startFrame={p.lead} color={C.ink} />
      </AbsoluteFill>
      <Caption startFrame={p.lead + 40}>Fees to agents who fill forms she can't read — or moneylenders who take the profit.</Caption>
    </AbsoluteFill>
  ),
  // STRESS
  s1_07: (p) => (
    <AbsoluteFill>
      <Footage src="stock/rejected_stamp.mp4" brightness={0.5} />
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <ChapterWord word="REJECTED" startFrame={p.lead} color={C.coral} />
      </AbsoluteFill>
      <Caption startFrame={p.lead + 40}>And when the answer is no, nobody tells her why.</Caption>
    </AbsoluteFill>
  ),
  // Three channels that were supposed to help — and don't.
  s1_08: (p) => (
    <AbsoluteFill>
      <AuroraBackground hueShift={-10} />
      <ChannelCard title="Digital lenders" verdict="Fast money — but expensive." startFrame={p.lead + 10} x="25%" />
      <ChannelCard title="Finance apps" verdict="Built for salaried city customers." startFrame={p.lead + 120} x="50%" />
      <ChannelCard title="Govt portals" verdict="Hundreds of schemes. Which one fits? Silence." startFrame={p.lead + 250} x="75%" />
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  ),
  // The real gap — and the title line.
  s1_09: (p) => (
    <AbsoluteFill>
      <Footage src="stock/empty_shop.mp4" brightness={0.4} kenBurns={[1.05, 1.16]} />
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 140 }}>
        <KineticHeadline text="THE MONEY EXISTS." startFrame={p.lead} size={TYPE.headline} />
        <div style={{ height: 26 }} />
        <KineticHeadline text="SHE NEEDS A FILE A BANK CAN TRUST" startFrame={p.lead + 70} size={110} gradientLastWord gradient={GRAD.product} />
      </AbsoluteFill>
      <FadeEdges length={p.length} outFrames={40} />
    </AbsoluteFill>
  ),
};

export const Set1Pain: React.FC = () => renderSet(SET1_PLACED, F) as React.ReactElement;
