import React from 'react';
import { AbsoluteFill, Series } from 'remotion';
import { C } from '../design/tokens';
import { Set1Pain } from './Set1Pain';
import { Set2Product } from './Set2Product';
import { Set3Outcome } from './Set3Outcome';
import { SET_TARGET } from '../data/timing';

// The full 6:00 film: three 2:00 sets end-to-end. Each set carries its own VO.
export const Master: React.FC = () => (
  <AbsoluteFill style={{ backgroundColor: C.bg }}>
    <Series>
      <Series.Sequence durationInFrames={SET_TARGET}><Set1Pain /></Series.Sequence>
      <Series.Sequence durationInFrames={SET_TARGET}><Set2Product /></Series.Sequence>
      <Series.Sequence durationInFrames={SET_TARGET}><Set3Outcome /></Series.Sequence>
    </Series>
  </AbsoluteFill>
);
