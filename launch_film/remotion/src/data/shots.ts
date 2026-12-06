import { FPS } from '../design/tokens';

const sec = (s: number) => Math.round(s * FPS);

export interface SequenceDef {
  id: string;
  name: string;
  part: 1 | 2;
  startFrame: number;
  durationInFrames: number;
  voIds: string[];
}

export const sequences: SequenceDef[] = [
  // Part 1 — "The Invisible Engine" (2:30 = 4500 frames)
  {
    id: 'S01', name: 'The Ceremony', part: 1,
    startFrame: 0, durationInFrames: sec(22),
    voIds: ['seq01_shot01', 'seq01_shot02'],
  },
  {
    id: 'S02', name: 'The Real India', part: 1,
    startFrame: sec(22), durationInFrames: sec(26),
    voIds: ['seq02_shot01'],
  },
  {
    id: 'S03', name: 'The Inflection Point', part: 1,
    startFrame: sec(48), durationInFrames: sec(40),
    voIds: ['seq03_shot01', 'seq03_shot02', 'seq03_shot03', 'seq03_shot04'],
  },
  {
    id: 'S04', name: 'The Five Walls', part: 1,
    startFrame: sec(88), durationInFrames: sec(24),
    voIds: ['seq04_shot01'],
  },
  {
    id: 'S05', name: 'What Failed', part: 1,
    startFrame: sec(112), durationInFrames: sec(22),
    voIds: ['seq05_shot01', 'seq05_shot02'],
  },
  {
    id: 'S06', name: 'The Question', part: 1,
    startFrame: sec(134), durationInFrames: sec(16),
    voIds: ['seq06_shot01', 'seq06_shot02', 'seq06_shot03'],
  },

  // Part 2 — "The Bridge" (2:30 = 4500 frames)
  {
    id: 'S07', name: 'The Answer', part: 2,
    startFrame: 0, durationInFrames: sec(20),
    voIds: ['seq07_shot01'],
  },
  {
    id: 'S08', name: 'She Speaks, It Listens', part: 2,
    startFrame: sec(20), durationInFrames: sec(28),
    voIds: ['seq08_shot01'],
  },
  {
    id: 'S09', name: 'Schemes and the Gate', part: 2,
    startFrame: sec(48), durationInFrames: sec(24),
    voIds: ['seq09_shot01'],
  },
  {
    id: 'S10', name: 'The Documents', part: 2,
    startFrame: sec(72), durationInFrames: sec(22),
    voIds: ['seq10_shot01'],
  },
  {
    id: 'S11', name: 'Virtual CA', part: 2,
    startFrame: sec(94), durationInFrames: sec(20),
    voIds: ['seq11_shot01'],
  },
  {
    id: 'S12', name: 'Intelligence', part: 2,
    startFrame: sec(114), durationInFrames: sec(18),
    voIds: ['seq12_shot01'],
  },
  {
    id: 'S13', name: 'The Bridge is Built', part: 2,
    startFrame: sec(132), durationInFrames: sec(8),
    voIds: ['seq13_shot01'],
  },
  {
    id: 'S14', name: 'Closing', part: 2,
    startFrame: sec(140), durationInFrames: sec(10),
    voIds: ['seq14_shot01', 'seq14_shot02'],
  },
];
