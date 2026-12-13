// Playwright-driven captures of every SaralcreditAI feature for the launch film.
//
// One .webm per scene into ../assets/recordings/. Each scene is its own browser context
// so recordings don't bleed. Actions are deterministic so Remotion overlays stay in sync.
//
// Run:  node record_app.mjs                 (all scenes)
//       node record_app.mjs s04 s10          (just these; prefix match ok)
// Needs: gateway up at http://127.0.0.1:8088, playwright installed locally.

import { chromium } from 'playwright';
import { mkdir, readdir, rename, rm } from 'node:fs/promises';
import { join, resolve, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = resolve(HERE, '..', 'assets', 'recordings');
const APP = process.env.APP_URL || 'http://127.0.0.1:8088/ui2/';
const SIZE = { width: 1920, height: 1080 };
const DEMO_BIZ = 'Kavitha Tailoring';          // memory rule: never "Lakshmi"
const DEMO_GST = '29ABCDE1234F1Z5';

const wait = (ms) => new Promise(r => setTimeout(r, ms));

// -------------------------- common helpers ----------------------------------

const setupOpen = (page) => page.evaluate(() => {
  const el = document.querySelector('#setup');
  if (!el) return false;
  const cs = getComputedStyle(el);
  return cs.display !== 'none' && cs.visibility !== 'hidden' && el.classList.contains('on');
});

async function dismissSetup(page) {
  // The modal is opened by app.js AFTER first paint, so polling once races it.
  // Wait for it to appear (it may never, if a business is already stored), fill, save,
  // then wait for it to actually close before any scene action runs.
  try {
    await page.waitForFunction(() => {
      const el = document.querySelector('#setup');
      return !!el && el.classList.contains('on');
    }, null, { timeout: 6000 });
  } catch {
    return;                                   // no setup modal this run — nothing to do
  }
  await page.fill('#bName', DEMO_BIZ);
  const gst = await page.$('#bGst');
  if (gst) await gst.fill(DEMO_GST);
  await page.click('#setupSave');
  await page.waitForFunction(() => {
    const el = document.querySelector('#setup');
    return !el || !el.classList.contains('on');
  }, null, { timeout: 6000 }).catch(() => {});
  await wait(1200);
  // belt and braces: if anything re-opened it, force it shut so it never shows on camera
  if (await setupOpen(page)) {
    await page.evaluate(() => document.querySelector('#setup')?.classList.remove('on'));
    await wait(400);
  }
}

async function closeAnyDialog(page) {
  await page.evaluate(() => {
    document.querySelectorAll('.scrim.on').forEach(d => d.classList.remove('on'));
  });
  await wait(300);
}

async function switchLang(page, lang) {
  await page.click(`[data-l="${lang}"]`);
  await wait(900);
}

async function openSide(page, which = 'books') {
  // the app toggles class "open" on #side (app.js setSide)
  const isOpen = () => page.evaluate(() => !!document.querySelector('#side')?.classList.contains('open'));
  if (!(await isOpen())) {
    await page.click('#sideBtn');
    await page.waitForFunction(() => !!document.querySelector('#side')?.classList.contains('open'),
                               null, { timeout: 5000 }).catch(() => {});
    await wait(500);
  }
  await page.click(`[data-p="${which}"]`, { timeout: 5000 }).catch(() => {});
  await wait(900);
}

async function sendMessage(page, text, holdAfter = 7000) {
  await page.click('#msg');
  await page.fill('#msg', text);
  await wait(900);
  await page.click('#send');
  await wait(holdAfter);
  await page.evaluate(() => {
    document.querySelector('#col')?.lastElementChild?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });
  await wait(1800);
}

async function clickIfExists(page, sel, holdAfter = 800) {
  const el = await page.$(sel);
  if (el) { await el.click({ timeout: 2000 }).catch(() => {}); await wait(holdAfter); return true; }
  return false;
}

// -------------------------- scenes ------------------------------------------

const SCENES = {
  s00_onboarding: async (page) => {
    // setup modal already dismissed by dismissSetup; show the business chip + a brief look
    await openSide(page, 'books'); await wait(2500);
    await openSide(page, 'ready'); await wait(2500);
  },

  s01_ui_tour: async (page) => {
    for (const r of ['chat', 'close', 'insights', 'intel', 'chat']) {
      await page.click(`[data-route="${r}"]`); await wait(1600);
    }
    await switchLang(page, 'kn'); await switchLang(page, 'hi'); await switchLang(page, 'en');
    await clickIfExists(page, '#themeBtn', 1600);
    await clickIfExists(page, '#themeBtn', 1200);           // back to original
  },

  s02_side_panel: async (page) => {
    for (const p of ['books', 'plan', 'ready', 'files', 'trace']) {
      await openSide(page, p); await wait(2200);
    }
  },

  s03_voice_bill: async (page) => {
    await switchLang(page, 'kn');
    // Show the voice orb state animations (idle → speaking → listening) via state attribute
    await page.evaluate(() => {
      const orb = document.querySelector('#orb');
      if (orb) orb.setAttribute('data-s', 'listening');
    });
    await wait(1500);
    await page.evaluate(() => document.querySelector('#orb')?.setAttribute('data-s', 'idle'));
    await sendMessage(page, 'ಇದು ನನ್ನ ಈ ತಿಂಗಳ ಬಿಲ್, ದಾಖಲಿಸಿ.', 6000);
    await openSide(page, 'books'); await wait(3000);
  },

  s04_scheme_mudra: async (page) => {
    await switchLang(page, 'en');
    await sendMessage(page, 'Am I eligible for MUDRA Kishor as a tailoring micro-enterprise?', 10000);
    await wait(2500);
  },

  s05_scheme_pmegp: async (page) => {
    await switchLang(page, 'en');
    await sendMessage(page, 'What is the PMEGP subsidy for a new manufacturing unit in rural Karnataka?', 10000);
    await wait(2500);
  },

  s06_scheme_cgtmse: async (page) => {
    await switchLang(page, 'en');
    await sendMessage(page, 'Can I get a collateral-free loan under CGTMSE? What is the guarantee cover?', 10000);
    await wait(2500);
  },

  s07_scheme_vishwakarma: async (page) => {
    await switchLang(page, 'hi');
    await sendMessage(page, 'मैं एक पारंपरिक कारीगर हूं, PM विश्वकर्मा योजना में क्या मिलता है?', 10000);
    await wait(2500);
  },

  s08_scheme_standup: async (page) => {
    await switchLang(page, 'en');
    await sendMessage(page, 'Does Stand-Up India give loans to women entrepreneurs? What is the amount range?', 10000);
    await wait(2500);
  },

  s09_scheme_svanidhi: async (page) => {
    await switchLang(page, 'hi');
    await sendMessage(page, 'PM SVANidhi योजना में स्ट्रीट वेंडर को कितना लोन मिलता है?', 10000);
    await wait(2500);
  },

  s10_fit_checker: async (page) => {
    await switchLang(page, 'en');
    await clickIfExists(page, '#fitBtn', 2500) || await page.evaluate(() => window.openFit && window.openFit());
    await wait(2500);
    // fill a couple of fields if present
    await page.evaluate(() => {
      document.querySelectorAll('#fitForm select').forEach((s, i) => {
        if (i < 3 && s.options.length > 1) s.value = s.options[Math.min(1, s.options.length - 1)].value;
        s.dispatchEvent(new Event('change', { bubbles: true }));
      });
    });
    await wait(2500);
    await clickIfExists(page, '#fitForm button[type="submit"], #fitForm .primary', 6000);
    await wait(2500);
  },

  s11_dpr: async (page) => {
    await switchLang(page, 'en');
    await clickIfExists(page, '#dprBtn', 2200);
    await page.evaluate(() => {
      const scheme = document.querySelector('#dScheme');
      if (scheme && scheme.options.length > 1) { scheme.value = scheme.options[1].value; scheme.dispatchEvent(new Event('change', { bubbles: true })); }
      const amt = document.querySelector('#dAmt'); if (amt) amt.value = '500000';
      const purpose = document.querySelector('#dPurpose'); if (purpose) purpose.value = 'Two sewing machines and three months of working capital';
    });
    await wait(2200);
  },

  s12_loan_app: async (page) => {
    await switchLang(page, 'en');
    await clickIfExists(page, '#appBtn', 2200);
    await page.evaluate(() => {
      const amt = document.querySelector('#aAmt'); if (amt) amt.value = '500000';
      const bank = document.querySelector('#aBank'); if (bank && bank.options.length > 1) bank.value = bank.options[1].value;
    });
    await wait(2500);
  },

  s13_pdf_picker: async (page) => {
    await switchLang(page, 'en');
    await clickIfExists(page, '#genPick', 2200);
    // cycle through every kind in the picker so each form reveals itself briefly
    const kinds = await page.evaluate(() => {
      const sel = document.querySelector('#gdKind');
      return sel ? [...sel.options].map(o => o.value).filter(Boolean) : [];
    });
    for (const k of kinds) {
      await page.evaluate((v) => {
        const sel = document.querySelector('#gdKind');
        if (!sel) return;
        sel.value = v;
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }, k);
      await wait(1400);
    }
    await wait(1500);
  },

  s14_close_month: async (page) => {
    await page.click('[data-route="close"]'); await wait(2500);
    await page.evaluate(() => document.querySelector('#v-close .workspace')?.scrollTo({ top: 0 }));
    await wait(1500);
    // scroll down through the five steps
    for (const y of [220, 460, 720, 960, 1180]) {
      await page.evaluate((yy) => document.querySelector('#v-close .workspace')?.scrollTo({ top: yy, behavior: 'smooth' }), y);
      await wait(2000);
    }
  },

  s15_insights: async (page) => {
    await page.click('[data-route="insights"]'); await wait(2500);
    for (const y of [0, 260, 520, 780]) {
      await page.evaluate((yy) => document.querySelector('#v-ins .workspace')?.scrollTo({ top: yy, behavior: 'smooth' }), y);
      await wait(1800);
    }
  },

  s16_intelligence: async (page) => {
    await page.click('[data-route="intel"]'); await wait(2500);
    for (const y of [0, 280, 560, 840, 1120]) {
      await page.evaluate((yy) => document.querySelector('#v-intel .workspace')?.scrollTo({ top: yy, behavior: 'smooth' }), y);
      await wait(2000);
    }
  },

  s17_files_trace: async (page) => {
    // the "bank verifies" surrogate — the Files tab lists sealed docs with hash/QR cues,
    // the Trace tab shows the AI reasoning each claim rests on
    await openSide(page, 'files'); await wait(3000);
    await openSide(page, 'trace'); await wait(3500);
    await openSide(page, 'ready'); await wait(3000);
  },

  s18_trilingual: async (page) => {
    // same question, three languages, back-to-back
    await switchLang(page, 'kn');
    await sendMessage(page, 'MUDRA ಶಿಶು ಯೋಜನೆ ಬಗ್ಗೆ ಹೇಳಿ.', 8000);
    await switchLang(page, 'hi');
    await sendMessage(page, 'MUDRA शिशु योजना के बारे में बताइए.', 8000);
    await switchLang(page, 'en');
    await sendMessage(page, 'Tell me about the MUDRA Shishu scheme.', 8000);
  },
};

// -------------------------- runner ------------------------------------------

async function runOne(name, scene) {
  const dir = join(OUT, `_tmp_${name}`);
  await mkdir(dir, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext({
    viewport: SIZE,
    recordVideo: { dir, size: SIZE },
    deviceScaleFactor: 1,
    reducedMotion: 'no-preference',
  });
  const page = await ctx.newPage();
  try {
    await page.goto(APP, { waitUntil: 'networkidle', timeout: 45_000 });
    await wait(1800);
    await page.evaluate(() => document.querySelector('#pubbar')?.setAttribute('hidden', ''));
    await dismissSetup(page);
    await closeAnyDialog(page);
    await scene(page);
    await wait(1200);
  } finally {
    await page.close();
    await ctx.close();
    await browser.close();
  }
  const files = (await readdir(dir)).filter(f => f.endsWith('.webm'));
  if (!files.length) throw new Error(`no recording for ${name}`);
  const src = join(dir, files[0]);
  const dst = join(OUT, `${name}.webm`);
  await rm(dst, { force: true });
  await rename(src, dst);
  await rm(dir, { recursive: true, force: true });
  console.log(`✓ ${name}.webm`);
}

const requested = process.argv.slice(2);
const matches = (n) => {
  if (SCENES[n]) return [n];
  return Object.keys(SCENES).filter(k => k.startsWith(n));
};
const names = requested.length ? [...new Set(requested.flatMap(matches))] : Object.keys(SCENES);
for (const n of names) {
  console.log(`→ recording ${n}…`);
  try { await runOne(n, SCENES[n]); }
  catch (e) { console.error(`! ${n} failed:`, e.message); }
}
console.log('done.');
