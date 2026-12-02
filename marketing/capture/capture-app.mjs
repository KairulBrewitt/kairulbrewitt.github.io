/**
 * Captures real TabiPlanner screens for the reels, into marketing/assets/app/.
 *
 *   node capture/capture-app.mjs            every screen
 *   node capture/capture-app.mjs month one  only the named shots
 *
 * Needs a TabiPlanner checkout (TABIPLANNER_DIR, or ../tabiplanner beside this
 * repo). The app is built with vite if dist/ is missing, served locally, and
 * driven in headless Chromium. Nothing is written into the app repository
 * except its own dist/ build output, which it already gitignores.
 *
 * Phone shots are 412x915 CSS at 2.6214, which is 1080x2398: a full height
 * phone screen, because in a reel the app sits inside a phone frame rather
 * than filling a 9:16 store slot.
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { openApp } from './app-driver.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const OUT = join(HERE, '..', 'assets', 'app')
mkdirSync(OUT, { recursive: true })

/** The day-per-column sheet from make-screenshots.mjs, with this trip's dates. */
const SHEET = [
  ['', 'Day 1 - Wed, 31 MAR', 'Day 2 - Thu, 1 APR', 'Day 3 - Fri, 2 APR'],
  ['Where', 'Tokyo', 'Tokyo', 'Tokyo'],
  ['Morning', 'Land at Haneda 06:30', 'Tsukiji outer market', 'Meiji Jingu'],
  ['Afternoon', 'Drop bags, Shinjuku', 'teamLab Borderless 14:00', 'Takeshita street'],
  ['Evening', 'First ramen', 'Izakaya in Ebisu', 'Yakitori under the tracks'],
  ['Notes', 'JR pass from the counter', 'book teamLab ahead', ''],
].map((r) => r.join('\t')).join('\n')

export const BOOKING = [
  'Booking confirmed',
  'Hotel Gracery Shinjuku',
  '1-19-1 Kabukicho, Shinjuku, Tokyo',
  'Check-in: Wed, 31 Mar 2027, 15:00',
  'Check-out: Sat, 3 Apr 2027, 11:00',
  'Confirmation number: 4471-882301',
  'Superior Twin Room, 3 nights',
  'Total: 78,600 JPY',
].join('\n')

export const QUICK = '16:45 Kanda Shrine @Chiyoda ¥1200'
// Not the store listing's "@Chiyoda 1200": a bare trailing number is not a
// cost by design (quickadd.ts MONEY_TAIL wants a currency sign or code), so
// that example puts "Chiyoda 1200" in the location and sets no cost.

const only = new Set(process.argv.slice(2))
const want = (name) => only.size === 0 || only.has(name)
const manifest = {}

/**
 * Screenshot, plus the boxes of the things a reel may want to point at,
 * measured by the words on them. A reel says `"box": "import.preview"` and
 * never carries a coordinate, so a reshoot after a UI change cannot leave a
 * highlight pointing at the wrong thing.
 *
 * A measure is either text (the tightest visible element containing it), or
 * [text, text] for the union of the two elements, or { sel, has } for the
 * union of every visible element matching a selector whose text matches.
 */
const MEASURE = `
window.__m = {
  tight(text) {
    const want = text.toLowerCase()
    const els = [...document.querySelectorAll('body *')].filter(window.__t.vis)
      .filter((e) => (e.textContent || '').toLowerCase().includes(want) || (e.getAttribute('aria-label') || e.getAttribute('placeholder') || '').toLowerCase().includes(want))
    if (!els.length) return null
    els.sort((a, b) => (a.textContent || '').length - (b.textContent || '').length)
    return els[0].getBoundingClientRect()
  },
  union(rects) {
    rects = rects.filter(Boolean)
    if (!rects.length) return null
    const x = Math.min(...rects.map((r) => r.left)), y = Math.min(...rects.map((r) => r.top))
    const r = Math.max(...rects.map((r) => r.right)), b = Math.max(...rects.map((r) => r.bottom))
    return { left: x, top: y, width: r - x, height: b - y }
  },
  measure(def) {
    let r = null
    if (typeof def === 'string') r = window.__m.tight(def)
    else if (Array.isArray(def)) r = window.__m.union(def.map(window.__m.tight))
    else {
      const re = def.has ? new RegExp(def.has, 'i') : null
      r = window.__m.union([...document.querySelectorAll(def.sel)].filter(window.__t.vis).filter((e) => !re || re.test(e.textContent || '')).map((e) => e.getBoundingClientRect()))
    }
    if (!r) return null
    const vw = innerWidth, vh = innerHeight
    const x = Math.max(0, r.left), y = Math.max(0, r.top)
    return [x, y, Math.min(vw, r.left + r.width) - x, Math.min(vh, r.top + r.height) - y].map((n) => Math.round(n))
  },
}
`

async function snap(app, name, note, measures = {}) {
  const file = join(OUT, `${name}.png`)
  await app.page.screenshot({ path: file })
  await app.page.evaluate(MEASURE)
  const boxes = {}
  for (const [k, def] of Object.entries(measures)) {
    boxes[k] = await app.page.evaluate(`window.__m.measure(${JSON.stringify(def)})`)
    if (!boxes[k]) console.warn(`    could not measure ${name}.${k}`)
  }
  const vp = app.page.viewportSize()
  manifest[name] = { note, size: [vp.width, vp.height], boxes }
  console.log(`  ${name}.png  ${note}  ${Object.keys(boxes).join(' ')}`)
}

const DAY_CELLS = { sel: 'button', has: '^[0-9]{1,2}[A-Z]' }
const TOP = ['Japan', 'days to go']

async function phone() {
  const app = await openApp()
  const { page } = app
  const fresh = async () => { await app.load() }
  try {
    if (want('month')) { await fresh(); await app.click('Whole trip'); await page.waitForTimeout(400); await snap(app, 'month', 'Whole trip month grid, 13 days to go', { grid: DAY_CELLS, countdown: 'booked', header: 'Japan', day: 'Staying at', views: ['Whole trip', 'Journey'], add: '9:00 am Tsukiji' }) }
    if (want('daybyday')) { await fresh(); await app.click('Day by day'); await page.waitForTimeout(500); await snap(app, 'daybyday', 'Day by day view', { list: { sel: 'button', has: '(am|pm)' } }) }
    if (want('one')) { await fresh(); await app.click('One day'); await page.waitForTimeout(500); await snap(app, 'one', 'One day with hanko stamps and status stripes', { strip: { sel: 'button', has: '^(WED|THU|FRI|SAT|SUN|MON|TUE|APR)' }, list: { sel: 'button', has: '(am|pm)' }, first: 'Land at Haneda' }) }
    // Journey is not shot: on the free tier it opens the Pro upsell.
    if (want('buylist')) { await fresh(); await app.click('Buy list'); await page.waitForTimeout(500); await snap(app, 'buylist', 'Buy list grouped by shop', { shop1: ['Don Quijote', 'Cheaper than duty free'], shop2: ['Kappabashi', 'Ceramic cups'], summary: 'left of' }) }
    if (want('shortlist')) { await fresh(); await app.click('Shortlist'); await page.waitForTimeout(500); await snap(app, 'shortlist', 'Shortlist of maybes', { list: { sel: 'button,li', has: '(JPY|Shinjuku)' } }) }
    if (want('costs')) { await fresh(); await app.click('Costs'); await page.waitForTimeout(500); await snap(app, 'costs', 'Costs per currency, no conversion', { totals: ['AUD', 'Kept separate'], first: 'Airport limousine bus' }) }
    if (want('places')) { await fresh(); await page.evaluate(`document.querySelector('[aria-label="Places"]').click(); 1`); await page.waitForTimeout(700); await snap(app, 'places', 'Places sheet grouped by leg', { head: ['Places', '39 places'], list: { sel: 'button,a,li', has: 'Map' } }) }
    if (want('import')) {
      await fresh()
      await app.settings('Get a trip in')
      await app.click('Import from spreadsheet')
      await page.waitForTimeout(700)
      await app.paste('textarea', SHEET)
      await page.waitForTimeout(1500)
      await snap(app, 'import', 'Importer reading a day-per-column sheet', { layout: ['One row per item', 'A column per day'], roles: { sel: 'select' }, preview: { sel: 'table, [class*=preview]' }, read: 'Read 9 items' })
    }
    if (want('export')) { await fresh(); await app.settings('Get your trip out'); await app.openHelp(); await snap(app, 'export', 'Export: backup, Excel, CSV, free forever', { buttons: ['Export backup', 'Export Excel'], free: 'These three are free forever' }) }
    if (want('themes')) { await fresh(); await app.settings('How it looks'); await page.waitForTimeout(400); await snap(app, 'themes', 'Ten themes', { grid: ['Rail poster', 'Category icons', 'Washi plain'], night: 'NIGHT MODE' }) }
    if (want('settings')) { await fresh(); await app.settings(); await snap(app, 'settings', 'Settings menu', { getin: 'Get a trip in', getout: 'Get your trip out' }) }
    if (want('night')) {
      await app.prefs({ mode: 'dark' }); await fresh()
      await app.click('Whole trip'); await page.waitForTimeout(400)
      await snap(app, 'night', 'Night mode month grid', { grid: DAY_CELLS })
      await app.prefs({ mode: 'light' })
    }
    if (want('merge') || want('print')) {
      await app.pro(true)
      if (want('merge')) { await fresh(); await app.settings('Merge with another phone'); await app.openHelp(); await snap(app, 'merge', 'Merge with another phone (Pro)', { button: { sel: 'button', has: '^Merge with the other phone' }, why: 'Both of you can plan at once' }) }
      if (want('print')) { await fresh(); await app.settings('Print it, or add it to your calendar'); await app.openHelp(); await snap(app, 'print', 'Print or PDF or calendar (Pro)', { buttons: ['Print / Save as PDF', 'Add to calendar'], why: 'The whole trip on one A4 page' }) }
      await app.pro(false)
    }
    if (want('booking')) {
      await fresh()
      await app.paste('textarea', BOOKING)
      await page.waitForTimeout(1200)
      await snap(app, 'booking', 'A pasted hotel confirmation becoming a row', { head: 'That looks like a booking', form: { sel: 'select' }, cost: '78,600 JPY', summary: ['78,600 JPY', 'Add both'], add: 'Add both' })
    }
    if (want('quick')) {
      // The typing sequence: one frame every few characters, then the row.
      await fresh()
      const field = page.locator('textarea').last()
      await field.click()
      await page.waitForTimeout(200)
      await snap(app, 'quick-00', 'Quick add, empty', { field: { sel: 'textarea' } })
      let n = 1
      for (let i = 0; i < QUICK.length; i++) {
        await page.keyboard.type(QUICK[i])
        if (i % 4 === 3 || i === QUICK.length - 1) {
          await page.waitForTimeout(60)
          await snap(app, `quick-${String(n).padStart(2, '0')}`, `Quick add typed ${i + 1} chars`, { field: { sel: "textarea" } })
          n++
        }
      }
      await app.click('Add')
      await page.waitForTimeout(900)
      await snap(app, 'quick-added', 'Added, with the hint under the field', { hint: 'Added' })
      // Then the row itself, in the one day view, where it reads in full.
      await app.click('One day')
      await page.waitForTimeout(600)
      const box = await page.evaluate(`(() => {
        const els = [...document.querySelectorAll('button,li,div')].filter(window.__t.vis)
          .filter((b) => b.textContent.includes('Kanda Shrine') && b.textContent.includes('pm'))
        els.sort((a, b) => a.textContent.length - b.textContent.length)
        const el = els[0]
        if (!el) return null
        el.scrollIntoView({ block: 'center' })
        const r = el.getBoundingClientRect()
        return [r.x, r.y, r.width, r.height]
      })()`)
      await page.waitForTimeout(400)
      const box2 = await page.evaluate(`(() => {
        const els = [...document.querySelectorAll('button,li,div')].filter(window.__t.vis)
          .filter((b) => b.textContent.includes('Kanda Shrine') && b.textContent.includes('pm'))
        els.sort((a, b) => a.textContent.length - b.textContent.length)
        const r = els[0]?.getBoundingClientRect()
        return r ? [r.x, r.y, r.width, r.height] : null
      })()`)
      await snap(app, 'quick-done', 'The quick add row in the day, filled in', { row: ['4:45 pm', '1,200 JPY'] })
      if (!manifest['quick-done'].boxes.row && (box2 || box)) manifest['quick-done'].boxes.row = (box2 || box).map(Math.round)
    }
  } finally {
    await app.close()
  }
}

// Not part of the default set: at 915 CSS px a sideways phone crosses the 900px
// breakpoint and shows the dense grid, so it cannot illustrate "turn the phone
// sideways for the full calendar". Ask for it by name if it is ever wanted.
async function landscape() {
  if (!only.has('landscape')) return
  const app = await openApp({ width: 915, height: 412, port: 5289 })
  try {
    await app.page.waitForTimeout(600)
    await snap(app, 'landscape', 'Phone turned sideways: the whole calendar')
  } finally {
    await app.close()
  }
}

async function tablet() {
  if (!want('grid')) return
  const app = await openApp({ width: 960, height: 1400, scale: 1.25, port: 5290 })
  try {
    await app.page.waitForTimeout(600)
    await snap(app, 'grid', 'Tablet or laptop: the dense grid, every cell editable', { table: { sel: 'table' } })
  } finally {
    await app.close()
  }
}

await phone()
await landscape()
await tablet()
const mf = join(OUT, 'manifest.json')
let prev = {}
try { prev = JSON.parse((await import('node:fs')).readFileSync(mf, 'utf8')) } catch { /* first run */ }
const merged = { ...prev, ...manifest }
for (const k of Object.keys(merged)) if (k.includes(':') || typeof merged[k] === 'string') delete merged[k]
writeFileSync(mf, JSON.stringify(merged, null, 2))
console.log('done')
