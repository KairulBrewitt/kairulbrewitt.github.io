/**
 * Drives the real TabiPlanner web build in headless Chromium.
 *
 * Same rules as TabiPlanner's own scripts/make-screenshots.mjs, because they
 * were learned the hard way there:
 *  - click by the words on a control, never by a coordinate;
 *  - nothing is added to the app or its bundle;
 *  - the welcome card is dismissed, the intro is marked seen.
 *
 * One deliberate difference: the sample trip is moved from 23 Sep 2026 to
 * 31 Mar 2027 (cherry blossom season) and the browser clock is pinned to
 * 18 Mar 2027, so every reel shows a trip people are planning right now with
 * "13 days to go" on it. 189 days is exactly 27 weeks, so every weekday label
 * in the sample stays true.
 */
import { createServer } from 'node:http'
import { readFileSync, existsSync, statSync } from 'node:fs'
import { join, extname } from 'node:path'
import { execSync } from 'node:child_process'
import { launch } from '../lib/browser.mjs'

export const SHIFT_DAYS = 189
export const FAKE_NOW = '2027-03-18T09:00:00'

const TYPES = {
  '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.woff2': 'font/woff2', '.woff': 'font/woff', '.json': 'application/json',
  '.wasm': 'application/wasm', '.mp3': 'audio/mpeg', '.ttf': 'font/ttf', '.webp': 'image/webp',
}

export function findAppDir() {
  const candidates = [
    process.env.TABIPLANNER_DIR,
    join(process.cwd(), '..', 'tabiplanner'),
    join(process.cwd(), '..', '..', 'tabiplanner'),
    join(process.cwd(), '..', 'TabiPlanner'),
    '/home/user/tabiplanner',
  ].filter(Boolean)
  for (const c of candidates) if (existsSync(join(c, 'package.json'))) return c
  throw new Error('TabiPlanner checkout not found. Set TABIPLANNER_DIR to the app repository.')
}

export function ensureBuilt(appDir) {
  const dist = join(appDir, 'dist')
  if (!existsSync(join(dist, 'index.html')) || process.env.REBUILD) {
    if (!existsSync(join(appDir, 'node_modules'))) execSync('npm ci --no-audit --no-fund', { cwd: appDir, stdio: 'inherit' })
    // vite only: the reels need the screens, not the type check.
    execSync('npx vite build', { cwd: appDir, stdio: 'inherit' })
  }
  return dist
}

export function serve(dist, port = 5288) {
  const srv = createServer((q, s) => {
    let p = join(dist, decodeURIComponent(q.url.split('?')[0]))
    if (!existsSync(p) || statSync(p).isDirectory()) p = join(dist, 'index.html')
    s.writeHead(200, { 'content-type': TYPES[extname(p)] || 'application/octet-stream' })
    s.end(readFileSync(p))
  })
  return new Promise((res) => srv.listen(port, '127.0.0.1', () => res(srv)))
}

/** Page-side helpers, installed after every navigation. */
const HELPERS = `
window.__t = {
  vis(el) { const r = el.getBoundingClientRect(); return r.width > 2 && r.height > 2 },
  click(text, sel) {
    const want = text.toLowerCase()
    const els = [...document.querySelectorAll(sel || 'button,[role="button"],a,label,li,summary')]
      .filter(window.__t.vis)
      .filter((e) => e.textContent.toLowerCase().includes(want) || (e.getAttribute('aria-label') || '').toLowerCase() === want)
    if (!els.length) throw new Error('nothing reads "' + text + '"')
    els.sort((a, b) => a.textContent.trim().length - b.textContent.trim().length)
    els[0].click()
    return els[0].textContent.trim().slice(0, 70)
  },
  paste(sel, text) {
    const el = [...document.querySelectorAll(sel)].filter(window.__t.vis).pop()
    if (!el) throw new Error('no visible ' + sel)
    el.focus()
    const dt = new DataTransfer()
    dt.setData('text/plain', text)
    el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true }))
    return true
  },
  async idb(fn) {
    const db = await new Promise((res, rej) => { const r = indexedDB.open('keyval-store'); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error) })
    const get = (k) => new Promise((res, rej) => { const q = db.transaction('keyval', 'readonly').objectStore('keyval').get(k); q.onsuccess = () => res(q.result); q.onerror = () => rej(q.error) })
    const put = (k, v) => new Promise((res, rej) => { const q = db.transaction('keyval', 'readwrite').objectStore('keyval').put(v, k); q.onsuccess = () => res(); q.onerror = () => rej(q.error) })
    return fn(get, put)
  },
  controls() {
    return [...document.querySelectorAll('button,[role=button],[aria-label],a,summary,input,textarea,select')]
      .filter(window.__t.vis)
      .map((e) => e.tagName.toLowerCase() + ':' + (e.getAttribute('aria-label') || e.getAttribute('placeholder') || e.textContent.trim()).slice(0, 48))
  },
}
`

function shiftIso(iso, days) {
  const d = new Date(iso + 'T00:00:00Z')
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

export async function openApp({ width = 412, height = 915, scale = 2.6214, port = 5288, appDir } = {}) {
  appDir = appDir || findAppDir()
  const dist = ensureBuilt(appDir)
  const srv = await serve(dist, port)
  const browser = await launch()
  const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: scale, isMobile: width < 900, hasTouch: true })
  const page = await ctx.newPage()
  await page.clock.setFixedTime(new Date(FAKE_NOW))
  const url = `http://127.0.0.1:${port}/`

  const load = async () => {
    await page.goto(url)
    await page.waitForTimeout(1800)
    await page.evaluate(HELPERS)
    await page.evaluate(`document.querySelector('[aria-label="Close this card"]')?.click(); 1`)
    await page.waitForTimeout(300)
  }

  // First run: get past the intro so the sample trip is written to IndexedDB.
  await page.goto(url)
  await page.waitForTimeout(1800)
  await page.evaluate(HELPERS)
  await page.evaluate(`window.__t.click('Skip')`).catch(() => {})
  await page.waitForTimeout(1500)

  // Move the trip into cherry blossom season and turn the category wash on.
  await page.evaluate(`window.__t.idb(async (get, put) => {
    const doc = await get('tabiplanner:doc')
    if (!doc) throw new Error('the app has not saved a document yet')
    const text = JSON.stringify(doc).replace(/"(2026-(?:09|10)-[0-9]{2})/g, (m, iso) => '"' + (${shiftIso.toString()})(iso, ${SHIFT_DAYS}))
    const next = JSON.parse(text)
    next.prefs = { ...next.prefs, introSeen: true, categoryLook: 'both' }
    await put('tabiplanner:doc', next)
    return true
  })`)
  await load()

  return {
    page, browser, load,
    click: (text, sel) => page.evaluate(`window.__t.click(${JSON.stringify(text)}${sel ? ', ' + JSON.stringify(sel) : ''})`),
    paste: (sel, text) => page.evaluate(`window.__t.paste(${JSON.stringify(sel)}, ${JSON.stringify(text)})`),
    controls: () => page.evaluate(`window.__t.controls()`),
    text: () => page.evaluate(`document.body.innerText`),
    pro: (on) => page.evaluate(`window.__t.idb((g, put) => put('tabiplanner:pro', ${on ? 'true' : 'false'}))`),
    prefs: (patch) => page.evaluate(`window.__t.idb(async (get, put) => { const d = await get('tabiplanner:doc'); d.prefs = { ...d.prefs, ...${JSON.stringify(patch)} }; await put('tabiplanner:doc', d); return 1 })`),
    settings: async (row) => {
      await page.evaluate(`document.querySelector('[aria-label="Settings"]').click(); 1`)
      await page.waitForTimeout(600)
      if (row) {
        await page.evaluate(`window.__t.click(${JSON.stringify(row)})`)
        await page.waitForTimeout(800)
      }
    },
    openHelp: async () => {
      await page.evaluate(`;[...document.querySelectorAll('[aria-label^="What does"]')].filter(window.__t.vis).forEach((e) => e.click()); 1`)
      await page.waitForTimeout(500)
    },
    close: async () => { await browser.close(); srv.close() },
  }
}
