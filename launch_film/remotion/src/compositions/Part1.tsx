import { AbsoluteFill, Sequence, Audio, staticFile } from 'remotion';
import { C } from '../design/tokens';
import { S01_Ceremony } from '../sequences/part1/S01_Ceremony';
import { S02_RealIndia } from '../sequences/part1/S02_RealIndia';
import { S03_InflectionPoint } from '../sequences/part1/S03_InflectionPoint';
import { S04_FiveWalls } from '../sequences/part1/S04_FiveWalls';
import { S05_WhatFailed } from '../sequences/part1/S05_WhatFailed';
import { S06_Question } from '../sequences/part1/S06_Question';

// VO-driven timings (frames @ 30fps)
// SEQ1: 8.06s + 4.77s VO = ~385 frames + visual pad → 480 frames (16s)
// SEQ2: 24.02s VO = 721 frames + pad → 810 frames (27s)
// SEQ3: 8+6+10+9.8s VO = ~1013 frames + pad → 1110 frames (37s)
// SEQ4: 11.64s VO = 349 frames + pad → 420 frames (14s)
// SEQ5: 19.75+3.28s VO = 690 frames + pad → 780 frames (26s)
// SEQ6: 2.73+2+3.09+2+3.86s VO = 411 frames + pad → 480 frames (16s)
// Total: 480+810+1110+420+780+480 = 4080 frames. Budget: 4500. Spare: 420 → distribute

export const Part1: React.FC = () => {
  return (
    <AbsoluteFill style={{ backgroundColor: C.paper }}>
      {/* SEQ 1: The Ceremony — 0:00–0:18 = 540 frames */}
      <Sequence from={0} durationInFrames={540} name="S01_Ceremony">
        <S01_Ceremony />
      </Sequence>

      {/* SEQ 2: The Real India — 0:18–0:46 = 840 frames */}
      <Sequence from={540} durationInFrames={840} name="S02_RealIndia">
        <S02_RealIndia />
      </Sequence>

      {/* SEQ 3: The Inflection Point — 0:46–1:24 = 1140 frames */}
      <Sequence from={1380} durationInFrames={1140} name="S03_InflectionPoint">
        <S03_InflectionPoint />
      </Sequence>

      {/* SEQ 4: Five Walls — 1:24–1:40 = 480 frames */}
      <Sequence from={2520} durationInFrames={480} name="S04_FiveWalls">
        <S04_FiveWalls />
      </Sequence>

      {/* SEQ 5: What Failed — 1:40–2:08 = 840 frames */}
      <Sequence from={3000} durationInFrames={840} name="S05_WhatFailed">
        <S05_WhatFailed />
      </Sequence>

      {/* SEQ 6: The Question — 2:08–2:30 = 660 frames */}
      <Sequence from={3840} durationInFrames={660} name="S06_Question">
        <S06_Question />
      </Sequence>

      {/* VO audio tracks — will be layered per-shot once assets are copied */}
      {/* Score stem */}
      {/* SFX stem */}
    </AbsoluteFill>
  );
};
