import React from 'react';
import { AbsoluteFill, staticFile, Video } from 'remotion';
import { DeviceFrame } from './DeviceFrame';

export interface AppRecordingProps {
  /** Path relative to /public, e.g. 'recordings/demo.mp4'. */
  src: string;
  /** Frame of the source video to start from (frames at the composition fps). */
  startFrom?: number;
  /** Frame of the source video to stop at. */
  endAt?: number;
  volume?: number;
  playbackRate?: number;
  scale?: number;
  /** Render without the laptop frame (full-bleed). */
  bare?: boolean;
  screenWidth?: number;
  screenHeight?: number;
}

export const AppRecording: React.FC<AppRecordingProps> = ({
  src,
  startFrom,
  endAt,
  volume = 0,
  playbackRate = 1,
  scale = 1,
  bare = false,
  screenWidth = 1280,
  screenHeight = 720,
}) => {
  const video = (
    <Video
      src={staticFile(src)}
      trimBefore={startFrom}
      trimAfter={endAt}
      volume={volume}
      playbackRate={playbackRate}
      style={{ width: '100%', height: '100%', objectFit: 'cover' }}
    />
  );

  if (bare) {
    return <AbsoluteFill>{video}</AbsoluteFill>;
  }

  return (
    <DeviceFrame scale={scale} screenWidth={screenWidth} screenHeight={screenHeight}>
      {video}
    </DeviceFrame>
  );
};
