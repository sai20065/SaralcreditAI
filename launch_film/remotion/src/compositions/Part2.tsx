import { AbsoluteFill, Sequence, Audio, staticFile } from 'remotion';
import { C } from '../design/tokens';
import { S07_Answer } from '../sequences/part2/S07_Answer';
import { S08_SpeakListen } from '../sequences/part2/S08_SpeakListen';
import { S09_SchemesGate } from '../sequences/part2/S09_SchemesGate';
import { S10_Documents } from '../sequences/part2/S10_Documents';
import { S11_VirtualCA } from '../sequences/part2/S11_VirtualCA';
import { S12_Intelligence } from '../sequences/part2/S12_Intelligence';
import { S13_BridgeBuilt } from '../sequences/part2/S13_BridgeBuilt';
import { S14_Closing } from '../sequences/part2/S14_Closing';

// VO-driven timings (frames @ 30fps)
// SEQ7: 15.52s VO (starts 8s in) → 8s music + 16s VO = 720 frames (24s)
// SEQ8: 16.2s VO = 486 + pad → 570 frames (19s)
// SEQ9: 13.29s VO = 399 + pad → 480 frames (16s)
// SEQ10: 14.78s VO = 443 + pad → 540 frames (18s)
// SEQ11: 18.0s VO = 540 + pad → 630 frames (21s)
// SEQ12: 17.97s VO = 539 + pad → 630 frames (21s)
// SEQ13: 16.1s VO → shortened window, faster edit → 540 frames (18s)
// SEQ14: 2.44+2+2.52s VO = 209 + pad → 390 frames (13s)
// Total: 720+570+480+540+630+630+540+390 = 4500 ✓

export const Part2: React.FC = () => {
  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* SEQ 7: The Answer — 0:00–0:24 = 720 frames */}
      <Sequence from={0} durationInFrames={720} name="S07_Answer">
        <S07_Answer />
      </Sequence>

      {/* SEQ 8: She Speaks, It Listens — 0:24–0:43 = 570 frames */}
      <Sequence from={720} durationInFrames={570} name="S08_SpeakListen">
        <S08_SpeakListen />
      </Sequence>

      {/* SEQ 9: Schemes + The Gate — 0:43–0:59 = 480 frames */}
      <Sequence from={1290} durationInFrames={480} name="S09_SchemesGate">
        <S09_SchemesGate />
      </Sequence>

      {/* SEQ 10: The Documents — 0:59–1:17 = 540 frames */}
      <Sequence from={1770} durationInFrames={540} name="S10_Documents">
        <S10_Documents />
      </Sequence>

      {/* SEQ 11: Virtual CA — 1:17–1:38 = 630 frames */}
      <Sequence from={2310} durationInFrames={630} name="S11_VirtualCA">
        <S11_VirtualCA />
      </Sequence>

      {/* SEQ 12: Intelligence — 1:38–1:59 = 630 frames */}
      <Sequence from={2940} durationInFrames={630} name="S12_Intelligence">
        <S12_Intelligence />
      </Sequence>

      {/* SEQ 13: The Bridge is Built — 1:59–2:17 = 540 frames */}
      <Sequence from={3570} durationInFrames={540} name="S13_BridgeBuilt">
        <S13_BridgeBuilt />
      </Sequence>

      {/* SEQ 14: Closing — 2:17–2:30 = 390 frames */}
      <Sequence from={4110} durationInFrames={390} name="S14_Closing">
        <S14_Closing />
      </Sequence>
    </AbsoluteFill>
  );
};
