/**
 * Checks a reel spec against the house style and the honesty rules before it
 * can be rendered or posted. Errors block; warnings are worth a look.
 *
 *  - no dashes, no emoji, none of the giveaway words
 *  - nothing from product.json's neverSay list (a viewer could catch it out)
 *  - every Pro feature is labelled Pro, on screen and in the caption
 *  - hook under 12 words, highlighted words actually in the line
 *  - every screenshot and measured box exists
 *  - Instagram limits: caption length, hashtag count
 */
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { strategy, readJSON, P, words, norm } from './data.mjs'

const DASH = /[‒–—―]|\s-\s|\s--\s/
const EMOJI = /\p{Extended_Pictographic}/u
const NEGATION = /\b(no|not|never|without|zero|nor|isn't|doesn't|don't)\b[^.]{0,30}$/i

let manifest = null
const boxExists = (ref) => {
  if (!ref || Array.isArray(ref) || typeof ref !== 'string') return true
  manifest ||= readJSON(P.manifest, {})
  const [shot, key] = ref.split('.')
  return Boolean(manifest[shot]?.boxes?.[key])
}
const shotExists = (name) => existsSync(join(P.root, 'assets', 'app', `${name}.png`))

/** All the text a viewer will read: spoken lines, on-screen labels, caption. */
function texts(spec) {
  const out = []
  spec.beats.forEach((b, i) => {
    out.push({ where: `beat ${i + 1}`, text: b.say })
    const s = b.scene || {}
    for (const k of ['tag', 'label', 'kicker', 'title', 'line', 'fine', 'button', 'bio']) if (s[k]) out.push({ where: `beat ${i + 1} ${k}`, text: String(s[k]) })
    for (const l of s.lines || []) out.push({ where: `beat ${i + 1} lines`, text: typeof l === 'string' ? l : l.text })
    for (const it of s.items || []) out.push({ where: `beat ${i + 1} items`, text: typeof it === 'string' ? it : [it.text, it.sub].filter(Boolean).join(' ') })
    for (const r of s.rows || []) out.push({ where: `beat ${i + 1} rows`, text: r.join(' ') })
    for (const side of ['a', 'b']) if (s[side]) out.push({ where: `beat ${i + 1} ${side}`, text: [s[side].title, ...s[side].items].join(' ') })
  })
  out.push({ where: 'caption', text: spec.caption || '' })
  return out
}

export function lintSpec(spec) {
  const product = strategy('product')
  const errors = [], warnings = []
  const E = (m) => errors.push(m), Wn = (m) => warnings.push(m)
  const all = texts(spec)

  for (const { where, text } of all) {
    if (DASH.test(text)) E(`${where}: dash in "${text.slice(0, 60)}"`)
    if (EMOJI.test(text)) E(`${where}: emoji`)
    for (const w of product.houseStyle.bannedWords) if (new RegExp(`\\b${w}\\b`, 'i').test(text)) E(`${where}: banned word "${w}"`)
    for (const n of product.neverSay) {
      const re = new RegExp(n.pattern, 'gi')
      let m
      while ((m = re.exec(text))) {
        if (n.allowNegated && NEGATION.test(text.slice(0, m.index))) continue
        E(`${where}: never say /${n.pattern}/ (${n.why})`)
        break
      }
    }
  }

  // Pro features are always labelled
  const proClaims = (spec.claims || []).filter((c) => product.claims.find((x) => x.id === c)?.tier === 'pro')
  if (proClaims.length) {
    const screen = all.filter((t) => t.where !== 'caption').map((t) => t.text).join(' ')
    if (!/\bPro\b/.test(screen)) E(`shows Pro features (${proClaims.join(', ')}) but never says Pro on screen`)
    if (!/\bPro\b/.test(spec.caption || '')) E('Pro features shown but the caption does not say Pro')
  }
  for (const c of spec.claims || []) if (!product.claims.find((x) => x.id === c)) E(`unknown claim "${c}"`)

  // hook
  const hook = spec.beats[0]
  const n = words(hook.say).length
  if (n > 12) E(`hook is ${n} words; keep it under 12`)
  else if (n > 10) Wn(`hook is ${n} words`)

  // highlights must point at real words
  spec.beats.forEach((b, i) => {
    const have = new Set(words(b.say).map(norm))
    for (const h of b.hl || []) for (const w of words(h)) if (!have.has(norm(w))) Wn(`beat ${i + 1}: highlight "${w}" is not in the line`)
    if (words(b.say).length > 16) Wn(`beat ${i + 1}: ${words(b.say).length} words is a lot to read`)
  })

  // assets
  spec.beats.forEach((b, i) => {
    const s = b.scene || {}
    for (const name of [s.shot, ...(s.frames || []), s.after].filter(Boolean)) if (!shotExists(name)) E(`beat ${i + 1}: no screenshot "${name}"`)
    for (const ref of [s.box, s.focus].filter(Boolean)) if (!boxExists(ref)) E(`beat ${i + 1}: no measured box "${ref}"`)
  })
  if (spec.beats[spec.beats.length - 1].scene?.type !== 'cta') Wn('last beat is not the CTA card')

  // Instagram
  const full = [spec.caption, (spec.hashtags || []).map((h) => '#' + h).join(' ')].join('\n\n')
  if (full.length > 2200) E(`caption is ${full.length} characters (Instagram allows 2,200)`)
  if ((spec.hashtags || []).length > 5) Wn(`${spec.hashtags.length} hashtags; Instagram now caps posts at 5`)
  for (const h of spec.hashtags || []) if (!/^[a-z0-9_]+$/i.test(h)) E(`hashtag "${h}" has characters Instagram will cut`)

  // length: the renderer's own timing rule
  const secs = spec.beats.reduce((t, b) => t + (b.dur || Math.max(2, words(b.say).length * (spec.wordGap || 0.25) + 1, b.scene?.min || 0)), 0) + (spec.tail ?? 0.6)
  if (secs > 45) Wn(`about ${secs.toFixed(0)}s long; trial reels do best short`)
  if (secs < 8) Wn(`only ${secs.toFixed(0)}s long`)
  return { id: spec.id, errors, warnings, seconds: Number(secs.toFixed(1)) }
}
