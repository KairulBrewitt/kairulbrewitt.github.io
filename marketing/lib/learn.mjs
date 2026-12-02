/**
 * The learning loop. After each post has had a day or more to collect views:
 *
 *  1. score every posted reel against the account's own median (log views),
 *  2. estimate each feature's effect (hook family, ending, opening scene, hook
 *     length, angle, theme, Pro or free), shrunk towards zero so one lucky reel
 *     cannot dominate,
 *  3. write plain "learned:" lines for the dashboard and for Claude to use when
 *     writing the next hooks,
 *  4. re-order the unposted queue: predicted lift plus an exploration bonus for
 *     features that have barely been tried, never the same angle or hook
 *     family twice in a row.
 */
import { allSpecs, saveData, strategy } from './data.mjs'
import { ledger, loadPlan, savePlan, schedule } from './plan.mjs'

const K = 2            // shrinkage: an effect needs a few reels before it counts
const EXPLORE = 0.35   // weight of the exploration bonus
const MIN_AGE_H = 24   // views before a day are too early to judge
const MIN_REORDER = 9  // three days of posts before the queue moves

const DIMS = ['family', 'ending', 'open', 'hookLength', 'angle', 'theme', 'pro']

export function phrase(dim, value, families = {}, angles = {}) {
  const P = {
    hookLength: { short: 'shorter hook', medium: 'medium hook', long: 'longer hook' },
    open: { number: 'open on the number', app: 'open on the app', spreadsheet: 'open on the spreadsheet', mail: 'open on the email', big: 'open on big words', tablet: 'open on the laptop grid', compare: 'open on the comparison', board: 'open on the board' },
    ending: { question: 'end on a question', bio: 'end on "link in bio"', plain: 'end on the name' },
    theme: { dark: 'dark opening', light: 'light opening' },
    pro: { pro: 'Pro features', free: 'free features' },
  }
  if (dim === 'family') return `${(families[value] || value).toLowerCase()} hooks`
  if (dim === 'angle') return `"${angles[value] || value}" angle`
  return P[dim]?.[value] || `${dim} ${value}`
}

const median = (xs) => { const s = [...xs].sort((a, b) => a - b); const m = s.length >> 1; return s.length ? (s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2) : 0 }

/** The latest views number for a post. */
export const viewsOf = (post) => post?.latest?.views ?? post?.latest?.plays ?? null

/**
 * The number a post is judged on: views at three days old when a snapshot from
 * then exists, so a reel posted last week is not compared with one from
 * yesterday on its lifetime total. Otherwise the latest number.
 */
export function judgedViews(post) {
  const t0 = Date.parse(post.postedAt)
  const at3 = (post.insights || []).filter((s) => s.views != null && Date.parse(s.at) - t0 >= 72 * 36e5)
  return at3.length ? at3[0].views : viewsOf(post)
}

export function learn({ now = new Date(), reorder = true } = {}) {
  const specs = Object.fromEntries(allSpecs().map((s) => [s.id, s]))
  const out = analyse({ posts: ledger().posts, specs, now })
  saveData('learnings', out)
  let order = null
  if (reorder && out.scored >= MIN_REORDER) order = reorderQueue(out.effects, out.scored, specs)
  return { ...out, reordered: Boolean(order) }
}

/** Pure: posts + specs in, effects and lessons out. */
export function analyse({ posts: allPosts, specs, now = new Date() }) {
  const hooks = strategy('hooks')
  const families = Object.fromEntries(hooks.families.map((f) => [f.id, f.name]))
  const angles = Object.fromEntries(strategy('angles').angles.map((a) => [a.id, a.name]))
  const posts = allPosts.filter((p) => specs[p.id] && viewsOf(p) != null && (now - new Date(p.postedAt)) / 36e5 >= MIN_AGE_H)

  const logs = posts.map((p) => Math.log1p(judgedViews(p)))
  const base = median(logs)
  const scored = posts.map((p, i) => ({ id: p.id, views: judgedViews(p), r: logs[i] - base, f: specs[p.id].features || {} }))

  const effects = {}
  for (const d of DIMS) {
    effects[d] = {}
    for (const s of scored) {
      const v = s.f[d]; if (v == null) continue
      const e = (effects[d][v] ||= { n: 0, sum: 0 })
      e.n++; e.sum += s.r
    }
    for (const e of Object.values(effects[d])) { e.effect = e.sum / (e.n + K); e.mult = Number(Math.exp(e.effect).toFixed(2)); e.effect = Number(e.effect.toFixed(3)); delete e.sum }
  }

  // plain-language lessons: the clearest effects first
  const lines = []
  for (const d of DIMS) for (const [v, e] of Object.entries(effects[d])) {
    if (e.n < 2 || Math.abs(e.effect) < Math.log(1.15)) continue
    const what = phrase(d, v, families, angles)
    lines.push({ dim: d, value: v, n: e.n, mult: e.mult, text: e.effect > 0 ? `${what}: ${e.mult}x your median views (${e.n} reels)` : `${what}: ${e.mult}x your median, try less (${e.n} reels)`, short: e.effect > 0 ? what : `less ${what}` })
  }
  lines.sort((a, b) => Math.abs(Math.log(b.mult)) * Math.sqrt(b.n) - Math.abs(Math.log(a.mult)) * Math.sqrt(a.n))

  // per reel: its multiple of the median and the lesson it most supports
  const perReel = {}
  for (const s of scored) {
    const best = lines.find((l) => s.f[l.dim] === l.value && (l.mult > 1) === (s.r > 0))
    perReel[s.id] = { views: s.views, mult: Number(Math.exp(s.r).toFixed(2)), learned: best ? best.short : null }
  }

  return { at: now.toISOString(), scored: scored.length, medianViews: Math.round(Math.expm1(base)), effects, lines, perReel }
}

/** Predicted lift plus exploration, then a greedy pass so neighbours differ. */
export function reorderQueue(effects, n, specs) {
  const plan = loadPlan()
  const posted = new Set(ledger().posts.map((p) => p.id))
  const done = plan.queue.filter((id) => posted.has(id))
  const pending = plan.queue.filter((id) => !posted.has(id) && specs[id])
  const score = (id) => {
    const f = specs[id].features || {}
    let pred = 0, bonus = 0
    for (const d of DIMS) {
      const e = effects[d]?.[f[d]]
      pred += e ? e.effect : 0
      bonus += Math.sqrt(Math.log(n + 1) / ((e ? e.n : 0) + 1))
    }
    return pred + (EXPLORE * bonus) / DIMS.length
  }
  const ranked = pending.map((id) => ({ id, s: score(id), f: specs[id].features || {} })).sort((a, b) => b.s - a.s)
  const out = []
  let last = specs[done[done.length - 1]]?.features || {}
  while (ranked.length) {
    let k = ranked.findIndex((r) => r.f.angle !== last.angle && r.f.family !== last.family)
    if (k < 0) k = 0
    const [r] = ranked.splice(k, 1)
    out.push(r.id); last = r.f
  }
  plan.queue = [...done, ...out]
  savePlan(schedule(plan))
  return plan.queue
}
