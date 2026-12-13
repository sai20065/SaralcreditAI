// Render every consequence card from consequence_cards.json.
//
//   node render_cards.mjs            → stills for all cards (fast review)
//   node render_cards.mjs --clips    → also record each as a ~3s webm overlay clip
//
// Cards composite over footage in Remotion, so the page background is transparent and
// the card paints its own scrim. Stills are captured at the animation's held moment (1.4s).

import { chromium } from 'playwright';
import { readFile, mkdir, readdir, rename, rm } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const SCENES = resolve(HERE, '..', 'scenes');
const STILLS = resolve(HERE, '..', 'output', 'stills', 'cards');
const CLIPS = resolve(HERE, '..', 'output', 'clips', 'cards');
const SIZE = { width: 1920, height: 1080 };
const HOLD_MS = 1400;        // the moment every element is on screen
const CLIP_MS = 3200;        // full in → hold → out

const wantClips = process.argv.includes('--clips');
const cards = JSON.parse(await readFile(join(SCENES, 'consequence_cards.json'), 'utf8'));

const urlFor = (c) => {
  const u = new URL(pathToFileURL(join(SCENES, 'consequence_card.html')));
  u.searchParams.set('motif', c.motif);
  u.searchParams.set('value', c.value);
  u.searchParams.set('label', c.label);
  u.searchParams.set('sub', c.sub ?? '');
  u.searchParams.set('vb', String(c.vb ?? 0));
  return u.href;
};

await mkdir(STILLS, { recursive: true });
const browser = await chromium.launch({ headless: true });

for (const c of cards) {
  const page = await browser.newPage({ viewport: SIZE });
  await page.goto(urlFor(c), { waitUntil: 'load' });
  await page.waitForTimeout(HOLD_MS);
  await page.screenshot({ path: join(STILLS, `${c.id}.png`), type: 'png', omitBackground: true });
  await page.close();
  console.log(`✓ still ${c.id}  [${c.tc}] ${c.motif}`);
}

if (wantClips) {
  await mkdir(CLIPS, { recursive: true });
  for (const c of cards) {
    const tmp = join(CLIPS, `_tmp_${c.id}`);
    await mkdir(tmp, { recursive: true });
    const ctx = await browser.newContext({ viewport: SIZE, recordVideo: { dir: tmp, size: SIZE } });
    const page = await ctx.newPage();
    await page.goto(urlFor(c), { waitUntil: 'load' });
    await page.waitForTimeout(CLIP_MS);
    await page.close();
    await ctx.close();
    const f = (await readdir(tmp)).find(x => x.endsWith('.webm'));
    if (f) {
      const dst = join(CLIPS, `${c.id}.webm`);
      await rm(dst, { force: true });
      await rename(join(tmp, f), dst);
      console.log(`✓ clip  ${c.id}.webm`);
    }
    await rm(tmp, { recursive: true, force: true });
  }
}

await browser.close();
console.log(`done · ${cards.length} cards`);
