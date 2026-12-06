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

const schemes = [
  { name: 'MUDRA Kishore', clause: 'MUDRA_KISHORE_003', domain: 'mudra.org.in' },
  { name: 'PM Vishwakarma', clause: 'PMVISHWA_007', domain: 'pmvishwakarma.gov.in' },
  { name: 'CGTMSE', clause: 'CGTMSE_012', domain: 'cgtmse.in' },
  { name: 'Stand-Up India', clause: 'STANDUP_004', domain: 'standupmitra.in' },
  { name: 'PMEGP', clause: 'PMEGP_009', domain: 'kviconline.gov.in' },
  { name: 'PM SVANidhi', clause: 'SVANIDHI_002', domain: 'pmsvanidhi.mohua.gov.in' },
];

export const S09_SchemesGate: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Phase 1: Scheme cards cascade (0–360)
  // Phase 2: Citation zoom (360–480)
  // Phase 3: Verifier gate slam (480–720)

  const punchZoomStart = 360;
  const punchScale = frame >= punchZoomStart
    ? interpolate(frame - punchZoomStart, [0, 15, 60, 80], [1, 2.5, 2.5, 1], {
        extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: snapIn,
      })
    : 1;

  const verifierStart = 480;

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* Scheme cards grid */}
      <AbsoluteFill style={{ transform: `scale(${punchScale})`, transformOrigin: '30% 40%' }}>
        <div style={{
          position: 'absolute', left: 80, top: 80, right: 80,
          display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 20,
        }}>
          {schemes.map((scheme, i) => {
            const delay = i * 25;
            const enterSpring = spring({
              frame: frame - delay, fps,
              config: { damping: 14, stiffness: 150 },
            });
            const isZoomed = frame >= punchZoomStart && i === 0;
            return (
              <div key={scheme.name} style={{
                padding: '24px 20px',
                background: C.surface,
                border: `1px solid ${isZoomed ? C.gold : C.line}`,
                borderRadius: 14,
                transform: `scale(${enterSpring}) translateY(${(1 - enterSpring) * 20}px)`,
                opacity: enterSpring,
              }}>
                <div style={{ ...typeScale.h3, color: C.ink, fontSize: 20, marginBottom: 12 }}>
                  {scheme.name}
                </div>
                <div style={{
                  display: 'inline-block',
                  padding: '6px 14px', borderRadius: 999,
                  background: `${C.gold}15`, border: `1px solid ${C.gold}30`,
                  ...typeScale.label, color: C.gold, fontSize: 11,
                }}>
                  {scheme.clause}
                </div>
                <div style={{
                  ...typeScale.caption, color: C.ink2, fontSize: 12, marginTop: 8,
                }}>
                  {scheme.domain}
                </div>
              </div>
            );
          })}
        </div>

        {/* 492 clauses cascade */}
        <div style={{
          position: 'absolute', bottom: 200, width: '100%', textAlign: 'center',
          opacity: interpolate(frame, [200, 240], [0, 1], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          }),
        }}>
          <div style={{ ...typeScale.stat, color: C.teal, fontSize: 80 }}>
            492
          </div>
          <div style={{ ...typeScale.caption, color: C.ink2 }}>
            scheme clauses from 15 government schemes
          </div>
        </div>
      </AbsoluteFill>

      {/* Verifier Gate */}
      {frame >= verifierStart && (
        <AbsoluteFill style={{
          display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center',
          backgroundColor: `${C.paper}F0`,
        }}>
          {/* Uncited answer tries to pass */}
          <div style={{
            padding: '20px 32px', borderRadius: 14,
            background: C.surface, border: `1px solid ${C.line}`,
            marginBottom: 40,
            opacity: interpolate(frame - verifierStart, [0, 20, 60, 70], [0, 1, 1, 0.3], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            <div style={{ ...typeScale.body, color: C.ink2, fontSize: 18 }}>
              "MUDRA loans are available up to ₹10 lakhs for all businesses"
            </div>
            <div style={{
              ...typeScale.label, color: C.alert, fontSize: 11, marginTop: 8,
            }}>
              ⚠ NO CITATION ATTACHED
            </div>
          </div>

          {/* Verifier gate slam */}
          {(() => {
            const gateFrame = frame - verifierStart - 70;
            const gateSpring = spring({
              frame: gateFrame, fps,
              config: { damping: 8, stiffness: 300 },
            });
            const shakeX = gateFrame > 0 && gateFrame < 10
              ? Math.sin(gateFrame * 5) * (10 - gateFrame) : 0;
            return (
              <div style={{
                transform: `translateX(${shakeX}px) scale(${gateSpring})`,
                opacity: gateSpring,
                display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16,
              }}>
                <div style={{
                  width: 300, height: 100, borderRadius: 20,
                  background: 'rgba(239, 68, 68, 0.15)',
                  border: '3px solid #EF4444',
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  boxShadow: '0 0 60px rgba(239, 68, 68, 0.3)',
                }}>
                  <div style={{
                    ...typeScale.h2, color: '#EF4444', fontSize: 36,
                    letterSpacing: '0.1em',
                  }}>
                    BLOCKED
                  </div>
                </div>
                <div style={{
                  ...typeScale.h3, color: C.ink, fontSize: 28,
                  opacity: interpolate(gateFrame, [20, 50], [0, 1], {
                    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
                  }),
                }}>
                  No clause, no claim.
                </div>
              </div>
            );
          })()}
        </AbsoluteFill>
      )}

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.4) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
