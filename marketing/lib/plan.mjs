/**
 * The posting calendar: three trial reels a day (configurable) at fixed local
 * times, in queue order. The queue starts as r001..r100 and the learning loop
 * re-orders what has not been posted yet.
 */
import { config, loadData, saveData, specIds, zoned, fromZoned } from './data.mjs'

export function ledger() {
  return loadData('ledger', { posts: [] })
}
export const postedIds = () => new Set(ledger().posts.map((p) => p.id))

export function loadPlan() {
  const plan = loadData('plan', null)
  if (plan) {
    // new specs join the end of the queue
    const known = new Set(plan.queue)
    for (const id of specIds()) if (!known.has(id)) plan.queue.push(id)
    return plan
  }
  return { queue: specIds(), schedule: {}, createdAt: new Date().toISOString() }
}

/** Slot instants from a start day, in the configured time zone. */
function* slots(startDay, cfg) {
  let { year, month, day } = startDay
  for (let i = 0; i < 400; i++) {
    for (const s of cfg.slots.slice(0, cfg.perDay)) {
      const [hh, mm] = s.split(':').map(Number)
      yield fromZoned(year, month, day, hh, mm, cfg.timezone)
    }
    const next = new Date(Date.UTC(year, month - 1, day + 1))
    year = next.getUTCFullYear(); month = next.getUTCMonth() + 1; day = next.getUTCDate()
  }
}

/** Assigns every unposted reel in the queue to the next free slot from `from`. */
export function schedule(plan, { start, now = new Date() } = {}) {
  const cfg = config()
  const posted = postedIds()
  let from
  if (start && /^\d{4}-\d{2}-\d{2}$/.test(start)) {
    const [y, m, d] = start.split('-').map(Number)
    from = { year: y, month: m, day: d }
  } else {
    const z = zoned(now, cfg.timezone)
    from = { year: z.year, month: z.month, day: z.day }
    if (start === 'tomorrow' || (start == null && cfg.start === 'tomorrow' && !plan.started)) {
      const t = new Date(Date.UTC(z.year, z.month - 1, z.day + 1))
      from = { year: t.getUTCFullYear(), month: t.getUTCMonth() + 1, day: t.getUTCDate() }
    }
  }
  const pending = plan.queue.filter((id) => !posted.has(id))
  const out = {}
  const gen = slots(from, cfg)
  for (const id of pending) {
    let at = gen.next().value
    while (at < now) at = gen.next().value
    out[id] = at.toISOString()
  }
  plan.schedule = out
  plan.timezone = cfg.timezone
  plan.slots = cfg.slots.slice(0, cfg.perDay)
  plan.updatedAt = new Date().toISOString()
  return plan
}

export function savePlan(plan) { saveData('plan', plan) }

/** Reels whose slot has come and that are not posted yet. */
export function due(plan, now = new Date()) {
  const posted = postedIds()
  return plan.queue.filter((id) => !posted.has(id) && plan.schedule[id] && new Date(plan.schedule[id]) <= now)
}
export function upNext(plan, n = 5) {
  const posted = postedIds()
  return plan.queue.filter((id) => !posted.has(id)).slice(0, n).map((id) => ({ id, at: plan.schedule[id] || null }))
}
