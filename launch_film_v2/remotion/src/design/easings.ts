import { Easing } from 'remotion';

// Custom bezier easings — no linear motion anywhere (spec §4 / Phase 4).
export const outExpo = Easing.bezier(0.16, 1, 0.3, 1);
export const inExpo = Easing.bezier(0.7, 0, 0.84, 0);
export const inOutExpo = Easing.bezier(0.87, 0, 0.13, 1);
export const outBack = Easing.bezier(0.34, 1.56, 0.64, 1);
export const outCirc = Easing.bezier(0, 0.55, 0.45, 1);
export const inOutCubic = Easing.bezier(0.65, 0, 0.35, 1);

export const SPRING_SNAP = { damping: 12, stiffness: 220, mass: 0.8 };
export const SPRING_SOFT = { damping: 18, stiffness: 110, mass: 1 };
export const SPRING_HEAVY = { damping: 14, stiffness: 90, mass: 1.4 };
