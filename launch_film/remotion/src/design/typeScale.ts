export const fonts = {
  display: "'Bricolage Grotesque', sans-serif",
  body: "'Noto Sans', sans-serif",
  kannada: "'Noto Sans Kannada', sans-serif",
  devanagari: "'Noto Sans Devanagari', sans-serif",
} as const;

export const typeScale = {
  hero: { fontSize: 96, fontWeight: 700, fontFamily: fonts.display, lineHeight: 1.0 },
  h1: { fontSize: 72, fontWeight: 700, fontFamily: fonts.display, lineHeight: 1.05 },
  h2: { fontSize: 48, fontWeight: 600, fontFamily: fonts.display, lineHeight: 1.1 },
  h3: { fontSize: 36, fontWeight: 600, fontFamily: fonts.display, lineHeight: 1.15 },
  stat: { fontSize: 120, fontWeight: 700, fontFamily: fonts.display, lineHeight: 1.0 },
  body: { fontSize: 24, fontWeight: 400, fontFamily: fonts.body, lineHeight: 1.5 },
  caption: { fontSize: 18, fontWeight: 500, fontFamily: fonts.body, lineHeight: 1.4 },
  label: { fontSize: 14, fontWeight: 600, fontFamily: fonts.body, letterSpacing: '0.08em', textTransform: 'uppercase' as const },
} as const;
