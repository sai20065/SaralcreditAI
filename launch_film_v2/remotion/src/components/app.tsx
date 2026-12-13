import React from 'react';
import {
  useCurrentFrame, useVideoConfig, interpolate, spring, AbsoluteFill, Video, Img, staticFile,
} from 'remotion';
import { C, FONT, TYPE, WEIGHT } from '../design/tokens';
import { outExpo, SPRING_SOFT } from '../design/easings';

// ---- BrowserFrame: a clean browser chrome around app content ----
export const BrowserFrame: React.FC<{ children: React.ReactNode; url?: string; width?: number; height?: number }> = ({
  children, url = 'saralcredit.ai', width = 1520, height = 900,
}) => (
  <div style={{
    width, height, borderRadius: 18, overflow: 'hidden',
    background: '#0b1016', border: '1px solid rgba(255,255,255,0.08)',
    boxShadow: '0 40px 120px rgba(0,0,0,0.6)',
  }}>
    <div style={{ height: 52, background: '#11161d', display: 'flex', alignItems: 'center', padding: '0 20px', gap: 10 }}>
      {['#FF5F57', '#FEBC2E', '#28C840'].map((c) => (
        <span key={c} style={{ width: 14, height: 14, borderRadius: 999, background: c }} />
      ))}
      <div style={{
        marginLeft: 20, flex: 1, height: 30, borderRadius: 999, background: '#0b1016',
        display: 'flex', alignItems: 'center', padding: '0 16px',
        fontFamily: FONT.body, fontSize: 20, color: 'rgba(255,255,255,0.6)',
      }}>{url}</div>
    </div>
    <div style={{ width: '100%', height: height - 52, position: 'relative', background: C.bg }}>{children}</div>
  </div>
);

// ---- AppClip: a real recording inside a browser frame on aurora ----
export const AppClip: React.FC<{
  src: string; startFrom?: number; endAt?: number; url?: string; bare?: boolean;
}> = ({ src, startFrom, endAt, url, bare = false }) => {
  const video = (
    <Video
      src={staticFile(src)}
      trimBefore={startFrom}
      trimAfter={endAt}
      style={{ width: '100%', height: '100%', objectFit: 'cover' }}
      volume={0}
    />
  );
  if (bare) return <AbsoluteFill>{video}</AbsoluteFill>;
  return <BrowserFrame url={url}>{video}</BrowserFrame>;
};

// ---- Cursor: redraws pointer along a logged path, spring-smoothed ----
type PathPoint = { frame: number; x: number; y: number; click?: boolean };
export const Cursor: React.FC<{ path: PathPoint[] }> = ({ path }) => {
  const frame = useCurrentFrame();
  if (path.length === 0) return null;
  // find segment
  let a = path[0], b = path[0];
  for (let i = 0; i < path.length - 1; i++) {
    if (frame >= path[i].frame && frame <= path[i + 1].frame) { a = path[i]; b = path[i + 1]; break; }
    if (frame > path[path.length - 1].frame) { a = b = path[path.length - 1]; }
  }
  const span = Math.max(1, b.frame - a.frame);
  const p = interpolate(frame, [a.frame, b.frame], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: outExpo });
  const x = a.x + (b.x - a.x) * p;
  const y = a.y + (b.y - a.y) * p;
  return (
    <>
      <svg width="40" height="40" viewBox="0 0 24 24" style={{ position: 'absolute', left: x, top: y, filter: 'drop-shadow(0 3px 4px rgba(0,0,0,0.6))', transform: 'scale(1.25)', transformOrigin: 'top left' }}>
        <path d="M4 2 L4 20 L9 15 L12 22 L15 21 L12 14 L19 14 Z" fill="#fff" stroke="#111" strokeWidth="1" />
      </svg>
    </>
  );
};

// ---- ClickRipple: teal ring 0→60px over 350ms ----
export const ClickRipple: React.FC<{ x: number; y: number; startFrame: number }> = ({ x, y, startFrame }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lf = frame - startFrame;
  const dur = Math.round(0.35 * fps);
  if (lf < 0 || lf > dur) return null;
  const r = interpolate(lf, [0, dur], [0, 60], { easing: outExpo });
  const o = interpolate(lf, [0, dur], [0.9, 0]);
  return (
    <div style={{
      position: 'absolute', left: x - r, top: y - r, width: r * 2, height: r * 2,
      borderRadius: 999, border: `3px solid ${C.teal}`, opacity: o,
    }} />
  );
};

// ---- ZoomTo: camera zoom toward a point, hold, ease back ----
export const ZoomTo: React.FC<{
  children: React.ReactNode; x: number; y: number; scale?: number;
  inFrame: number; holdFrames?: number; outFrames?: number; inDur?: number;
}> = ({ children, x, y, scale = 1.8, inFrame, holdFrames = 40, outFrames = 20, inDur = 20 }) => {
  const frame = useCurrentFrame();
  const lf = frame - inFrame;
  let s = 1;
  if (lf < 0) s = 1;
  else if (lf < inDur) s = interpolate(lf, [0, inDur], [1, scale], { easing: outExpo });
  else if (lf < inDur + holdFrames) s = scale;
  else if (lf < inDur + holdFrames + outFrames) s = interpolate(lf, [inDur + holdFrames, inDur + holdFrames + outFrames], [scale, 1], { easing: outExpo });
  else s = 1;
  return (
    <AbsoluteFill style={{ transform: `scale(${s})`, transformOrigin: `${x}% ${y}%` }}>{children}</AbsoluteFill>
  );
};

// ---- Spotlight: dim everything except an elliptical area ----
export const Spotlight: React.FC<{ x: number; y: number; rx?: number; ry?: number; startFrame?: number }> = ({
  x, y, rx = 22, ry = 30, startFrame = 0,
}) => {
  const frame = useCurrentFrame();
  const o = interpolate(frame - startFrame, [0, 15], [0, 0.65], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <AbsoluteFill style={{
      background: `radial-gradient(${rx}% ${ry}% at ${x}% ${y}%, transparent 60%, rgba(5,7,13,${o}) 100%)`,
      pointerEvents: 'none',
    }} />
  );
};

// ---- Callout: label card with a connector to an element ----
export const Callout: React.FC<{
  x: number; y: number; labelX: number; labelY: number; text: string; startFrame?: number; color?: string;
}> = ({ x, y, labelX, labelY, text, startFrame = 0, color = C.teal }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - startFrame, fps, config: SPRING_SOFT });
  const draw = interpolate(frame - startFrame, [0, 14], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' });
  return (
    <AbsoluteFill style={{ pointerEvents: 'none' }}>
      <svg width="1920" height="1080" style={{ position: 'absolute', inset: 0 }}>
        <line x1={`${labelX}%`} y1={`${labelY}%`} x2={`${labelX + (x - labelX) * draw}%`} y2={`${labelY + (y - labelY) * draw}%`} stroke={color} strokeWidth={3} />
        <circle cx={`${x}%`} cy={`${y}%`} r={draw * 7} fill={color} />
      </svg>
      <div style={{
        position: 'absolute', left: `${labelX}%`, top: `${labelY}%`, transform: `translate(-50%,-50%) scale(${s})`,
        background: C.scrim, border: `1px solid ${color}`, borderRadius: 14, padding: '14px 22px',
        fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: TYPE.label, color: C.ink, whiteSpace: 'nowrap',
      }}>{text}</div>
    </AbsoluteFill>
  );
};

// ---- SelectionBox: thin teal rectangle with a tag (ref4 style) ----
export const SelectionBox: React.FC<{
  x: number; y: number; w: number; h: number; tag: string; startFrame?: number; color?: string;
}> = ({ x, y, w, h, tag, startFrame = 0, color = C.teal }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: frame - startFrame, fps, config: SPRING_SOFT });
  return (
    <div style={{ position: 'absolute', left: `${x}%`, top: `${y}%`, width: `${w}%`, height: `${h}%`, opacity: s, transform: `scale(${0.96 + s * 0.04})` }}>
      <div style={{ position: 'absolute', inset: 0, border: `2px solid ${color}`, borderRadius: 10 }} />
      <div style={{
        position: 'absolute', top: -34, left: 0, background: color, color: C.bg,
        fontFamily: FONT.body, fontWeight: WEIGHT.body, fontSize: 26, padding: '4px 14px', borderRadius: 8, whiteSpace: 'nowrap',
      }}>{tag}</div>
    </div>
  );
};
