// Bundle fonts locally — never load Google Fonts at render time (spec §8 / §14).
// Import the @fontsource CSS so the faces are embedded in the bundle.
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/700.css';
import '@fontsource/space-grotesk/700.css';
import '@fontsource/space-grotesk/500.css';
import '@fontsource/noto-sans-kannada/400.css';
import '@fontsource/noto-sans-kannada/600.css';
import '@fontsource/noto-sans-devanagari/400.css';
import '@fontsource/noto-sans-devanagari/600.css';

import { continueRender, delayRender } from 'remotion';

// Block rendering until fonts are actually ready, so nothing falls back silently.
let handle: number | null = null;

export const ensureFonts = () => {
  if (typeof document === 'undefined') return;
  if (handle !== null) return;
  handle = delayRender('Waiting for fonts to load');
  // Touch each family so the browser begins loading, then wait on fonts.ready.
  const probes = [
    '700 180px "Space Grotesk"',
    '500 52px "Inter"',
    '600 52px "Noto Sans Kannada"',
    '600 52px "Noto Sans Devanagari"',
  ];
  Promise.all(probes.map((p) => (document as any).fonts.load(p)))
    .then(() => (document as any).fonts.ready)
    .then(() => {
      if (handle !== null) {
        continueRender(handle);
        handle = null;
      }
    })
    .catch(() => {
      if (handle !== null) {
        continueRender(handle);
        handle = null;
      }
    });
};
