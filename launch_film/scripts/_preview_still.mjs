import { chromium } from 'playwright';
import { resolve, dirname } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const scenes = [
  ['act2_scene8_bank_file_encryption.html', 10500, 'enc'],
  ['act2_scene9_bank_ready_anatomy.html',   14200, 'brp'],
  ['act3_scene2_gtm_ladder.html',            6600, 'gtm'],
  ['act3_scene3_viksit_bharat.html',         8300, 'vb'],
];

const browser = await chromium.launch({ headless: true });
for (const [file, waitMs, tag] of scenes) {
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await page.goto(pathToFileURL(resolve(HERE, '..', 'scenes', file)).href, { waitUntil: 'load' });
  await page.waitForTimeout(waitMs);
  await page.screenshot({ path: resolve(HERE, '..', 'output', 'stills', `preview_${tag}.png`), type: 'png' });
  console.log(`✓ ${tag}`);
  await page.close();
}
await browser.close();
