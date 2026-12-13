import React from 'react';
import { Composition } from 'remotion';
import { FPS, WIDTH, HEIGHT } from './design/tokens';
import { SET_TARGET } from './data/timing';
import { StyleTest } from './compositions/StyleTest';
import { Set1Pain } from './compositions/Set1Pain';
import { Set2Product } from './compositions/Set2Product';
import { Set3Outcome } from './compositions/Set3Outcome';
import { Master } from './compositions/Master';

const common = { fps: FPS, width: WIDTH, height: HEIGHT };

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition id="StyleTest" component={StyleTest} durationInFrames={1200} {...common} />
      <Composition id="Set1Pain" component={Set1Pain} durationInFrames={SET_TARGET} {...common} />
      <Composition id="Set2Product" component={Set2Product} durationInFrames={SET_TARGET} {...common} />
      <Composition id="Set3Outcome" component={Set3Outcome} durationInFrames={SET_TARGET} {...common} />
      <Composition id="Master" component={Master} durationInFrames={SET_TARGET * 3} {...common} />
    </>
  );
};
