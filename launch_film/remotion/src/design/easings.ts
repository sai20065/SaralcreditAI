import { Easing } from 'remotion';

export const easeOutExpo = Easing.bezier(0.16, 1, 0.3, 1);
export const easeInExpo = Easing.bezier(0.7, 0, 0.84, 0);
export const easeInOutExpo = Easing.bezier(0.87, 0, 0.13, 1);
export const easeOutBack = Easing.bezier(0.34, 1.56, 0.64, 1);
export const easeOutCirc = Easing.bezier(0, 0.55, 0.45, 1);
export const easeInCirc = Easing.bezier(0.55, 0, 1, 0.45);
export const snapIn = Easing.bezier(0.68, -0.6, 0.32, 1.6);
