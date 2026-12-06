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
import { typeScale, fonts } from '../../design/typeScale';

export const S14_Closing: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // Phase 1: "We didn't build a lender." (0–73 frames)
  // Phase 2: 2s pause (73–133)
  // Phase 3: "We built a translator." with morphing (133–210)
  // Phase 4: End card (210–300)

  const translatorMorphStart = 160;
  const morphProgress = interpolate(frame - translatorMorphStart, [0, 30, 60, 90], [0, 1, 2, 3], {
    extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
  });

  const translatorTexts = [
    { text: 'translator', lang: 'en' },
    { text: 'अनुवादक', lang: 'hi' },
    { text: 'ಅನುವಾದಕ', lang: 'kn' },
  ];
  const currentTranslator = Math.min(Math.floor(morphProgress), 2);
  const morphOpacity = 1 - (morphProgress % 1) * (currentTranslator < 2 ? 1 : 0);

  return (
    <AbsoluteFill style={{ backgroundColor: '#000000' }}>
      {/* Line 1: "We didn't build a lender." */}
      <Sequence from={0} durationInFrames={130}>
        <AbsoluteFill style={{
          display: 'flex', alignItems: 'center', justifyContent: 'center',
        }}>
          <div style={{
            ...typeScale.h2, color: C.ink, fontSize: 48,
            opacity: interpolate(frame, [0, 30, 100, 130], [0, 1, 1, 0], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            We didn't build a lender.
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* Line 2: "We built a translator." with morphing */}
      <Sequence from={133} durationInFrames={120}>
        <AbsoluteFill style={{
          display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center', gap: 20,
        }}>
          <div style={{
            ...typeScale.h2, color: C.ink, fontSize: 48,
            opacity: interpolate(frame - 133, [0, 20], [0, 1], {
              extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
            }),
          }}>
            We built a{' '}
            <span style={{
              color: C.teal, fontWeight: 700,
              fontFamily: currentTranslator === 2
                ? fonts.kannada
                : currentTranslator === 1
                ? fonts.devanagari
                : fonts.display,
            }}>
              {translatorTexts[currentTranslator].text}
            </span>
            .
          </div>
        </AbsoluteFill>
      </Sequence>

      {/* End card */}
      <Sequence from={253} durationInFrames={47}>
        <AbsoluteFill style={{
          display: 'flex', flexDirection: 'column',
          alignItems: 'center', justifyContent: 'center', gap: 24,
          opacity: interpolate(frame - 253, [0, 15], [0, 1], {
            extrapolateLeft: 'clamp', extrapolateRight: 'clamp',
          }),
        }}>
          {/* Logo */}
          <div style={{ ...typeScale.h1, fontSize: 56, letterSpacing: '-0.02em' }}>
            <span style={{ color: C.teal }}>Saral</span>
            <span style={{ color: C.gold }}>credit</span>
            <span style={{ color: C.ink }}>AI</span>
          </div>

          {/* Team credit */}
          <div style={{ ...typeScale.caption, color: C.ink2, fontSize: 18 }}>
            Team BharatStack · Tech4Bharat 2026
          </div>

          {/* QR placeholder */}
          <div style={{
            width: 100, height: 100, borderRadius: 9,
            background: C.surface, border: `1px solid ${C.line}`,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            ...typeScale.caption, color: C.ink2, fontSize: 12,
          }}>
            QR
          </div>
        </AbsoluteFill>
      </Sequence>
    </AbsoluteFill>
  );
};
