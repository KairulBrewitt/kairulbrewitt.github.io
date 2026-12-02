/**
 * The funnel: reel views, then store listing visitors, installs and Pro
 * purchases. TabiPlanner has no accounts, so an "install" is the sign up and a
 * Pro purchase is the paying customer.
 *
 * Views come from Instagram. The rest come from Google Play Console: export a
 * CSV (Statistics, or Store listing acquisition filtered to the instagram UTM
 * source the landing page and bio link add) and import it, or type the day's
 * numbers in with `reels funnel add`.
 *
 * Per reel attribution is an estimate: a day's installs are shared among the
 * reels that were collecting views that day, weighted by their views and by
 * how recently they went out. It is labelled as an estimate everywhere.
 */
import { readFileSync } from 'node:fs'
import { loadData, saveData, config } from './data.mjs'
import { ledger } from './plan.mjs'
import { viewsOf } from './learn.mjs'

export const loadFunnel = () => loadData('funnel', { days: {}, imports: [] })
export const saveFunnel = (f) => saveData('funnel', f)

/** CSV text, decoding the UTF-16 files Play Console exports. */
function decode(buf) {
  if (buf[0] === 0xff && buf[1] === 0xfe) return buf.subarray(2).toString('utf16le')
  if (buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf) return buf.subarray(3).toString('utf8')
  return buf.toString('utf8')
}
export function parseCSV(text) {
  const rows = []
  let row = [], cell = '', q = false
  for (let i = 0; i < text.length; i++) {
    const c = text[i]
    if (q) {
      if (c === '"' && text[i + 1] === '"') { cell += '"'; i++ } else if (c === '"') q = false; else cell += c
    } else if (c === '"') q = true
    else if (c === ',' || c === '\t') { row.push(cell); cell = '' }
    else if (c === '\n' || c === '\r') { if (c === '\r' && text[i + 1] === '\n') i++; row.push(cell); rows.push(row); row = []; cell = '' }
    else cell += c
  }
  if (cell || row.length) { row.push(cell); rows.push(row) }
  return rows.filter((r) => r.some((x) => x.trim()))
}

const num = (s) => { const n = Number(String(s ?? '').replace(/[^0-9.\-]/g, '')); return Number.isFinite(n) ? n : 0 }
const isoDay = (s) => {
  const t = String(s).trim()
  let m = t.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (m) return `${m[1]}-${m[2]}-${m[3]}`
  m = t.match(/^(\d{4})(\d{2})(\d{2})$/)
  if (m) return `${m[1]}-${m[2]}-${m[3]}`
  const d = new Date(t)
  return Number.isNaN(+d) ? null : d.toISOString().slice(0, 10)
}

/**
 * Imports a Play Console CSV. Columns are matched by name, so the statistics
 * export, the acquisition export and the sales export all work:
 *   date | *visitor* | *acquisition* / *install* / *new users* | *buyer* / *order* / *purchase*
 * With --filter, rows whose source, channel or campaign column does not match
 * are skipped (use it on exports that break down by UTM source).
 */
export function importCSV(file, { filter } = {}) {
  const rows = parseCSV(decode(readFileSync(file)))
  const head = rows[0].map((h) => h.trim().toLowerCase())
  const col = (re) => head.findIndex((h) => re.test(h))
  const cDate = col(/^date$|^day$|date/)
  const cVisit = col(/visitor|store listing views|page views/)
  const cInst = col(/acquisition|install|new users|first open|new devices/)
  const cPro = col(/buyer|order|purchase|transactions|sales/)
  const cSrc = col(/utm|source|channel|campaign/)
  if (cDate < 0) throw new Error(`no date column in ${file}; columns: ${head.join(', ')}`)
  const f = loadFunnel()
  let n = 0
  for (const r of rows.slice(1)) {
    if (filter && cSrc >= 0 && !new RegExp(filter, 'i').test(r[cSrc] || '')) continue
    const day = isoDay(r[cDate]); if (!day) continue
    const d = (f.days[day] ||= { visits: 0, installs: 0, pro: 0 })
    if (cVisit >= 0) d.visits = num(r[cVisit])
    if (cInst >= 0) d.installs = num(r[cInst])
    if (cPro >= 0) d.pro = num(r[cPro])
    d.source = 'play-csv'
    n++
  }
  f.imports.push({ at: new Date().toISOString(), file: file.split('/').pop(), rows: n, columns: head })
  saveFunnel(f)
  return { rows: n, matched: { date: head[cDate], visits: head[cVisit], installs: head[cInst], pro: head[cPro], source: head[cSrc] } }
}

export function addDay(day, { visits, installs, pro }) {
  const f = loadFunnel()
  const d = (f.days[day] ||= { visits: 0, installs: 0, pro: 0 })
  if (visits != null) d.visits = Number(visits)
  if (installs != null) d.installs = Number(installs)
  if (pro != null) d.pro = Number(pro)
  d.source = 'manual'
  saveFunnel(f)
  return d
}

/** Share of a reel's views that land on day k after posting (k = 0, 1, 2, ...). */
const DECAY = [0.45, 0.3, 0.15, 0.1]

/** Estimated installs and Pro purchases per reel. */
export function attribute(f = loadFunnel(), allPosts = ledger().posts) {
  const posts = allPosts.filter((p) => viewsOf(p))
  const win = config().attributionWindowDays || DECAY.length
  const per = {}
  for (const [day, d] of Object.entries(f.days)) {
    if (!d.installs && !d.pro && !d.visits) continue
    const t = Date.parse(day + 'T12:00:00Z')
    const w = posts.map((p) => {
      const k = Math.floor((t - Date.parse(p.postedAt.slice(0, 10) + 'T12:00:00Z')) / 864e5)
      return k >= 0 && k <= win ? viewsOf(p) * (DECAY[k] ?? 0.05) : 0
    })
    const sum = w.reduce((a, b) => a + b, 0)
    if (!sum) continue
    posts.forEach((p, i) => {
      if (!w[i]) return
      const e = (per[p.id] ||= { visits: 0, installs: 0, pro: 0, days: [] })
      e.visits += (d.visits * w[i]) / sum
      e.installs += (d.installs * w[i]) / sum
      e.pro += (d.pro * w[i]) / sum
      if (d.installs || d.pro) e.days.push(day)
    })
  }
  for (const e of Object.values(per)) for (const k of ['visits', 'installs', 'pro']) e[k] = Number(e[k].toFixed(1))
  return per
}

export function totals(f = loadFunnel(), posts = ledger().posts) {
  const views = posts.reduce((a, p) => a + (viewsOf(p) || 0), 0)
  const t = { views, visits: 0, installs: 0, pro: 0 }
  for (const d of Object.values(f.days)) { t.visits += d.visits || 0; t.installs += d.installs || 0; t.pro += d.pro || 0 }
  t.viewToInstall = views ? t.installs / views : null
  t.installToPro = t.installs ? t.pro / t.installs : null
  return t
}
