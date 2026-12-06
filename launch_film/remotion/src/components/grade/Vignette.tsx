import React from 'react';
import { AbsoluteFill } from 'remotion';

export interface VignetteProps {
  /** 0-1: edge darkness. */
  intensity?: number;
  /** % radius at which darkening begins (0 = from centre). */
  innerStop?: number;
}

export const Vignette: React.FC<VignetteProps> = ({ intensity = 0.4, innerStop = 45 }) => {
  const a = Math.max(0, Math.min(1, intensity));
  return (
    <AbsoluteFill
      style={{
        pointerEvents: 'none',
        background: `radial-gradient(ellipse 80% 80% at 50% 50%, rgba(0,0,0,0) ${innerStop}%, rgba(0,0,0,${a * 0.45}) 75%, rgba(0,0,0,${a}) 100%)`,
      }}
    />
  );
};
