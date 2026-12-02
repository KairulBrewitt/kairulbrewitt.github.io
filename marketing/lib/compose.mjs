/**
 * The script engine. Turns strategy/angles.json into reel specs:
 *
 *   hook beat (the hook line over the angle's opening scene)
 *   + the angle's body beats
 *   + an ending (plain, question or bio) over the CTA card
 *
 * 25 angles x 4 hooks = 100 reels. Round k takes hook k of every angle, and the
 * angles are shuffled differently each round so consecutive posts differ in
 * both angle and hook family. Endings rotate so each one is tested evenly.
 *
 * Specs are rewritten only when their content changes; render metadata and
 * anything you added by hand (keys starting with "x") are kept.
 */
import { strategy, loadSpec, saveSpec, specIds, videoHash, words, pad3 } from './data.mjs'

export const PERSONA_FOR = {
  import: 'sheet-planner', 'import-preview': 'sheet-planner', 'laptop-grid': 'sheet-planner', versus: 'sheet-planner',
  export: 'sheet-planner', founder: 'sheet-planner', 'quick-add': 'sheet-planner',
  'booking-paste': 'first-timer', 'one-screen': 'first-timer', sakura: 'first-timer', 'day-one': 'first-timer',
  countdown: 'first-timer', shortlist: 'first-timer', costs: 'first-timer', safety: 'first-timer', 'buy-list': 'first-timer', themes: 'first-timer',
  merge: 'couple-planner', print: 'couple-planner',
  'no-account': 'privacy-minded', pricing: 'privacy-minded',
  offline: 'rural-explorer', places: 'rural-explorer', route: 'rural-explorer', calendar: 'rural-explorer',
}

/** Angle order for round r: a fixed permutation per round (7 is coprime with 25). */
export function roundOrder(n, r) {
  if (r === 0) return [...Array(n).keys()]
  const seen = new Set(), order = []
  for (let i = 0; i < n; i++) {
    let k = (i * 7 + r * 11) % n
    while (seen.has(k)) k = (k + 1) % n
    seen.add(k); order.push(k)
  }
  return order
}

export const hookLength = (say) => { const n = words(say).length; return n <= 6 ? 'short' : n <= 9 ? 'medium' : 'long' }
const openKind = (scene) => (scene.type === 'flap' ? 'number' : scene.type === 'phone' ? 'app' : scene.type === 'sheet' ? 'spreadsheet' : scene.type)

export function buildSpec({ angle, hook, hookIndex, ending, n, product, personaFor = PERSONA_FOR }) {
  const id = 'r' + pad3(n)
  const proClaims = angle.claims.filter((c) => product.claims.find((x) => x.id === c)?.tier === 'pro')
  const openScene = { ...(hook.scene || angle.open) }
  const hookBeat = { say: hook.say, hl: hook.hl || [], scene: openScene }
  if (openScene.type === 'flap' || openScene.type === 'board' || angle.theme === 'dark') hookBeat.theme = hook.theme || angle.theme
  // a body beat that continues the opening phone shot only makes sense if the hook used the angle's own opening
  // hook.drop removes body beats the hook already covers
  const body = angle.body.filter((_, i) => !(hook.drop || []).includes(i)).map((b) => structuredClone(b))
  if (hook.scene && body[0]?.scene?.continue) delete body[0].scene.continue

  const endBeat = {
    say: ending.say, hl: ending.hl || [],
    scene: { type: 'cta', line: angle.ctaLine, ...(proClaims.length ? { fine: 'Shown: TabiPlanner Pro features. The app itself is free.' } : {}) },
  }
  const beats = [hookBeat, ...body, endBeat]
  // the CTA sits on the light background unless the whole angle is dark
  if (angle.theme === 'dark') endBeat.theme = 'dark'
  else endBeat.theme = 'light'

  const lines = [angle.caption]
  if (proClaims.length && !/\bPro\b/.test(angle.caption)) lines.push('Some features shown are part of TabiPlanner Pro, a single one time payment.')
  lines.push(ending.id === 'question' ? `${ending.say} Tell me how you plan in the comments.` : 'Free on Google Play. The link is in my bio.')
  const caption = lines.join('\n\n')

  return {
    id,
    title: `${angle.name}: ${hook.say}`,
    angle: angle.id,
    persona: personaFor[angle.id] || null,
    hook: { family: hook.family, line: hook.say, index: hookIndex },
    ending: ending.id,
    features: {
      angle: angle.id,
      family: hook.family,
      ending: ending.id,
      open: openKind(openScene),
      hookLength: hookLength(hook.say),
      theme: hookBeat.theme || angle.theme || 'light',
      pro: proClaims.length ? 'pro' : 'free',
    },
    claims: angle.claims,
    theme: angle.theme === 'dark' ? 'dark' : 'light',
    beats,
    caption,
    hashtags: angle.hashtags.slice(0, 5),
  }
}

/** Every (angle, hook) pair, in posting order, numbered from 1. */
export function plan100() {
  const { angles } = strategy('angles')
  const hooks = strategy('hooks')
  const product = strategy('product')
  const endings = hooks.endings
  const rounds = Math.max(...angles.map((a) => a.hooks.length))
  const out = []
  for (let r = 0; r < rounds; r++) {
    for (const ai of roundOrder(angles.length, r)) {
      const angle = angles[ai]
      const hook = angle.hooks[r]
      if (!hook) continue
      const n = out.length + 1
      const ending = endings[(ai + r) % endings.length]
      out.push(buildSpec({ angle, hook, hookIndex: r, ending, n, product }))
    }
  }
  return out
}

/** Writes specs, keeping render stamps and hand-added "x*" keys. Returns counts. */
export function composeAll({ dry = false } = {}) {
  const specs = plan100()
  const existing = new Set(specIds())
  let created = 0, changed = 0, same = 0
  for (const s of specs) {
    if (existing.has(s.id)) {
      const old = loadSpec(s.id)
      for (const k of Object.keys(old)) if (k.startsWith('x') || k === 'render' || k === 'posted') s[k] = old[k]
      const before = JSON.stringify({ ...old, render: undefined })
      const after = JSON.stringify({ ...s, render: undefined })
      if (before === after) { same++; continue }
      if (old.render && videoHash(old) !== videoHash(s)) s.render = { ...old.render, stale: true }
      changed++
    } else created++
    if (!dry) saveSpec(s)
  }
  return { total: specs.length, created, changed, same }
}
