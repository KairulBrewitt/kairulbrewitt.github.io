/**
 * Paths, loaders and small shared helpers for the reels toolkit.
 * Everything the toolkit knows lives in plain JSON under strategy/, reels/ and
 * data/, so Claude (and you) can read and edit it directly.
 */
import { readFileSync, writeFileSync, existsSync, readdirSync, mkdirSync } from 'node:fs'
import { join, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createHash } from 'node:crypto'

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
export const P = {
  root: ROOT,
  strategy: join(ROOT, 'strategy'),
  specs: join(ROOT, 'reels', 'specs'),
  out: join(ROOT, 'out'),
  reelsOut: join(ROOT, 'out', 'reels'),
  data: join(ROOT, 'data'),
  manifest: join(ROOT, 'assets', 'app', 'manifest.json'),
  config: join(ROOT, 'config.json'),
}

export const readJSON = (p, fallback) => {
  if (!existsSync(p)) {
    if (fallback !== undefined) return structuredClone(fallback)
    throw new Error(`missing ${p}`)
  }
  return JSON.parse(readFileSync(p, 'utf8'))
}
export const writeJSON = (p, v) => {
  mkdirSync(dirname(p), { recursive: true })
  writeFileSync(p, JSON.stringify(v, null, 2) + '\n')
}

export const strategy = (name) => readJSON(join(P.strategy, `${name}.json`))
export const dataFile = (name) => join(P.data, `${name}.json`)
export const loadData = (name, fallback) => readJSON(dataFile(name), fallback)
export const saveData = (name, v) => writeJSON(dataFile(name), v)

export const DEFAULT_CONFIG = {
  timezone: 'auto',
  perDay: 3,
  slots: ['07:30', '12:30', '19:30'],
  start: 'tomorrow',
  graduation: 'MANUAL',
  graphHost: 'graph.instagram.com',
  graphVersion: 'v23.0',
  attributionWindowDays: 3,
  landingUrl: 'https://kairulbrewitt.github.io/tabiplanner/',
}
export function config() {
  const c = { ...DEFAULT_CONFIG, ...readJSON(P.config, {}) }
  if (c.timezone === 'auto') c.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  return c
}

/** Reads marketing/.env (never committed) into process.env without overriding real env vars. */
export function loadEnv() {
  const f = join(ROOT, '.env')
  if (!existsSync(f)) return
  for (const line of readFileSync(f, 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/)
    if (!m || line.trim().startsWith('#')) continue
    const v = m[2].replace(/^(['"])(.*)\1$/, '$2')
    if (process.env[m[1]] == null) process.env[m[1]] = v
  }
}

export const specIds = () => (existsSync(P.specs) ? readdirSync(P.specs).filter((f) => /^r\d+\.json$/.test(f)).map((f) => f.slice(0, -5)).sort() : [])
export const specPath = (id) => join(P.specs, `${id}.json`)
export const loadSpec = (id) => readJSON(specPath(id))
export const saveSpec = (spec) => writeJSON(specPath(spec.id), spec)
export const allSpecs = () => specIds().map(loadSpec)

/** Content hash of everything that changes the video, so stale renders are spotted. */
export function videoHash(spec) {
  const { beats, theme, wordGap, tail, audio, capBottom } = spec
  return createHash('sha1').update(JSON.stringify({ beats, theme, wordGap, tail, audio, capBottom })).digest('hex').slice(0, 10)
}
export const videoFile = (id) => join(P.reelsOut, `${id}.mp4`)
export function renderState(spec) {
  if (!existsSync(videoFile(spec.id)) || !spec.render) return 'missing'
  return spec.render.stale || (spec.render.hash && spec.render.hash !== videoHash(spec)) ? 'stale' : 'ok'
}

export const words = (s) => String(s).trim().split(/\s+/).filter(Boolean)
export const norm = (s) => s.toLowerCase().replace(/[^a-z0-9¥$%]+/g, '')
export const pad3 = (n) => String(n).padStart(3, '0')

/** Wall clock in a time zone, as parts, without any dependency. */
export function zoned(date, tz) {
  const f = new Intl.DateTimeFormat('en-GB', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })
  const o = Object.fromEntries(f.formatToParts(date).filter((p) => p.type !== 'literal').map((p) => [p.type, Number(p.value)]))
  return o
}
/** The UTC instant for a wall clock time (y, m, d, hh, mm) in a time zone. */
export function fromZoned(y, m, d, hh, mm, tz) {
  let guess = Date.UTC(y, m - 1, d, hh, mm)
  for (let i = 0; i < 3; i++) {
    const z = zoned(new Date(guess), tz)
    const asUTC = Date.UTC(z.year, z.month - 1, z.day, z.hour, z.minute)
    guess += Date.UTC(y, m - 1, d, hh, mm) - asUTC
  }
  return new Date(guess)
}
export const fmtLocal = (date, tz, opts = {}) => new Intl.DateTimeFormat('en-GB', { timeZone: tz, weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', ...opts }).format(date)
