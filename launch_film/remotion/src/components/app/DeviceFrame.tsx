import React from 'react';
import { AbsoluteFill } from 'remotion';
import { C } from '../../design/tokens';

export interface DeviceFrameProps {
  children: React.ReactNode;
  scale?: number;
  /** Inner screen size in px (content is laid out at this size, then scaled). */
  screenWidth?: number;
  screenHeight?: number;
  /** Centre the frame in the composition. Set false to position it yourself. */
  centered?: boolean;
}

const BEZEL = 22;
const BASE_H = 26;

export const DeviceFrame: React.FC<DeviceFrameProps> = ({
  children,
  scale = 1,
  screenWidth = 1280,
  screenHeight = 720,
  centered = true,
}) => {
  const lidW = screenWidth + BEZEL * 2;
  const lidH = screenHeight + BEZEL * 2;
  const baseW = lidW + 120;

  const device = (
    <div
      style={{
        width: baseW,
        transform: `scale(${scale})`,
        transformOrigin: '50% 50%',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        filter: `drop-shadow(0 40px 60px rgba(0,0,0,0.55))`,
      }}
    >
      {/* Lid / bezel */}
      <div
        style={{
          width: lidW,
          height: lidH,
          backgroundColor: '#05090B',
          borderRadius: 22,
          borderBottomLeftRadius: 8,
          borderBottomRightRadius: 8,
          border: `2px solid ${C.line}`,
          padding: BEZEL,
          boxSizing: 'border-box',
          position: 'relative',
        }}
      >
        {/* Camera dot */}
        <div
          style={{
            position: 'absolute',
            top: BEZEL / 2 - 3,
            left: '50%',
            width: 6,
            height: 6,
            borderRadius: '50%',
            backgroundColor: '#1B2A30',
            transform: 'translateX(-50%)',
          }}
        />
        <div
          style={{
            position: 'relative',
            width: screenWidth,
            height: screenHeight,
            overflow: 'hidden',
            borderRadius: 6,
            backgroundColor: C.paper,
          }}
        >
          <AbsoluteFill>{children}</AbsoluteFill>
        </div>
      </div>

      {/* Keyboard base */}
      <div
        style={{
          width: baseW,
          height: BASE_H,
          background: `linear-gradient(180deg, #1A2A31 0%, #0B1519 100%)`,
          borderBottomLeftRadius: 28,
          borderBottomRightRadius: 28,
          borderTopLeftRadius: 4,
          borderTopRightRadius: 4,
          borderTop: `2px solid ${C.line}`,
          position: 'relative',
          boxSizing: 'border-box',
        }}
      >
        {/* Trackpad notch */}
        <div
          style={{
            position: 'absolute',
            top: 0,
            left: '50%',
            width: 180,
            height: 8,
            transform: 'translateX(-50%)',
            backgroundColor: '#05090B',
            borderBottomLeftRadius: 10,
            borderBottomRightRadius: 10,
          }}
        />
      </div>
    </div>
  );

  if (!centered) return device;

  return <AbsoluteFill style={{ justifyContent: 'center', alignItems: 'center' }}>{device}</AbsoluteFill>;
};
