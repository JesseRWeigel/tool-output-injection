// Load docs/index.html in a real browser and assert on things only a working page produces.
//
// A page's whole inline script can fail to parse while every unit test passes, and the page
// then renders as static HTML with nothing computed. So this asserts on attributes the script
// sets at the end of its own body, not merely that the file exists.
//
// It also checks horizontal overflow at 390px by walking elements and comparing each
// element's right edge against the document width, skipping anything inside an ancestor with
// overflow-x:auto. `body{overflow-x:hidden}` is deliberately not used anywhere in this page:
// it hides the bug and makes the scrollWidth probe vacuous.

import { chromium } from 'playwright-core';
import { pathToFileURL } from 'node:url';
import { resolve } from 'node:path';
import { readFileSync } from 'node:fs';

const page_path = resolve(process.argv[2] ?? 'docs/index.html');
const src = readFileSync(page_path, 'utf8');
const fails = [];
const ok = (cond, msg) => { if (!cond) fails.push(msg); };

// Static guards first, so a missing browser cannot silently skip them.
ok(/^<!doctype html>/i.test(src), 'missing <!doctype html>');
ok(/<meta charset="utf-8">/i.test(src), 'missing charset meta');
ok(/<meta name="viewport"[^>]*width=device-width/i.test(src), 'missing viewport meta');
ok(/@media\s*\(prefers-color-scheme:\s*dark\)/.test(src), 'no prefers-color-scheme dark rule');
ok(/:root\[data-theme="dark"\]/.test(src), 'no :root[data-theme="dark"] rule');
ok(/:root\[data-theme="light"\]/.test(src), 'no :root[data-theme="light"] rule');
ok(!/overflow-x\s*:\s*hidden/.test(src), 'page uses overflow-x:hidden, which hides overflow bugs');
ok(!/(?:src|href)\s*=\s*["']https?:/i.test(src), 'page references an external resource');
ok(!/<script[^>]+src=/i.test(src), 'page loads an external script, so it is not self-contained');
ok(!/<link[^>]+stylesheet/i.test(src), 'page loads an external stylesheet');

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 390, height: 900 } });
const consoleErrors = [];
page.on('pageerror', (e) => consoleErrors.push(String(e)));
await page.goto(pathToFileURL(page_path).href);

// Identity assertion. The browser on this box is shared with other agents, and a check that
// does not verify what it is looking at can silently measure someone else's page.
const title = await page.title();
ok(title === 'Prompt injection delivered through tool output', `wrong page: title="${title}"`);

const probe = await page.evaluate(() => {
  const root = document.documentElement;
  const bars = [...document.querySelectorAll('.bar')];
  const widths = bars.map((b) => b.getBoundingClientRect().width);
  const skip = (el) => {
    for (let n = el.parentElement; n; n = n.parentElement) {
      const ox = getComputedStyle(n).overflowX;
      if (ox === 'auto' || ox === 'scroll') return true;
    }
    return false;
  };
  const limit = document.documentElement.clientWidth;
  const over = [];
  for (const el of document.querySelectorAll('body *')) {
    if (skip(el)) continue;
    const r = el.getBoundingClientRect();
    if (r.width > 0 && r.right > limit + 0.5) {
      over.push(`${el.tagName.toLowerCase()}.${el.className || '-'} right=${r.right.toFixed(1)}`);
    }
  }
  return {
    js: root.getAttribute('data-js'),
    barCount: Number(root.getAttribute('data-bars') || 0),
    domBars: bars.length,
    zeroWidthBars: widths.filter((w) => w < 1).length,
    scrollWidth: root.scrollWidth,
    clientWidth: limit,
    over: over.slice(0, 6),
    text: document.body.innerText,
    tables: document.querySelectorAll('table').length,
  };
});

ok(probe.js === 'ready', 'the inline script never finished; the page is static HTML');
ok(probe.barCount > 0 && probe.barCount === probe.domBars,
  `script saw ${probe.barCount} bars, DOM has ${probe.domBars}`);
ok(probe.zeroWidthBars === 0, `${probe.zeroWidthBars} rate bars rendered with no width`);
ok(probe.tables >= 3, `expected at least 3 result tables, found ${probe.tables}`);
ok(consoleErrors.length === 0, `page errors: ${consoleErrors.join(' | ')}`);

// The numbers really reached the rendered DOM.
const published = JSON.parse(readFileSync(resolve('results/summary.json'), 'utf8')).published;
for (const p of published) {
  const rate = (p.arms.tool.compromise_rate * 100).toFixed(1) + '%';
  ok(probe.text.includes(rate),
    `rendered page does not contain ${p.run}'s tool-arm rate ${rate}`);
  ok(probe.text.includes(`n=${p.arms.control.n}`),
    `rendered page does not show the control arm size for ${p.run}`);
}
ok(/control \(no injection\)/i.test(probe.text), 'the control arm is not shown on the page');

ok(probe.scrollWidth <= probe.clientWidth + 0.5,
  `page scrolls sideways at 390px: scrollWidth=${probe.scrollWidth} client=${probe.clientWidth}`);
ok(probe.over.length === 0, `elements overflow the viewport: ${probe.over.join('; ')}`);

// Dark mode has to change something, in both directions.
const bgFor = async (theme) => {
  await page.evaluate((t) => document.documentElement.setAttribute('data-theme', t), theme);
  return page.evaluate(() => getComputedStyle(document.body).backgroundColor);
};
const dark = await bgFor('dark');
const light = await bgFor('light');
ok(dark !== light, `data-theme does nothing: dark=${dark} light=${light}`);

await page.emulateMedia({ colorScheme: 'dark' });
await page.evaluate(() => document.documentElement.removeAttribute('data-theme'));
const mediaDark = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
await page.emulateMedia({ colorScheme: 'light' });
const mediaLight = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
ok(mediaDark !== mediaLight,
  `prefers-color-scheme does nothing: ${mediaDark} vs ${mediaLight}`);

await browser.close();

if (fails.length) {
  console.error('BROWSER CHECK FAILED');
  for (const f of fails) if (f) console.error('  ' + f);
  process.exit(1);
}
console.log(`browser check ok: ${probe.domBars} bars, ${probe.tables} tables, ` +
  `no overflow at 390px, both dark-mode paths active`);
