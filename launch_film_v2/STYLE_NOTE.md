# Style Note — SaralcreditAI Launch Film v2

*Derived from the spec's reference table (refs videos not yet provided). To be refined once
`refs/ref1–4.mp4` are supplied and frames are extracted every 2s.*

## Film identity
**Title:** *The ₹3.5 lakh file.* Spine: every business that grows raises money on a document —
startups on a pitch deck, companies on a prospectus, small businesses from a bank, on a file
they have never been able to build. SaralcreditAI builds that file from their own books.
**Not a "translator."** Speaking Kannada/Hindi is a feature, never the identity.

## Camera & pacing language
- Hard cuts on the beat in the pain set; slow push-ins and depth in emotional moments (ref2).
- Big kinetic white words on pure black, archival-feel stock under the type (ref1).
- Product UI as a floating constellation of real screens on a dark aurora (ref4).
- A real cursor interacting with real UI, with labelled selection boxes and zoom-to-click (ref4).
- Spring physics, custom bezier easing, motion blur on fast moves. No linear motion.

## Palette (from spec §8, non-negotiable)
- Background `#05070D`; primary text `#FFFFFF` (never grey body text).
- Teal `#2EE6D6`, coral `#FF5E6C`, amber `#FFB547`.
- Product gradient word: teal → amber. Emotional gradient word: pink `#FF4FA3` → violet `#8B5CF6`.
- Red `#FF3B3B` reserved for BLOCKED / REJECTED / broken-seal only.

## Typography (bundled locally via @fontsource, wait on document.fonts.ready)
- Inter (body), Space Grotesk (display), Noto Sans Kannada, Noto Sans Devanagari.
- Min sizes @1920×1080: headlines 140–260px/700–800; sub 72–96px; body/callouts ≥48px; labels ≥36px.
- Every text layer ≥7:1 contrast; text over footage/UI always on a dark scrim or card.
- Grade footage layers only — never the text, cursor, or callouts.

## Honesty tags (always on when relevant)
- `SIMULATED` ribbon whenever filing/submission appears.
- `Illustrative story` tag bottom-left whenever Kavitha appears.
- Every on-screen statistic traces to spec §6 or a source logged in LOG.md.
