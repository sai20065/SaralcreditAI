import React from 'react';
import { AbsoluteFill, useCurrentFrame, interpolate } from 'remotion';
import { C, GRAD, FONT, TYPE, WEIGHT } from '../design/tokens';
import { ensureFonts } from '../design/fonts';
import {
  KineticHeadline, GradientWord, StatSlam, CounterUp, LowerThird, IllustrativeTag,
  AuroraBackground, Vignette, IndiaMap, QRScan,
} from '../components';
import { Scene, layoutFit } from '../data/timing';
import { Footage, Caption, FadeEdges, renderSet, SceneRender } from './SetKit';

ensureFonts();

export const SET3_SCENES: Scene[] = [
  { id: 's3_01', voId: 's3_01', lead: 20, tail: 48 },
  { id: 's3_02', voId: 's3_02', lead: 18, tail: 42 },
  { id: 's3_03', voId: 's3_03', lead: 18, tail: 54 },
  { id: 's3_04', voId: 's3_04', lead: 18, tail: 54 },
  { id: 's3_05', voId: 's3_05', lead: 16, tail: 36 },
  { id: 's3_06', voId: 's3_06', lead: 20, tail: 150 },
];
export const SET3_PLACED = layoutFit(SET3_SCENES);

// A readiness checklist that fills in (for "it told her exactly what to fix")
const Checklist: React.FC<{ startFrame: number }> = ({ startFrame }) => {
  const frame = useCurrentFrame();
  const items = ['Udyam registration', 'Last 6 months of bills', 'GST return', 'Bank statement'];
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ width: 920 }}>
        {items.map((it, i) => {
          const o = interpolate(frame - startFrame, [i * 26, i * 26 + 14], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
          const checked = interpolate(frame - startFrame, [i * 26 + 20, i * 26 + 34], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
          return (
            <div key={it} style={{
              opacity: o, display: 'flex', alignItems: 'center', gap: 24, marginBottom: 22,
              background: 'rgba(255,255,255,0.04)', border: `1px solid ${C.teal}44`, borderRadius: 16, padding: '22px 30px',
            }}>
              <div style={{
                width: 54, height: 54, borderRadius: 12, border: `2px solid ${C.teal}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 36,
                color: C.teal, opacity: checked,
              }}>✓</div>
              <span style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: 42, color: C.ink }}>{it}</span>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

const F: Record<string, SceneRender> = {
  // She walks in with proof, not a story.
  s3_01: (p) => (
    <AbsoluteFill>
      <Footage src="stock/bank_queue.mp4" brightness={0.46} />
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', padding: 120 }}>
        <KineticHeadline text="NOT A STORY." startFrame={p.lead + 30} size={TYPE.headline} />
        <div style={{ height: 20 }} />
        <KineticHeadline text="PROOF." startFrame={p.lead + 80} size={TYPE.headlineMax} gradientLastWord gradient={GRAD.product} />
      </AbsoluteFill>
      <Caption startFrame={p.lead + 170}>A file her bank officer can check in a single scan.</Caption>
    </AbsoluteFill>
  ),
  // It told her exactly what was missing.
  s3_02: (p) => (
    <AbsoluteFill>
      <AuroraBackground hueShift={12} />
      <Checklist startFrame={p.lead} />
      <Caption startFrame={p.lead}>When something was missing, it told her exactly what — and how to fix it.</Caption>
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  ),
  // The payoff: machines bought, women hired.
  s3_03: (p) => (
    <AbsoluteFill>
      <Footage src="stock/tailor_working.mp4" brightness={0.5} kenBurns={[1.1, 1.2]} />
      <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <StatSlam value="2 machines · 3 jobs" label="growth, one file at a time" startFrame={p.lead + 110} gradient={GRAD.product} />
      </AbsoluteFill>
      <IllustrativeTag startFrame={10} />
    </AbsoluteFill>
  ),
  // The thesis.
  s3_04: (p) => (
    <AbsoluteFill>
      <AuroraBackground />
      <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 34, padding: 120 }}>
        <KineticHeadline text="Startups have venture capital." startFrame={p.lead} size={92} align="center" />
        <KineticHeadline text="Companies have the stock market." startFrame={p.lead + 120} size={92} align="center" />
        <KineticHeadline text="8 crore businesses run through a bank." startFrame={p.lead + 260} size={100} gradientLastWord gradient={GRAD.product} />
        <Caption startFrame={p.lead + 420} position="bottom">We make that road open.</Caption>
      </AbsoluteFill>
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  ),
  // The pilot.
  s3_05: (p) => (
    <AbsoluteFill>
      <AuroraBackground />
      <IndiaMap startFrame={p.lead} litPoint={[38, 58]} litLabel="Karnataka" />
      <AbsoluteFill style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'center', paddingTop: 150 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 16 }}>
          <CounterUp from={0} to={100} durationInFrames={50} startFrame={p.lead + 20} gradient={GRAD.product} size={160} />
          <span style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.subhead, color: C.ink }}>businesses · pilot</span>
        </div>
      </AbsoluteFill>
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  ),
  // End card.
  s3_06: (p) => {
    const frame = useCurrentFrame();
    const qrO = interpolate(frame - p.lead, [70, 100], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    return (
      <AbsoluteFill>
        <AuroraBackground />
        <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 28, padding: 120 }}>
          <KineticHeadline text="Every business deserves a file" startFrame={p.lead} size={84} align="center" />
          <KineticHeadline text="a bank can trust." startFrame={p.lead + 40} size={96} gradientLastWord gradient={GRAD.product} />
          <div style={{ height: 30 }} />
          <GradientWord gradient={GRAD.product} size={120}>SaralcreditAI</GradientWord>
          <div style={{ fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.label, color: C.ink, opacity: 0.85 }}>
            Team BharatStack · Tech4Bharat 2026
          </div>
        </AbsoluteFill>
        <div style={{ position: 'absolute', right: 90, bottom: 90, opacity: qrO, transform: 'scale(0.6)' }}>
          <QRScan startFrame={p.lead + 70} />
        </div>
        <Vignette intensity={0.4} />
      </AbsoluteFill>
    );
  },
};

export const Set3Outcome: React.FC = () => renderSet(SET3_PLACED, F) as React.ReactElement;
