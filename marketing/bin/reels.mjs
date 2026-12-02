#!/usr/bin/env node
/**
 * reels: the TabiPlanner trial reel toolkit.
 *
 *   reels status                      what is made, posted, queued and learned
 *   reels compose [--dry]             angles.json -> reels/specs/r001..r100.json
 *   reels lint [ids]                  house style and honesty checks
 *   reels plan [--start YYYY-MM-DD]   the posting calendar (3 a day by default)
 *   reels next [n]                    up next, with times
 *   reels due                         reels whose slot has come
 *   reels render <ids|--next n|--all> [--stills]
 *   reels caption <id>                the caption to paste when posting by hand
 *
 *   reels post <id|--due> [--dry] [--no-trial]   publish as an Instagram trial reel
 *   reels posted <id> [--at ISO] [--url URL]     record a reel you posted from the app
 *   reels views <id> <views> [--likes n --shares n --saves n --comments n]
 *   reels insights                    pull views for every posted reel (API)
 *   reels learn                       score what worked, re-order the queue
 *   reels research [--tags a,b] [--accounts x,y]   outliers in the niche (API)
 *
 *   reels funnel                      views, visits, installs, Pro
 *   reels funnel import <file.csv> [--filter instagram]
 *   reels funnel add <YYYY-MM-DD> [--visits n] [--installs n] [--pro n]
 *   reels dashboard [--demo]          out/dashboard.html
 *   reels dashboard --hub             out/hub/: the page plus data, thumbs and 720p videos, to share
 */
import { spawnSync } from 'node:child_process'
import { join } from 'node:path'
import { P, allSpecs, loadSpec, specIds, renderState, videoFile, loadData, saveData, config, fmtLocal } from '../lib/data.mjs'
import { composeAll } from '../lib/compose.mjs'
import { lintSpec } from '../lib/lint.mjs'
import { loadPlan, savePlan, schedule, due, upNext, ledger } from '../lib/plan.mjs'
import { learn } from '../lib/learn.mjs'
import { fullCaption } from '../lib/instagram.mjs'
import { importCSV, addDay, totals, attribute } from '../lib/funnel.mjs'

const [cmd = 'status', ...rest] = process.argv.slice(2)
const flags = {}, pos = []
for (let i = 0; i < rest.length; i++) {
  const a = rest[i]
  if (a.startsWith('--')) { const k = a.slice(2); const v = rest[i + 1]; if (v != null && !v.startsWith('--')) { flags[k] = v; i++ } else flags[k] = true } else pos.push(a)
}
const cfg = config()
const when = (iso) => (iso ? fmtLocal(new Date(iso), cfg.timezone) : 'unscheduled')
const fail = (m) => { console.error(m); process.exit(1) }
const saveLedger = (l) => saveData('ledger', l)

const C = {
  compose() {
    const r = composeAll({ dry: Boolean(flags.dry) })
    console.log(`${r.total} reels: ${r.created} new, ${r.changed} changed, ${r.same} unchanged${flags.dry ? ' (dry run)' : ''}`)
    const plan = loadPlan(); savePlan(schedule(plan))
    C.lint()
  },

  lint() {
    const ids = pos.length ? pos : specIds()
    let bad = 0, warn = 0
    for (const id of ids) {
      const r = lintSpec(loadSpec(id))
      if (r.errors.length || (flags.verbose && r.warnings.length)) {
        console.log(`${id}  ${r.seconds}s`)
        r.errors.forEach((e) => console.log('  x ' + e))
        if (flags.verbose) r.warnings.forEach((w) => console.log('  ~ ' + w))
      }
      bad += r.errors.length ? 1 : 0; warn += r.warnings.length
    }
    console.log(`lint: ${ids.length} reels, ${bad} with errors, ${warn} warnings${warn && !flags.verbose ? ' (--verbose to list)' : ''}`)
    if (bad) process.exitCode = 1
  },

  status() {
    const specs = allSpecs()
    const st = { ok: 0, stale: 0, missing: 0 }
    for (const s of specs) st[renderState(s)]++
    const l = ledger(), plan = loadPlan()
    const learnt = loadData('learnings', null)
    const t = totals()
    console.log(`TabiPlanner trial reels\n`)
    console.log(`  scripts   ${specs.length}`)
    console.log(`  rendered  ${st.ok}${st.stale ? `  (${st.stale} out of date)` : ''}`)
    console.log(`  posted    ${l.posts.length}`)
    console.log(`  views     ${t.views.toLocaleString('en-GB')}`)
    console.log(`  installs  ${t.installs}   Pro ${t.pro}`)
    console.log(`\nup next (${cfg.timezone})`)
    for (const n of upNext(plan, 5)) console.log(`  ${n.id}  ${when(n.at).padEnd(22)} ${loadSpec(n.id).hook.line}`)
    if (learnt?.lines?.length) { console.log('\nlearned'); for (const x of learnt.lines.slice(0, 5)) console.log('  ' + x.text) }
  },

  plan() {
    const plan = loadPlan()
    if (flags['per-day']) console.log('set perDay in marketing/config.json to change the daily count')
    savePlan(schedule(plan, { start: flags.start }))
    const first = upNext(plan, 1)[0], all = Object.values(plan.schedule).sort()
    console.log(`${Object.keys(plan.schedule).length} reels scheduled, ${plan.slots.length} a day at ${plan.slots.join(', ')} (${plan.timezone})`)
    if (first) console.log(`first ${first.id} ${when(first.at)}, last ${when(all[all.length - 1])}`)
  },

  next() {
    const plan = loadPlan()
    for (const n of upNext(plan, Number(pos[0] || 10))) {
      const s = loadSpec(n.id)
      console.log(`${n.id}  ${when(n.at).padEnd(22)} ${renderState(s).padEnd(8)} ${s.hook.family.padEnd(12)} ${s.hook.line}`)
    }
  },

  render() {
    const args = [join(P.root, 'render', 'render.mjs'), ...process.argv.slice(3)]
    const r = spawnSync(process.execPath, args, { stdio: 'inherit' })
    process.exitCode = r.status
  },

  /** Reels whose slot has come, one per line (used by the GitHub workflow). */
  due() {
    for (const id of due(loadPlan())) console.log(id)
  },

  caption() {
    const s = loadSpec(pos[0] || fail('which reel?'))
    console.log(fullCaption(s))
  },

  async post() {
    const plan = loadPlan()
    const id = flags.due ? due(plan)[0] : pos[0]
    if (!id) return console.log(flags.due ? 'nothing due' : 'which reel? reels post r005, or reels post --due')
    if (ledger().posts.some((p) => p.id === id)) return console.log(`${id} is already posted`)
    const spec = loadSpec(id)
    const l = lintSpec(spec)
    if (l.errors.length) fail(`${id} fails lint:\n  ${l.errors.join('\n  ')}`)
    const { client } = await import('../lib/instagram.mjs')
    const ig = flags.dry ? null : client()   // fail early if Instagram is not connected
    if (renderState(spec) !== 'ok') {
      console.log(`rendering ${id} first`)
      const r = spawnSync(process.execPath, [join(P.root, 'render', 'render.mjs'), id], { stdio: 'inherit' })
      if (r.status) fail('render failed')
    }
    const fresh = loadSpec(id)
    const caption = fullCaption(fresh)
    const thumb = Math.round((fresh.render?.coverAt ?? 2) * 1000)
    const trial = !flags['no-trial']
    if (flags.dry) {
      console.log(`would post ${id} as ${trial ? `a trial reel (graduation ${cfg.graduation})` : 'a normal reel'}\n  video ${videoFile(id)}\n  cover at ${thumb}ms\n\n${caption}`)
      return
    }
    console.log(`${id}: creating container`)
    const c = await ig.createTrialReel({ caption, thumbOffsetMs: thumb, trial })
    console.log(`${id}: uploading ${videoFile(id)}`)
    await ig.upload(c, videoFile(id))
    await ig.waitReady(c.id)
    const pub = await ig.publish(c.id)
    const m = await ig.media(pub.id).catch(() => ({}))
    const led = ledger()
    led.posts.push({ id, mediaId: pub.id, containerId: c.id, permalink: m.permalink || null, postedAt: m.timestamp ? new Date(m.timestamp).toISOString() : new Date().toISOString(), trial, graduation: trial ? cfg.graduation : null, via: 'api', insights: [] })
    saveLedger(led)
    console.log(`${id}: posted ${m.permalink || pub.id}`)
  },

  posted() {
    const id = pos[0] || fail('which reel? reels posted r005 [--at 2027-01-03T19:30] [--url https://www.instagram.com/reel/...]')
    loadSpec(id)
    const led = ledger()
    if (led.posts.some((p) => p.id === id)) return console.log(`${id} is already recorded`)
    led.posts.push({ id, mediaId: flags.media || null, permalink: flags.url || null, postedAt: new Date(flags.at || Date.now()).toISOString(), trial: !flags['no-trial'], via: 'manual', insights: [] })
    saveLedger(led)
    savePlan(schedule(loadPlan()))
    console.log(`${id} recorded as posted. Add views later with: reels views ${id} <views>`)
  },

  views() {
    const [id, v] = pos
    if (!id || v == null) fail('reels views r005 1234 [--likes n --comments n --shares n --saves n]')
    const led = ledger()
    const p = led.posts.find((x) => x.id === id) || fail(`${id} is not recorded as posted (reels posted ${id})`)
    const snap = { at: new Date().toISOString(), views: Number(v) }
    for (const k of ['likes', 'comments', 'shares', 'saves', 'follows']) if (flags[k] != null) snap[k === 'saves' ? 'saved' : k] = Number(flags[k])
    p.insights.push(snap); p.latest = snap
    saveLedger(led)
    console.log(`${id}: ${v} views recorded`)
  },

  async insights() {
    const { client } = await import('../lib/instagram.mjs')
    const ig = client()
    const led = ledger()
    for (const p of led.posts) {
      if (!p.mediaId) continue
      const age = (Date.now() - Date.parse(p.postedAt)) / 864e5
      if (age > 45 && !flags.all) continue
      const m = await ig.insights(p.mediaId).catch((e) => { console.log(`  ${p.id}: ${e.message}`); return null })
      if (!m) continue
      const snap = { at: new Date().toISOString(), ...m }
      p.insights.push(snap); p.latest = snap
      console.log(`  ${p.id}  ${String(m.views ?? '?').padStart(7)} views  ${m.likes ?? 0} likes  ${m.shares ?? 0} shares`)
    }
    saveLedger(led)
    const acct = await ig.account().catch(() => null)
    if (acct) {
      const a = loadData('account', { username: null, days: {} })
      a.username = acct.username
      a.days[new Date().toISOString().slice(0, 10)] = { followers: acct.followers_count, media: acct.media_count }
      saveData('account', a)
      console.log(`  @${acct.username}: ${acct.followers_count} followers`)
    }
  },

  learn() {
    const r = learn()
    console.log(`scored ${r.scored} reels against a median of ${r.medianViews} views`)
    if (!r.scored) console.log('nothing old enough to judge yet: posts need a day of views')
    for (const x of r.lines) console.log('  learned: ' + x.text)
    if (r.reordered) console.log('queue re-ordered towards what works, with room left to test the rest')
  },

  async research() {
    const { client } = await import('../lib/instagram.mjs')
    const ig = client()
    const tags = String(flags.tags || cfg.research?.tags?.join(',') || 'japantravel,japanitinerary,tokyotravel').split(',').filter(Boolean)
    const accounts = String(flags.accounts || cfg.research?.accounts?.join(',') || '').split(',').filter(Boolean)
    const out = { at: new Date().toISOString(), tags: {}, accounts: {}, outliers: [] }
    for (const t of tags) {
      try {
        const media = (await ig.hashtagTop(t)).filter((m) => m.media_product_type === 'REELS' || m.media_type === 'VIDEO')
        out.tags[t] = media
        const eng = media.map((m) => (m.like_count || 0) + 3 * (m.comments_count || 0)).sort((a, b) => a - b)
        const cut = eng[Math.floor(eng.length * 0.8)] || 0
        for (const m of media) if ((m.like_count || 0) + 3 * (m.comments_count || 0) >= cut) out.outliers.push({ from: '#' + t, permalink: m.permalink, likes: m.like_count, comments: m.comments_count, firstLine: (m.caption || '').split('\n')[0].slice(0, 140) })
      } catch (e) { console.log(`#${t}: ${e.message}`) }
    }
    for (const a of accounts) {
      try {
        const d = await ig.discover(a)
        const media = (d.media?.data || []).filter((m) => m.media_product_type === 'REELS')
        out.accounts[a] = { followers: d.followers_count, media }
        const likes = media.map((m) => m.like_count || 0).sort((x, y) => x - y)
        const med = likes[likes.length >> 1] || 1
        for (const m of media) if ((m.like_count || 0) / med >= 3) out.outliers.push({ from: '@' + a, x: Number(((m.like_count || 0) / med).toFixed(1)), permalink: m.permalink, likes: m.like_count, comments: m.comments_count, firstLine: (m.caption || '').split('\n')[0].slice(0, 140) })
      } catch (e) { console.log(`@${a}: ${e.message}`) }
    }
    saveData('research', out)
    console.log(`${out.outliers.length} outliers saved to data/research.json`)
    for (const o of out.outliers.slice(0, 15)) console.log(`  ${o.from.padEnd(18)} ${o.x ? o.x + 'x ' : ''}${o.likes} likes  ${o.firstLine}`)
  },

  funnel() {
    const sub = pos[0]
    if (sub === 'import') {
      const r = importCSV(pos[1] || fail('reels funnel import <file.csv>'), { filter: flags.filter })
      console.log(`imported ${r.rows} days`, r.matched)
    } else if (sub === 'add') {
      const day = pos[1] || fail('reels funnel add YYYY-MM-DD --installs 4 [--visits 30] [--pro 1]')
      console.log(day, addDay(day, flags))
    }
    const t = totals()
    const pct = (x) => (x == null ? '-' : (x * 100).toFixed(2) + '%')
    console.log(`views ${t.views}  ->  visits ${t.visits}  ->  installs ${t.installs}  ->  Pro ${t.pro}`)
    console.log(`view to install ${pct(t.viewToInstall)}, install to Pro ${pct(t.installToPro)}`)
    const per = Object.entries(attribute()).sort((a, b) => b[1].installs - a[1].installs).slice(0, 8)
    if (per.length) { console.log('estimated installs by reel'); for (const [id, e] of per) console.log(`  ${id}  ${e.installs} installs  ${e.pro} Pro`) }
  },

  async dashboard() {
    const { buildDashboard, buildHub } = await import('../lib/dashboard.mjs')
    console.log(flags.hub ? await buildHub() : await buildDashboard({ demo: Boolean(flags.demo) }))
  },
}

if (!C[cmd]) { console.log(`unknown command ${cmd}. Commands: ${Object.keys(C).join(', ')}`); process.exit(1) }
try {
  await C[cmd]()
} catch (e) {
  console.error(e.message)
  process.exitCode = 1
}
