import React from 'react';
import { interpolate, useCurrentFrame } from 'remotion';
import { C } from '../../design/tokens';
import { easeOutExpo } from '../../design/easings';
import { typeScale } from '../../design/typeScale';

export interface CounterUpProps {
  from?: number;
  to: number;
  /** e.g. '₹' */
  prefix?: string;
  /** e.g. ' Cr', '%', '+' */
  suffix?: string;
  /** When true (default) uses the Indian digit grouping: 12,34,567. */
  format?: boolean;
  decimals?: number;
  durationInFrames?: number;
  delay?: number;
  color?: string;
  style?: React.CSSProperties;
}

export const CounterUp: React.FC<CounterUpProps> = ({
  from = 0,
  to,
  prefix = '',
  suffix = '',
  format = true,
  decimals = 0,
  durationInFrames = 60,
  delay = 0,
  color = C.ink,
  style = typeScale.stat,
}) => {
  const frame = useCurrentFrame();
  const value = interpolate(frame - delay, [0, durationInFrames], [from, to], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
    easing: easeOutExpo,
  });

  const factor = Math.pow(10, decimals);
  const rounded = Math.round(value * factor) / factor;
  const text = format
    ? rounded.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
    : rounded.toFixed(decimals);

  return (
    <span
      style={{
        ...style,
        color,
        fontVariantNumeric: 'tabular-nums',
        display: 'inline-block',
      }}
    >
      {prefix}
      {text}
      {suffix}
    </span>
  );
};
