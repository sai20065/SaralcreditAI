import React from 'react';
import { useCurrentFrame, useVideoConfig, interpolate, spring, AbsoluteFill, random } from 'remotion';
import { C, FONT, TYPE, WEIGHT, GRAD } from '../design/tokens';
import { outExpo, SPRING_SNAP, SPRING_SOFT } from '../design/easings';

// ---- DotField: one glowing dot becomes a field filling the frame ----
export const DotField: React.FC<{ startFrame?: number; cols?: number; rows?: number; color?: string }> = ({
  startFrame = 0, cols = 60, rows = 34, color = C.teal,
}) => {
  const frame = useCurrentFrame();
  const total = cols * rows;
  const shown = Math.floor(interpolate(frame - startFrame, [0, 90], [1, total], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo }));
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, 1fr)`, gap: 10, width: 1500, height: 820 }}>
        {Array.from({ length: total }).map((_, i) => {
          const on = i < shown;
          const d = i - shown;
          const o = on ? interpolate(d, [-20, 0], [1, 0.25], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }) : 0;
          return <span key={i} style={{ width: 8, height: 8, borderRadius: 999, background: i === 0 ? C.amber : color, opacity: o, boxShadow: i === 0 ? `0 0 16px ${C.amber}` : 'none' }} />;
        })}
      </div>
    </AbsoluteFill>
  );
};

// ---- IndiaMap: stylized dotted India outline with states lighting up ----
// Rough lon/lat-ish normalized points tracing India's silhouette (approximate).
const INDIA = [
  [34,8],[40,6],[46,9],[50,14],[47,20],[52,22],[58,20],[63,24],[60,30],[66,34],
  [62,40],[68,46],[64,52],[70,58],[66,64],[60,70],[56,78],[50,86],[46,80],[42,74],
  [38,68],[34,62],[30,56],[26,50],[22,44],[26,38],[22,32],[26,26],[30,20],[32,14],
];
export const IndiaMap: React.FC<{ startFrame?: number; litPoint?: [number, number]; litLabel?: string }> = ({
  startFrame = 0, litPoint = [38, 58], litLabel = 'Karnataka',
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const draw = interpolate(frame - startFrame, [0, 60], [0, INDIA.length], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const litS = spring({ frame: frame - startFrame - 60, fps, config: SPRING_SNAP });
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <svg width="760" height="860" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid meet">
        <polygon points={INDIA.map((p) => p.join(',')).join(' ')} fill="rgba(46,230,214,0.06)" stroke="rgba(46,230,214,0.25)" strokeWidth="0.5" />
        {INDIA.slice(0, Math.floor(draw)).map((p, i) => (
          <circle key={i} cx={p[0]} cy={p[1]} r="0.9" fill={C.teal} />
        ))}
        <circle cx={litPoint[0]} cy={litPoint[1]} r={litS * 2.4} fill={C.amber} />
        <circle cx={litPoint[0]} cy={litPoint[1]} r={litS * 5} fill="none" stroke={C.amber} strokeWidth="0.4" opacity={0.6} />
      </svg>
      {litS > 0.3 && (
        <div style={{ position: 'absolute', transform: `translate(${(litPoint[0] - 50) * 7}px, ${(litPoint[1] - 50) * 8 + 40}px)`, background: C.scrim, padding: '8px 16px', borderRadius: 10, fontFamily: FONT.body, fontSize: 30, color: C.ink, opacity: litS }}>{litLabel}</div>
      )}
    </AbsoluteFill>
  );
};

// ---- AgentDiagram: nodes build in, connectors draw ----
const NODES = [
  { id: 'router', label: 'Router', x: 18, y: 50 },
  { id: 'ledger', label: 'Ledger', x: 38, y: 28 },
  { id: 'scheme', label: 'Scheme', x: 38, y: 72 },
  { id: 'verifier', label: 'Verifier', x: 62, y: 50 },
  { id: 'dossier', label: 'Dossier', x: 84, y: 50 },
];
const EDGES: [string, string][] = [['router','ledger'],['router','scheme'],['ledger','verifier'],['scheme','verifier'],['verifier','dossier']];
export const AgentDiagram: React.FC<{ startFrame?: number }> = ({ startFrame = 0 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const byId = Object.fromEntries(NODES.map((n) => [n.id, n]));
  return (
    <AbsoluteFill>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }}>
        {EDGES.map(([a, b], i) => {
          const na = byId[a], nb = byId[b];
          const d = interpolate(frame - startFrame - 20 - i * 8, [0, 16], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo });
          return <line key={i} x1={`${na.x}%`} y1={`${na.y}%`} x2={`${na.x + (nb.x - na.x) * d}%`} y2={`${na.y + (nb.y - na.y) * d}%`} stroke={C.teal} strokeWidth={2} opacity={0.5} />;
        })}
      </svg>
      {NODES.map((n, i) => {
        const s = spring({ frame: frame - startFrame - i * 8, fps, config: SPRING_SNAP });
        return (
          <div key={n.id} style={{
            position: 'absolute', left: `${n.x}%`, top: `${n.y}%`, transform: `translate(-50%,-50%) scale(${s})`, opacity: s,
            background: 'rgba(46,230,214,0.1)', border: `2px solid ${C.teal}`, borderRadius: 16, padding: '18px 28px',
            fontFamily: FONT.display, fontWeight: WEIGHT.displayMed, fontSize: 34, color: C.ink,
          }}>{n.label}</div>
        );
      })}
    </AbsoluteFill>
  );
};

// ---- Gauge: readiness score dial ----
export const Gauge: React.FC<{ value: number; max?: number; startFrame?: number; label?: string }> = ({
  value, max = 100, startFrame = 0, label = 'Readiness',
}) => {
  const frame = useCurrentFrame();
  const v = interpolate(frame - startFrame, [0, 50], [0, value], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo });
  const pct = v / max;
  const R = 150, CIRC = Math.PI * R; // half circle
  return (
    <AbsoluteFill style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 20 }}>
      <svg width="420" height="240" viewBox="0 0 420 240">
        <path d="M 30 210 A 180 180 0 0 1 390 210" fill="none" stroke="rgba(255,255,255,0.12)" strokeWidth="24" strokeLinecap="round" />
        <path d="M 30 210 A 180 180 0 0 1 390 210" fill="none" stroke={C.teal} strokeWidth="24" strokeLinecap="round"
          strokeDasharray={`${Math.PI * 180}`} strokeDashoffset={`${Math.PI * 180 * (1 - pct)}`} />
      </svg>
      <div style={{ fontFamily: FONT.display, fontWeight: WEIGHT.display, fontSize: 120, color: C.ink, marginTop: -90 }}>{Math.round(v)}</div>
      <div style={{ fontFamily: FONT.body, fontSize: TYPE.label, color: C.ink }}>{label} / {max}</div>
    </AbsoluteFill>
  );
};

// ---- HashChain: linked blocks forming a chain ----
export const HashChain: React.FC<{ startFrame?: number; blocks?: number }> = ({ startFrame = 0, blocks = 5 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 0 }}>
      {Array.from({ length: blocks }).map((_, i) => {
        const s = spring({ frame: frame - startFrame - i * 10, fps, config: SPRING_SNAP });
        return (
          <React.Fragment key={i}>
            {i > 0 && <div style={{ width: 40, height: 4, background: C.teal, opacity: s }} />}
            <div style={{ width: 120, height: 120, borderRadius: 16, background: 'rgba(46,230,214,0.1)', border: `2px solid ${C.teal}`, transform: `scale(${s})`, opacity: s, display: 'flex', alignItems: 'center', justifyContent: 'center', fontFamily: FONT.body, fontSize: 22, color: C.teal }}>
              #{String(i + 1).padStart(2, '0')}
            </div>
          </React.Fragment>
        );
      })}
    </AbsoluteFill>
  );
};

// ---- SealBreak: green seal → one digit edited → breaks red ----
export const SealBreak: React.FC<{ startFrame?: number; breakFrame?: number }> = ({ startFrame = 0, breakFrame = 60 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const broken = frame >= startFrame + breakFrame;
  const s = spring({ frame: frame - startFrame, fps, config: SPRING_SNAP });
  const shake = broken ? Math.sin((frame - startFrame - breakFrame) * 2) * Math.max(0, 8 - (frame - startFrame - breakFrame)) : 0;
  const color = broken ? C.red : C.teal;
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ transform: `scale(${s}) translateX(${shake}px)`, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 20 }}>
        <div style={{ width: 160, height: 160, borderRadius: 999, border: `6px solid ${color}`, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 80, color, position: 'relative' }}>
          {broken ? '✕' : '✓'}
          {broken && <div style={{ position: 'absolute', width: 180, height: 6, background: C.red, transform: 'rotate(32deg)' }} />}
        </div>
        <div style={{ fontFamily: FONT.display, fontWeight: WEIGHT.displayMed, fontSize: TYPE.subhead, color }}>
          {broken ? 'Seal broken' : 'Sealed · Unchanged'}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ---- QRScan: a scan beam sweeping a QR, then a check ----
export const QRScan: React.FC<{ startFrame?: number }> = ({ startFrame = 0 }) => {
  const frame = useCurrentFrame();
  const lf = frame - startFrame;
  const scanY = interpolate(lf, [0, 40], [0, 100], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  const done = lf > 44;
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ position: 'relative', width: 240, height: 240, background: '#fff', borderRadius: 12, padding: 16, display: 'grid', gridTemplateColumns: 'repeat(9,1fr)', gap: 3, overflow: 'hidden' }}>
        {Array.from({ length: 81 }).map((_, i) => (
          <span key={i} style={{ background: random(`qr-${i}`) > 0.45 ? '#000' : 'transparent', borderRadius: 2 }} />
        ))}
        {!done && <div style={{ position: 'absolute', left: 0, top: `${scanY}%`, width: '100%', height: 4, background: C.teal, boxShadow: `0 0 16px ${C.teal}` }} />}
      </div>
      {done && <div style={{ position: 'absolute', bottom: 180, fontFamily: FONT.display, fontWeight: WEIGHT.displayMed, fontSize: TYPE.subhead, color: C.teal }}>✓ Verified</div>}
    </AbsoluteFill>
  );
};

// ---- PdfFan3D: PDF pages fanning out in 3D ----
export const PdfFan3D: React.FC<{ startFrame?: number; pages?: number }> = ({ startFrame = 0, pages = 4 }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', perspective: 1400 }}>
      <div style={{ position: 'relative', width: 520, height: 680, transformStyle: 'preserve-3d' }}>
        {Array.from({ length: pages }).map((_, i) => {
          const s = spring({ frame: frame - startFrame - i * 10, fps, config: SPRING_SOFT });
          const ang = (i - (pages - 1) / 2) * 14 * s;
          return (
            <div key={i} style={{
              position: 'absolute', inset: 0, borderRadius: 10, background: '#f6f8fa',
              border: '1px solid rgba(0,0,0,0.12)', boxShadow: '0 20px 60px rgba(0,0,0,0.5)',
              transform: `rotateY(${ang}deg) translateZ(${i * 30}px) scale(${0.8 + s * 0.2})`,
              transformOrigin: 'bottom center', opacity: s,
              padding: 28,
            }}>
              <div style={{ width: '60%', height: 20, background: '#2EB0A5', borderRadius: 4, marginBottom: 16 }} />
              {Array.from({ length: 7 }).map((_, k) => (
                <div key={k} style={{ height: 10, background: '#d7dde3', borderRadius: 3, marginBottom: 12, width: `${90 - k * 6}%` }} />
              ))}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
