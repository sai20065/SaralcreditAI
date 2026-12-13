// Central registry of every distinct animated element (spec §12, ≥150).
// Each sequence pushes its elements here as it is authored; count_elements.py
// reads the emitted manifest/motion_elements.json.

export type MotionType =
  | 'kinetic' | 'gradient-word' | 'cursor' | 'click' | 'zoom' | 'spotlight'
  | 'callout' | 'selection' | 'transition' | 'counter' | 'stat' | 'graphic'
  | 'lower-third' | 'badge' | 'tag' | 'ambient';

export interface MotionElement {
  id: string;
  set: 1 | 2 | 3;
  scene: string;
  type: MotionType;
  startFrame: number;
  endFrame: number;
  description: string;
}

export const motionElements: MotionElement[] = [];

export const reg = (e: MotionElement): MotionElement => {
  motionElements.push(e);
  return e;
};
