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

const steps = [
  { label: 'Import', done: true },
  { label: 'Check', done: true },
  { label: 'Review', active: true },
  { label: 'Approve', done: false },
  { label: 'File', done: false },
];

const findings = [
  { severity: 'critical', text: 'Duplicate entry: Invoice #247 appears twice. ₹8,400' },
  { severity: 'warning', text: 'Missing invoice: GST liability recorded, no matching purchase ₹3,200' },
  { severity: 'info', text: 'Late entry: 3 entries added after the 25th' },
];

const actions = [
  'Reconciled 42 of 45 entries against Tally export',
  'Drafted GSTR-3B: ₹14,280 output · ₹9,160 ITC',
  'Flagged structural break in margins since August',
];

export const S11_VirtualCA: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Lateral dolly following the stepper
  const dollyX = interpolate(frame, [0, 600], [60, -60], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  const sevColors: Record<string, string> = {
    critical: '#EF4444', warning: C.gold, info: C.teal,
  };

  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      <div style={{ transform: `translateX(${dollyX}px)` }}>
        {/* Header */}
        <div style={{
          padding: '48px 80px 0', display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          opacity: interpolate(frame, [0, 20], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
        }}>
          <div style={{ ...typeScale.h2, fontSize: 36 }}>
            <span style={{ color: C.teal }}>Virtual CA</span>
            <span style={{ color: C.ink }}> — Close the Month</span>
          </div>
          <div style={{
            padding: '10px 24px', background: C.surface, border: `1px solid ${C.line}`,
            borderRadius: 999, ...typeScale.caption, color: C.ink2, fontSize: 16,
          }}>
            November 2026
          </div>
        </div>

        {/* 5-step stepper */}
        <div style={{
          display: 'flex', alignItems: 'center', padding: '40px 120px',
        }}>
          {steps.map((step, i) => {
            const stepDelay = 30 + i * 25;
            const stepSpring = spring({ frame: frame - stepDelay, fps, config: { damping: 14, stiffness: 150 } });
            const isActive = step.active;
            const isDone = step.done;
            return (
              <React.Fragment key={step.label}>
                <div style={{
                  display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12,
                  opacity: stepSpring, transform: `scale(${stepSpring})`,
                }}>
                  <div style={{
                    width: 56, height: 56, borderRadius: '50%',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    background: isDone ? `${C.ok}20` : isActive ? `${C.teal}20` : C.surface,
                    border: `2px solid ${isDone ? C.ok : isActive ? C.teal : C.line}`,
                    boxShadow: isActive ? `0 0 20px ${C.teal}30` : 'none',
                    ...typeScale.h3, fontSize: 20,
                    color: isDone ? C.ok : isActive ? C.teal : C.ink2,
                  }}>
                    {isDone ? '✓' : i + 1}
                  </div>
                  <div style={{
                    ...typeScale.label, fontSize: 12,
                    color: isDone ? C.ok : isActive ? C.teal : C.ink2,
                  }}>
                    {step.label}
                  </div>
                </div>
                {i < steps.length - 1 && (
                  <div style={{
                    flex: 1, height: 2, margin: '0 8px',
                    background: isDone ? C.ok : isActive ? `${C.teal}40` : C.line,
                    opacity: stepSpring,
                  }} />
                )}
              </React.Fragment>
            );
          })}
        </div>

        {/* Two columns: Findings + Actions */}
        <div style={{
          display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 32,
          padding: '0 80px',
        }}>
          {/* Findings */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{
              ...typeScale.label, color: '#EF4444', fontSize: 14,
              paddingBottom: 12, borderBottom: `1px solid ${C.line}`,
              opacity: interpolate(frame, [180, 210], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}>
              Findings
            </div>
            {findings.map((f, i) => (
              <div key={i} style={{
                display: 'flex', alignItems: 'flex-start', gap: 12,
                padding: 16, background: C.surface, borderRadius: 12,
                opacity: interpolate(frame - 220 - i * 25, [0, 15], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
                transform: `translateY(${interpolate(frame - 220 - i * 25, [0, 15], [10, 0], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })}px)`,
              }}>
                <div style={{
                  width: 8, height: 8, borderRadius: '50%', marginTop: 6, flexShrink: 0,
                  background: sevColors[f.severity],
                  boxShadow: f.severity === 'critical' ? `0 0 8px ${sevColors[f.severity]}80` : 'none',
                }} />
                <div style={{ ...typeScale.body, color: C.ink2, fontSize: 15, lineHeight: 1.5 }}>
                  {f.text}
                </div>
              </div>
            ))}
          </div>

          {/* Autonomous Actions */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            <div style={{
              ...typeScale.label, color: C.ok, fontSize: 14,
              paddingBottom: 12, borderBottom: `1px solid ${C.line}`,
              opacity: interpolate(frame, [180, 210], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
            }}>
              Autonomous Actions
            </div>
            {actions.map((a, i) => (
              <div key={i} style={{
                display: 'flex', alignItems: 'flex-start', gap: 12,
                padding: 16, background: C.surface, borderRadius: 12,
                borderLeft: `2px solid ${C.ok}40`,
                opacity: interpolate(frame - 240 - i * 25, [0, 15], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
              }}>
                <div style={{ width: 8, height: 8, borderRadius: '50%', marginTop: 6, background: C.teal, flexShrink: 0 }} />
                <div style={{ ...typeScale.body, color: C.ink2, fontSize: 15, lineHeight: 1.5 }}>
                  {a}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Approval card with SANDBOX badge */}
        <div style={{
          margin: '32px 80px 0', padding: '20px 24px',
          background: `${C.teal}08`, border: `1px solid ${C.teal}20`, borderRadius: 14,
          display: 'flex', alignItems: 'center', gap: 16,
          opacity: interpolate(frame, [400, 440], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' }),
        }}>
          <div style={{ fontSize: 24 }}>🔐</div>
          <div style={{ ...typeScale.body, color: C.ink2, fontSize: 15, flex: 1 }}>
            Approval requires <span style={{ color: C.teal, fontWeight: 600 }}>owner's one-time code</span>.
            Filing is sandbox-only. Receipt labelled SIMULATED.
          </div>
          <div style={{
            padding: '8px 20px', borderRadius: 999,
            background: `${C.alert}15`, border: `1px solid ${C.alert}30`,
            ...typeScale.label, color: C.alert, fontSize: 12,
          }}>
            SANDBOX
          </div>
        </div>
      </div>

      {/* Vignette */}
      <AbsoluteFill style={{
        background: 'radial-gradient(ellipse at center, transparent 50%, rgba(0,0,0,0.3) 100%)',
        pointerEvents: 'none',
      }} />
    </AbsoluteFill>
  );
};
