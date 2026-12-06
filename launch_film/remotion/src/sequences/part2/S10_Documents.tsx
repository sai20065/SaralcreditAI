import React from 'react';
import {
  AbsoluteFill,
  useCurrentFrame,
  useVideoConfig,
  interpolate,
  spring,
} from 'remotion';
import { C } from '../../design/tokens';
import { typeScale } from '../../design/typeScale';
import { easeOutExpo } from '../../design/easings';

const docTypes = [
  { title: 'Bank Dossier', pages: 12, color: C.teal },
  { title: 'Loan Application', pages: 8, color: C.gold },
  { title: 'Project Report / DPR', pages: 15, color: C.info },
];

const sourceLabels = [
  { text: 'COMPUTED', color: C.teal },
  { text: 'FROM DOCUMENT', color: C.gold },
  { text: 'STATED BY OWNER', color: C.info },
];

export const S10_Documents: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Orbit camera around the document fan
  const orbitAngle = interpolate(frame, [0, 660], [-15, 15], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  // QR scan beam
  const qrScanStart = 350;
  const scanProgress = interpolate(frame - qrScanStart, [0, 60], [0, 1], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });
  const scanVerified = frame >= qrScanStart + 60;

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      <div style={{
        position: 'absolute', left: 0, top: 0, width: '100%', height: '100%',
        perspective: 1200,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
      }}>
        {/* 3D Document fan */}
        <div style={{
          position: 'relative', width: 800, height: 600,
          transform: `rotateY(${orbitAngle}deg)`,
          transformStyle: 'preserve-3d',
        }}>
          {docTypes.map((doc, i) => {
            const fanAngle = (i - 1) * 12;
            const enterSpring = spring({
              frame: frame - i * 30, fps,
              config: { damping: 12, stiffness: 100 },
            });
            return (
              <div key={doc.title} style={{
                position: 'absolute', left: '50%', top: '50%',
                width: 300, height: 400, marginLeft: -150, marginTop: -200,
                transform: `rotateY(${fanAngle}deg) translateZ(${i * 40}px) scale(${enterSpring})`,
                transformStyle: 'preserve-3d',
                background: C.paper2,
                border: `1px solid ${doc.color}40`,
                borderRadius: 14, padding: 24,
                boxShadow: `0 20px 60px ${C.paper}80`,
                opacity: enterSpring,
              }}>
                {/* Doc header */}
                <div style={{
                  ...typeScale.label, color: doc.color, fontSize: 11, marginBottom: 12,
                }}>
                  {doc.title}
                </div>

                {/* Chart bars */}
                <div style={{ display: 'flex', alignItems: 'flex-end', gap: 6, height: 100, marginBottom: 16 }}>
                  {Array.from({ length: 8 }, (_, j) => {
                    const barHeight = interpolate(frame - i * 30 - 40, [j * 5, j * 5 + 20], [0, 30 + Math.random() * 60], {
                      extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
                    });
                    return (
                      <div key={j} style={{
                        flex: 1, height: barHeight, borderRadius: 3,
                        background: `${doc.color}60`,
                      }} />
                    );
                  })}
                </div>

                {/* Text lines */}
                {Array.from({ length: 5 }, (_, j) => (
                  <div key={j} style={{
                    height: 8, borderRadius: 4, marginBottom: 8,
                    background: C.line, width: `${60 + j * 8}%`,
                  }} />
                ))}

                {/* QR + SHA seal */}
                <div style={{
                  position: 'absolute', bottom: 20, right: 20,
                  display: 'flex', alignItems: 'center', gap: 8,
                }}>
                  <div style={{
                    width: 40, height: 40, borderRadius: 4,
                    background: C.wash, border: `1px solid ${C.line}`,
                    display: 'grid', gridTemplateColumns: 'repeat(5, 1fr)',
                    gap: 1, padding: 4,
                  }}>
                    {Array.from({ length: 25 }, (_, k) => (
                      <div key={k} style={{
                        background: Math.random() > 0.4 ? C.ink : 'transparent',
                        borderRadius: 1,
                      }} />
                    ))}
                  </div>
                  <div style={{
                    ...typeScale.caption, color: C.ink2, fontSize: 8,
                    maxWidth: 60,
                  }}>
                    SHA-256
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* QR scan beam */}
      {frame >= qrScanStart && (
        <div style={{
          position: 'absolute', left: '50%', top: '50%',
          width: 4, height: 300,
          background: `linear-gradient(180deg, transparent, ${C.ok}, transparent)`,
          transform: `translate(-50%, -50%) translateY(${(scanProgress - 0.5) * 400}px)`,
          opacity: scanVerified ? 0 : 0.8,
          boxShadow: `0 0 20px ${C.ok}`,
        }} />
      )}

      {/* Verified badge */}
      {scanVerified && (
        <div style={{
          position: 'absolute', bottom: 120, width: '100%',
          display: 'flex', justifyContent: 'center',
        }}>
          <div style={{
            padding: '16px 32px', borderRadius: 14,
            background: `${C.ok}15`, border: `2px solid ${C.ok}40`,
            display: 'flex', alignItems: 'center', gap: 12,
            opacity: interpolate(frame - qrScanStart - 60, [0, 20], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            <div style={{ color: C.ok, fontSize: 24 }}>✓</div>
            <div style={{ ...typeScale.h3, color: C.ok, fontSize: 24 }}>
              VERIFIED · UNCHANGED
            </div>
          </div>
        </div>
      )}

      {/* Source labels */}
      <div style={{
        position: 'absolute', top: 80, right: 80,
        display: 'flex', flexDirection: 'column', gap: 12,
      }}>
        {sourceLabels.map((label, i) => (
          <div key={label.text} style={{
            padding: '8px 16px', borderRadius: 999,
            background: `${label.color}15`, border: `1px solid ${label.color}30`,
            ...typeScale.label, color: label.color, fontSize: 12,
            opacity: interpolate(frame - 200 - i * 30, [0, 20], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            {label.text}
          </div>
        ))}
      </div>

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.4) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
