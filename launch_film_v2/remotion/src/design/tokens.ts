// Palette — spec §8, non-negotiable.
export const C = {
  bg: '#05070D',
  ink: '#FFFFFF',
  teal: '#2EE6D6',
  coral: '#FF5E6C',
  amber: '#FFB547',
  // Gradient endpoints
  gradProductFrom: '#2EE6D6', // teal
  gradProductTo: '#FFB547',   // amber
  gradEmotionFrom: '#FF4FA3', // pink
  gradEmotionTo: '#8B5CF6',   // violet
  // Reserved: BLOCKED / REJECTED / broken seal only
  red: '#FF3B3B',
  // Scrim for text over footage/UI (near-solid dark card so overlays clear 7:1 over bright UI)
  scrim: 'rgba(5,7,13,0.92)',
} as const;

export const GRAD = {
  product: `linear-gradient(90deg, ${C.gradProductFrom}, ${C.gradProductTo})`,
  emotion: `linear-gradient(90deg, ${C.gradEmotionFrom}, ${C.gradEmotionTo})`,
} as const;

// Render config
export const FPS = 60;
export const WIDTH = 1920;
export const HEIGHT = 1080;
export const SET_FRAMES = FPS * 120; // 2:00 per set = 7200 frames

// Type scale (min sizes from spec §8) @1920×1080
export const TYPE = {
  headline: 180,   // 140–260
  headlineMax: 240,
  subhead: 84,     // 72–96
  body: 52,        // ≥48
  callout: 52,
  label: 38,       // ≥36
} as const;

export const WEIGHT = { display: 800, displayMed: 700, body: 500, bodyReg: 400 } as const;

// Fonts — bundled locally (see fonts.ts). Always include a real fallback stack.
export const FONT = {
  display: "'Space Grotesk', 'Inter', system-ui, sans-serif",
  body: "'Inter', system-ui, sans-serif",
  kannada: "'Noto Sans Kannada', 'Inter', sans-serif",
  devanagari: "'Noto Sans Devanagari', 'Inter', sans-serif",
} as const;

// Scrim helpers (text over footage/UI): dark card or gradient, 24px pad / 20px radius.
export const scrimCard: React.CSSProperties = {
  background: C.scrim,
  padding: 24,
  borderRadius: 20,
};
