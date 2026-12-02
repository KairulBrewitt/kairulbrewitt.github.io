/**
 * Builds out/dashboard.html: one self-contained page with everything the
 * toolkit knows. Views per post with what was learned, the views ledger, daily
 * views and followers, the funnel to installs and Pro, the queue, the posting
 * calendar, the hook library, the personas and every reel.
 *
 *   reels dashboard          from your real data (empty until you post)
 *   reels dashboard --demo   the same page filled with simulated numbers,
 *                            clearly marked, to see how it reads with data
 */
import { existsSync, mkdirSync, writeFileSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { spawnSync } from 'node:child_process'
import { P, allSpecs, strategy, config, loadData, renderState } from './data.mjs'
import { loadPlan, ledger, schedule } from './plan.mjs'
import { analyse, viewsOf } from './learn.mjs'
import { attribute, totals, loadFunnel } from './funnel.mjs'
import { lintSpec } from './lint.mjs'

const DAY = 864e5
const isoDay = (t) => new Date(t).toISOString().slice(0, 10)

/** Small cover thumbnails for the page (the full covers are 1080x1920). */
function thumbs(ids) {
  const dir = join(P.out, 'thumbs')
  mkdirSync(dir, { recursive: true })
  for (const id of ids) {
    const src = join(P.reelsOut, `${id}.jpg`), dst = join(dir, `${id}.jpg`)
    if (existsSync(src) && !existsSync(dst)) spawnSync('ffmpeg', ['-loglevel', 'error', '-y', '-i', src, '-vf', 'scale=270:-1', '-q:v', '5', dst])
  }
}

/** Simulated history for --demo: plausible, feature driven, and labelled as fake everywhere. */
function demoData(specs, plan) {
  let seed = 20270103
  const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296 }
  const gauss = () => Math.sqrt(-2 * Math.log(rnd() + 1e-9)) * Math.cos(2 * Math.PI * rnd())
  const effect = { ending: { question: 0.45, bio: -0.05 }, hookLength: { short: 0.4, long: -0.35 }, open: { number: 0.35, mail: 0.15 }, family: { recognition: 0.3, pain: 0.2, scenario: 0.15, founder: -0.2, list: -0.3 } }
  const now = Date.now()
  const n = 36
  const ids = plan.queue.slice(0, n)
  const start = now - (n / 3) * DAY
  const posts = ids.map((id, i) => {
    const f = specs[id].features
    let e = 0
    for (const [d, m] of Object.entries(effect)) e += m[f[d]] || 0
    const at = start + Math.floor(i / 3) * DAY + [7.5, 12.5, 19.5][i % 3] * 36e5
    const age = (now - at) / DAY
    const views = Math.round(650 * Math.exp(e + 0.45 * gauss()) * Math.min(1, 0.35 + age / 3))
    return { id, postedAt: new Date(at).toISOString(), trial: true, via: 'demo', latest: { views, likes: Math.round(views * 0.045), shares: Math.round(views * 0.006), saved: Math.round(views * 0.01) }, insights: [] }
  })
  const funnel = { days: {} }
  const account = { username: 'tabiplanner', days: {} }
  let followers = 214
  for (let t = start - 2 * DAY; t <= now; t += DAY) {
    const day = isoDay(t)
    const v = posts.reduce((a, p) => { const k = Math.floor((t - Date.parse(p.postedAt)) / DAY); return a + (k >= 0 && k < 4 ? p.latest.views * [0.45, 0.3, 0.15, 0.1][k] : 0) }, 0)
    const visits = Math.round(v * (0.011 + 0.004 * rnd()))
    const installs = Math.round(visits * (0.3 + 0.12 * rnd()))
    funnel.days[day] = { visits, installs, pro: rnd() < installs * 0.05 ? 1 : 0 }
    followers += Math.round(v * 0.003 + rnd() * 2)
    account.days[day] = { followers }
  }
  return { posts, funnel, account }
}

/** Everything the page shows, from real data or (demo) simulated history. */
export async function collect({ demo = false } = {}) {
  const cfg = config()
  const specList = allSpecs()
  const specs = Object.fromEntries(specList.map((s) => [s.id, s]))
  const plan = schedule(loadPlan())
  const hooks = strategy('hooks'), angles = strategy('angles').angles, audience = strategy('audience')
  const families = Object.fromEntries(hooks.families.map((f) => [f.id, f]))

  const real = { posts: ledger().posts, funnel: loadFunnel(), account: loadData('account', { days: {} }) }
  const src = demo ? demoData(specs, plan) : real
  const posted = new Set(src.posts.map((p) => p.id))
  if (demo) {
    // the simulated posts take the first slots; what is left is scheduled from tomorrow
    const rest = schedule({ ...plan, queue: plan.queue.filter((id) => !posted.has(id)), schedule: {} }, { start: 'tomorrow' })
    plan.schedule = rest.schedule
  }

  const learnt = analyse({ posts: src.posts, specs })
  const est = attribute(src.funnel, src.posts)
  const tot = totals(src.funnel, src.posts)
  thumbs(specList.map((s) => s.id))

  // daily views: real snapshot differences where we have them, else the usual decay split
  const daily = {}
  for (const p of src.posts) {
    const snaps = (p.insights || []).filter((s) => s.views != null)
    if (snaps.length >= 2) {
      let prev = 0
      for (const s of snaps) { daily[isoDay(s.at)] = (daily[isoDay(s.at)] || 0) + Math.max(0, s.views - prev); prev = s.views }
    } else {
      const v = viewsOf(p) || 0
      ;[0.45, 0.3, 0.15, 0.1].forEach((w, k) => { const d = isoDay(Date.parse(p.postedAt) + k * DAY); if (Date.parse(d) <= Date.now()) daily[d] = (daily[d] || 0) + v * w })
    }
  }
  const days = [...new Set([...Object.keys(daily), ...Object.keys(src.account.days || {})])].sort()
  const series = days.map((d) => ({ day: d, views: Math.round(daily[d] || 0), followers: src.account.days?.[d]?.followers ?? null }))

  const reels = specList.map((s) => {
    const p = src.posts.find((x) => x.id === s.id)
    const lr = learnt.perReel[s.id]
    return {
      id: s.id, n: Number(s.id.slice(1)), angle: s.angle, angleName: angles.find((a) => a.id === s.angle)?.name || s.angle,
      family: s.hook.family, familyName: families[s.hook.family]?.name || s.hook.family, ending: s.ending, hook: s.hook.line,
      persona: s.persona, pro: s.features?.pro === 'pro', seconds: lintSpec(s).seconds,
      rendered: renderState(s) === 'ok' || Boolean(s.render), thumb: existsSync(join(P.out, 'thumbs', `${s.id}.jpg`)) ? `thumbs/${s.id}.jpg` : null,
      video: existsSync(join(P.reelsOut, `${s.id}.mp4`)) ? `reels/${s.id}.mp4` : null,
      at: plan.schedule[s.id] || null,
      posted: p ? { at: p.postedAt, views: viewsOf(p), likes: p.latest?.likes ?? null, shares: p.latest?.shares ?? null, permalink: p.permalink || null, mult: lr?.mult ?? null, learned: lr?.learned ?? null, via: p.via } : null,
      est: est[s.id] || null,
      caption: s.caption, hashtags: s.hashtags,
    }
  })

  const famRows = hooks.families.map((f) => {
    const e = learnt.effects.family?.[f.id]
    return { id: f.id, name: f.name, lever: f.lever, example: f.examples[0], reels: reels.filter((r) => r.family === f.id).length, n: e?.n || 0, mult: e?.mult ?? null }
  })
  const personas = audience.personas.map((p) => ({ ...p, used: reels.filter((r) => r.persona === p.id).length }))

  const feed = Object.entries(src.funnel.days || {}).filter(([, d]) => d.installs || d.pro).sort((a, b) => b[0].localeCompare(a[0])).slice(0, 8).map(([day, d]) => {
    const top = Object.entries(est).filter(([, e]) => e.days.includes(day)).sort((a, b) => b[1].installs - a[1].installs)[0]
    return { day, installs: d.installs, pro: d.pro, from: top ? top[0] : null }
  })

  const data = {
    demo, generatedAt: new Date().toISOString(), timezone: cfg.timezone,
    app: { name: 'TabiPlanner', playUrl: strategy('product').playUrl, landingUrl: cfg.landingUrl },
    counts: { scripts: reels.length, rendered: reels.filter((r) => r.video).length, posted: posted.size, perDay: plan.slots.length, slots: plan.slots },
    totals: tot, followers: series.length ? series[series.length - 1].followers : null,
    learned: learnt.lines.map((l) => l.text), medianViews: learnt.medianViews, scored: learnt.scored,
    series, reels, families: famRows, personas, feed,
    queue: plan.queue.filter((id) => !posted.has(id)).slice(0, 12),
  }
  return data
}

const template = () => readFileSync(join(P.root, 'lib', 'dashboard.html'), 'utf8')

export async function buildDashboard({ demo = false } = {}) {
  const data = await collect({ demo })
  const html = template().replace('/*__DATA__*/null', JSON.stringify(data).replace(/</g, '\\u003c'))
  const file = join(P.out, demo ? 'dashboard-demo.html' : 'dashboard.html')
  writeFileSync(file, html)
  return file
}

/**
 * out/hub/: the same page as a shareable bundle (a claude.ai Artifact or any
 * static host). Data sits beside the page as JSON, videos are re-encoded at
 * 1080x1920 with a lighter setting so all of them fit, and there is a switch
 * to the simulated preview.
 */
export async function buildHub() {
  const dir = join(P.out, 'hub')
  mkdirSync(join(dir, 'thumbs'), { recursive: true })
  mkdirSync(join(dir, 'reels'), { recursive: true })
  const real = await collect({ demo: false })
  const demo = await collect({ demo: true })
  for (const r of real.reels) {
    if (r.thumb && !existsSync(join(dir, r.thumb))) writeFileSync(join(dir, r.thumb), readFileSync(join(P.out, r.thumb)))
    const src = join(P.reelsOut, `${r.id}.mp4`), dst = join(dir, 'reels', `${r.id}.mp4`)
    if (r.video && (!existsSync(dst) || statSync(dst).mtimeMs < statSync(src).mtimeMs)) {
      // full 1080x1920, lighter encode: still post ready (Instagram re-encodes anyway), and all 100 fit
      spawnSync('ffmpeg', ['-loglevel', 'error', '-y', '-i', src, '-c:v', 'libx264', '-preset', 'medium', '-crf', '24', '-pix_fmt', 'yuv420p', '-profile:v', 'high', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', dst])
    }
  }
  // the viewer wraps the page in its own document: keep only title, styles and body
  const t = template()
  const head = t.slice(t.indexOf('<head>') + 6, t.indexOf('</head>')).replace(/<meta charset[^>]*>\s*/, '').replace(/<meta name="viewport"[^>]*>\s*/, '')
  const body = t.slice(t.indexOf('<body>') + 6, t.indexOf('</body>'))
  const fonts = '<meta name="claude:viewport-fit-sides" content="cover">\n<link rel="preconnect" href="https://fonts.googleapis.com">\n<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap">\n'
  const page = (head.trim().replace('</title>', '</title>\n' + fonts) + '\n' + body.trim()).replace('/*__HUB__*/false', 'true')
  writeFileSync(join(dir, 'index.html'), page + '\n')
  writeFileSync(join(dir, 'data.json'), JSON.stringify(real))
  writeFileSync(join(dir, 'demo.json'), JSON.stringify(demo))
  return dir
}
