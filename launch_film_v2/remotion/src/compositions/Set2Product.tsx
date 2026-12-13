import React from 'react';
import { AbsoluteFill, Video, staticFile, useCurrentFrame, interpolate, spring, useVideoConfig } from 'remotion';
import { C, GRAD, FONT, TYPE, WEIGHT } from '../design/tokens';
import { ensureFonts } from '../design/fonts';
import {
  GradientWord, AuroraBackground, Vignette,
  BrowserFrame, ZoomTo, Callout, SelectionBox, SimulatedRibbon,
  AgentDiagram, Gauge, HashChain, SealBreak, QRScan, PdfFan3D,
} from '../components';
import { Scene, layoutFit } from '../data/timing';
import { Caption, FadeEdges, renderSet, SceneRender } from './SetKit';
import { SPRING_SNAP } from '../design/easings';

ensureFonts();

export const SET2_SCENES: Scene[] = [
  { id: 's2_01', voId: 's2_01', lead: 18, tail: 36 },
  { id: 's2_02', voId: 's2_02', lead: 18, tail: 48 },
  { id: 's2_03', voId: 's2_03', lead: 18, tail: 48 },
  { id: 's2_04', voId: 's2_04', lead: 18, tail: 48 },
  { id: 's2_05', voId: 's2_05', lead: 18, tail: 54 },
  { id: 's2_06', voId: 's2_06', lead: 16, tail: 36 },
  { id: 's2_07', voId: 's2_07', lead: 20, tail: 96 },
];
export const SET2_PLACED = layoutFit(SET2_SCENES);

const AppInFrame: React.FC<{ src: string; url: string }> = ({ src, url }) => (
  <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
    <BrowserFrame url={url} width={1560} height={880}>
      <Video src={staticFile(src)} style={{ width: '100%', height: '100%', objectFit: 'cover' }} volume={0} loop />
    </BrowserFrame>
  </AbsoluteFill>
);

const Badge: React.FC<{ text: string; startFrame: number; x: string; y: string }> = ({ text, startFrame, x, y }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - startFrame, fps, config: SPRING_SNAP });
  return (
    <div style={{
      position: 'absolute', left: x, top: y, transform: `translate(-50%,-50%) scale(${s})`, opacity: s,
      background: C.scrim, border: `1px solid ${C.teal}`, borderRadius: 999, padding: '12px 24px',
      fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.label, color: C.ink, whiteSpace: 'nowrap',
    }}>{text}</div>
  );
};

const F: Record<string, SceneRender> = {
  // Wordmark reveal.
  s2_01: (p) => {
    return (
      <AbsoluteFill>
        <AuroraBackground />
        <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 20 }}>
          <div><GradientWord gradient={GRAD.product} size={200}>SaralcreditAI</GradientWord></div>
          <Caption startFrame={p.lead + 20} position="center" size={TYPE.subhead}>Credit access that speaks your language.</Caption>
        </AbsoluteFill>
        <FadeEdges length={p.length} outFrames={0} />
      </AbsoluteFill>
    );
  },
  // Architecture: agents + auditor + owner.
  s2_02: (p) => (
    <AbsoluteFill>
      <AuroraBackground hueShift={10} />
      <AgentDiagram startFrame={p.lead} />
      <Badge text="4 AI models" startFrame={p.lead + 70} x="50%" y="14%" />
      <Badge text="The AI proposes · code verifies" startFrame={p.lead + 150} x="50%" y="86%" />
      <Caption startFrame={p.lead + 240} position="bottom">A strict auditor checks their work. The owner makes every decision.</Caption>
      <Vignette intensity={0.4} />
    </AbsoluteFill>
  ),
  // Real app: Kannada question → cited answer.
  s2_03: (p) => (
    <AbsoluteFill>
      <AuroraBackground />
      <ZoomTo x={30} y={55} scale={1.35} inFrame={p.lead + 150} holdFrames={160} outFrames={40} inDur={28}>
        <AppInFrame src="recordings/chat_q.mp4" url="saralcredit.ai/ui · ಕನ್ನಡ" />
      </ZoomTo>
      <Callout x={34} y={30} labelX={70} labelY={16} text="Asked & answered in Kannada" startFrame={p.lead + 60} />
      <Caption startFrame={p.lead}>She asks in Kannada. Snaps a bill. It lands in her books — arithmetic done in code.</Caption>
    </AbsoluteFill>
  ),
  // Close-the-month: auditor flags, owner approves with OTP. SIMULATED.
  s2_04: (p) => (
    <AbsoluteFill>
      <AuroraBackground hueShift={-8} />
      <AppInFrame src="recordings/chat_tour.mp4" url="saralcredit.ai/ui · Close the month" />
      <SelectionBox x={11} y={24} w={24} h={46} tag="Auditor findings" startFrame={p.lead + 50} />
      <Callout x={62} y={40} labelX={82} labelY={20} text="Approve with a one-time code" startFrame={p.lead + 220} />
      <SimulatedRibbon startFrame={p.lead + 40} />
      <Caption startFrame={p.lead}>Month end: duplicates, missing invoices, tax mismatches flagged. It never approves — she does.</Caption>
    </AbsoluteFill>
  ),
  // Readiness + schemes + the citation gate.
  s2_05: (p) => {
    const frame = useCurrentFrame();
    const showBlocked = frame - p.lead > 430;
    const blockS = interpolate(frame - p.lead, [430, 448], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
    return (
      <AbsoluteFill>
        <AuroraBackground />
        {!showBlocked ? (
          <>
            <div style={{ position: 'absolute', left: 0, top: -40, width: '55%', height: '100%' }}>
              <Gauge value={78} startFrame={p.lead} label="Loan-readiness" />
            </div>
            <div style={{ position: 'absolute', right: '6%', top: '50%', transform: 'translateY(-50%)', width: 620 }}>
              {['PM MUDRA — Kishore', 'Stand-Up India', 'PMEGP', 'CGTMSE cover'].map((s, i) => {
                const o = interpolate(frame - p.lead, [120 + i * 24, 138 + i * 24], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
                return (
                  <div key={s} style={{
                    opacity: o, background: 'rgba(46,230,214,0.08)', border: `1px solid ${C.teal}55`, borderRadius: 14,
                    padding: '18px 24px', marginBottom: 16, display: 'flex', justifyContent: 'space-between', alignItems: 'center',
                    fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: 36, color: C.ink,
                  }}>
                    <span>{s}</span>
                    <span style={{ color: C.teal, fontSize: 28 }}>cited ✓</span>
                  </div>
                );
              })}
            </div>
            <Caption startFrame={p.lead}>It scores how loan-ready her books are, and finds the schemes she fits — each with its official rule.</Caption>
          </>
        ) : (
          <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 30 }}>
            <div style={{
              transform: `scale(${0.8 + blockS * 0.2})`, opacity: blockS,
              border: `4px solid ${C.coral}`, borderRadius: 24, padding: '28px 56px',
              fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: 120, color: C.coral, letterSpacing: '0.06em',
            }}>BLOCKED</div>
            <Caption startFrame={p.lead + 448} position="bottom">No official rule behind an answer? The answer is blocked.</Caption>
          </AbsoluteFill>
        )}
        <Vignette intensity={0.4} />
      </AbsoluteFill>
    );
  },
  // Honest intelligence.
  s2_06: (p) => (
    <AbsoluteFill>
      <AuroraBackground hueShift={14} />
      <AppInFrame src="recordings/chat_tour.mp4" url="saralcredit.ai/ui · Intelligence" />
      <Callout x={50} y={40} labelX={78} labelY={16} text="Honest about what it doesn't know" startFrame={p.lead + 40} />
      <Caption startFrame={p.lead}>It shows her margins and trends — and is honest about its uncertainty.</Caption>
    </AbsoluteFill>
  ),
  // The sealed bank file.
  s2_07: (p) => {
    const frame = useCurrentFrame();
    const lf = frame - p.lead;
    // beat timeline within the VO (≈939f): fan → hash → qr → seal-break
    return (
      <AbsoluteFill>
        <AuroraBackground />
        {lf < 300 && (
          <>
            <PdfFan3D startFrame={p.lead} pages={5} />
            <Caption startFrame={p.lead}>Then it builds the bank file — every number traced to its source.</Caption>
          </>
        )}
        {lf >= 300 && lf < 520 && (
          <>
            <HashChain startFrame={p.lead + 300} blocks={5} />
            <Caption startFrame={p.lead + 300}>Sealed with a cryptographic hash chain.</Caption>
          </>
        )}
        {lf >= 520 && lf < 720 && (
          <>
            <QRScan startFrame={p.lead + 520} />
            <Caption startFrame={p.lead + 520}>The bank scans one code and knows nothing was changed.</Caption>
          </>
        )}
        {lf >= 720 && (
          <>
            <SealBreak startFrame={p.lead + 720} breakFrame={90} />
            <Caption startFrame={p.lead + 760} position="bottom">Change one digit — and the seal breaks.</Caption>
          </>
        )}
        <Vignette intensity={0.4} />
        <FadeEdges length={p.length} outFrames={40} />
      </AbsoluteFill>
    );
  },
};

// Cursor overlay for the Kannada chat scene (relative to scene start)
export const Set2Product: React.FC = () => renderSet(SET2_PLACED, F) as React.ReactElement;
