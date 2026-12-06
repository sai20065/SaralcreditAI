import { Composition } from 'remotion';
import { Part1 } from './compositions/Part1';
import { Part2 } from './compositions/Part2';
import { FPS, WIDTH, HEIGHT, PART_DURATION_FRAMES } from './design/tokens';

export const RemotionRoot: React.FC = () => {
  return (
    <>
      <Composition
        id="Part1"
        component={Part1}
        durationInFrames={PART_DURATION_FRAMES}
        fps={FPS}
        width={WIDTH}
        height={HEIGHT}
      />
      <Composition
        id="Part2"
        component={Part2}
        durationInFrames={PART_DURATION_FRAMES}
        fps={FPS}
        width={WIDTH}
        height={HEIGHT}
      />
    </>
  );
};
