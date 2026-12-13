// Render HTML scenes to webm clips with Playwright (Node). Replaces render_scenes.py,
// which needed the Python playwright package that isn't installed here.
//
//   node render_scenes.mjs              → render every scene in LIST
//   node render_scenes.mjs act3 act2_scene8  → only scenes whose filename starts with these

import { chromium } from 'playwright';
import { mkdir, readdir, rename, rm } from 'node:fs/promises';
import { resolve, dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const SCENES = resolve(HERE, '..', 'scenes');
const CLIPS = resolve(HERE, '..', 'output', 'clips');
const SIZE = { width: 1920, height: 1080 };

// (file, record_seconds) — record_seconds covers the full animation plus a hold
const LIST = [
  ['act1_scene1_cold_open.html',            5],
  ['act1_scene3_cost_cards.html',           7],
  ['act1_scene4_five_walls.html',           8],
  ['act1_scene5_what_failed.html',          8],
  ['act1_scene6_question.html',             8],
  ['act1_scene7_logo_reveal.html',          7],
  ['act2_scene1_architecture.html',         6],
  ['act2_scene2_speak_snap.html',           8],
  ['act2_scene3_scheme_discovery.html',     6],
  ['act2_scene4_documents.html',            6],
  ['act2_scene5_virtual_ca.html',           7],
  ['act2_scene6_intelligence.html',         5],
  ['act2_scene7_bank_view.html',            7],
  ['act2_scene8_bank_file_encryption.html', 13],
  ['act2_scene9_bank_ready_anatomy.html',   16],
  ['act2_scene8_numbers.html',              6],
  ['act3_scene2_gtm_ladder.html',            8],
  ['act3_scene3_viksit_bharat.html',        10],
  ['act3_scene4_india_map.html',             7],
  ['act3_scene5_translator.html',           16],
];

const args = process.argv.slice(2);
const list = args.length ? LIST.filter(([f]) => args.some(a => f.startsWith(a))) : LIST;

await mkdir(CLIPS, { recursive: true });
const browser = await chromium.launch({ headless: true });

for (const [file, secs] of list) {
  const stem = file.replace(/\.html$/, '');
  const tmp = join(CLIPS, `_tmp_${stem}`);
  await mkdir(tmp, { recursive: true });
  const ctx = await browser.newContext({ viewport: SIZE, recordVideo: { dir: tmp, size: SIZE } });
  const page = await ctx.newPage();
  try {
    await page.goto(pathToFileURL(join(SCENES, file)).href, { waitUntil: 'load', timeout: 20_000 });
    await page.waitForTimeout(secs * 1000);
  } catch (e) {
    console.error(`! ${stem}: ${e.message}`);
  }
  await page.close();
  await ctx.close();
  const f = (await readdir(tmp)).find(x => x.endsWith('.webm'));
  if (f) {
    const dst = join(CLIPS, `${stem}.webm`);
    await rm(dst, { force: true });
    await rename(join(tmp, f), dst);
    console.log(`✓ ${stem}.webm  (${secs}s)`);
  } else {
    console.error(`! no clip for ${stem}`);
  }
  await rm(tmp, { recursive: true, force: true });
}

await browser.close();
console.log(`done · ${list.length} scenes`);
