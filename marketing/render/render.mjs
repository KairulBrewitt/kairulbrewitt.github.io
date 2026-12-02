/**
 * Renders reel specs to 1080x1920 MP4s, ready for Instagram.
 *
 *   node render/render.mjs r001 r002        those reels
 *   node render/render.mjs --all            every spec in reels/specs
 *   node render/render.mjs --next 10        the next 10 queued without a video
 *   node render/render.mjs r001 --stills    a contact sheet only, for checking
 *   node render/render.mjs r001 --fps 24    lower frame rate, faster draft
 *
 * How: reel.html draws any moment of a reel as a pure function of time, so
 * Chromium steps through it frame by frame, each frame goes to ffmpeg as a
 * JPEG, and a synthesised soundtrack (audio.mjs) is muxed in. Output goes to
 * out/reels/<id>.mp4 plus a cover JPEG, and the spec is stamped with the
 * render date, duration and file size.
 */
import { createServer } from 'node:http'
import { spawn } from 'node:child_process'
import { readFileSync, writeFileSync, existsSync, mkdirSync, statSync, readdirSync, unlinkSync } from 'node:fs'
import { join, extname, dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'
import { launch } from '../lib/browser.mjs'
import { synth } from './audio.mjs'
import { videoHash, renderState, loadSpec } from '../lib/data.mjs'
import { loadPlan } from '../lib/plan.mjs'

const HERE = dirname(fileURLToPath(import.meta.url))
const ROOT = join(HERE, '..')
const SPECS = join(ROOT, 'reels', 'specs')
const OUT = join(ROOT, 'out', 'reels')
mkdirSync(OUT, { recursive: true })

const args = process.argv.slice(2)
const flag = (name) => args.includes(name)
const opt = (name, d) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : d }
const FPS = Number(opt('--fps', 30))

function listSpecs() {
  return existsSync(SPECS) ? readdirSync(SPECS).filter((f) => f.endsWith('.json')).map((f) => f.replace(/\.json$/, '')).sort() : []
}

let ids = args.filter((a, i) => !a.startsWith('--') && !(args[i - 1] || '').match(/^--(fps|next)$/))
if (flag('--all')) ids = listSpecs()
if (flag('--next')) {
  const n = Number(opt('--next', 5))
  // in posting order, anything never rendered or rendered from an older script
  ids = loadPlan().queue.filter((id) => existsSync(join(SPECS, `${id}.json`)) && renderState(loadSpec(id)) !== 'ok').slice(0, n)
}
if (!ids.length) { console.log('nothing to render. usage: node render/render.mjs r001 [r002 ...] | --all | --next 10'); process.exit(0) }

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml', '.woff2': 'font/woff2' }
const server = createServer((q, s) => {
  const p = join(ROOT, decodeURIComponent(q.url.split('?')[0]))
  if (!p.startsWith(ROOT) || !existsSync(p) || statSync(p).isDirectory()) { s.writeHead(404); return s.end() }
  s.writeHead(200, { 'content-type': TYPES[extname(p)] || 'application/octet-stream' })
  s.end(readFileSync(p))
})
await new Promise((r) => server.listen(0, '127.0.0.1', r))
const PORT = server.address().port

const browser = await launch()
const page = await browser.newPage({ viewport: { width: 1080, height: 1920 }, deviceScaleFactor: 1 })
page.on('pageerror', (e) => console.error('  page error:', e.message))

function ffmpeg(argv) {
  const p = spawn('ffmpeg', ['-hide_banner', '-loglevel', 'error', '-y', ...argv], { stdio: ['pipe', 'inherit', 'inherit'] })
  const done = new Promise((res, rej) => p.on('close', (c) => (c === 0 ? res() : rej(new Error('ffmpeg exited ' + c)))))
  return { p, done }
}

async function open(id) {
  const specPath = join(SPECS, `${id}.json`)
  if (!existsSync(specPath)) throw new Error(`no spec ${specPath}`)
  await page.goto(`http://127.0.0.1:${PORT}/render/reel.html?spec=reels/specs/${id}.json`)
  await page.waitForFunction('window.READY === true', null, { timeout: 30000 })
  return {
    specPath,
    total: await page.evaluate('window.REEL_TOTAL'),
    events: await page.evaluate('window.REEL_EVENTS'),
    beats: await page.evaluate('window.REEL_BEATS'),
  }
}

async function stills(id) {
  const { total } = await open(id)
  const n = 12
  const dir = join(tmpdir(), `stills-${id}`)
  mkdirSync(dir, { recursive: true })
  for (let i = 0; i < n; i++) {
    const t = (total * (i + 0.6)) / n
    await page.evaluate(`window.renderAt(${t})`)
    await page.screenshot({ path: join(dir, `s${String(i).padStart(2, '0')}.jpg`), type: 'jpeg', quality: 80 })
  }
  const sheet = join(OUT, `${id}-stills.jpg`)
  const ff = ffmpeg(['-framerate', '1', '-i', join(dir, 's%02d.jpg'), '-vf', 'scale=360:-1,tile=6x2', '-frames:v', '1', sheet])
  ff.p.stdin.end()
  await ff.done
  console.log(`  ${sheet}`)
}

async function render(id) {
  const t0 = Date.now()
  const { specPath, total, events, beats } = await open(id)
  const spec = JSON.parse(readFileSync(specPath, 'utf8'))
  const frames = Math.ceil(total * FPS)
  const wav = join(tmpdir(), `${id}.wav`)
  writeFileSync(wav, synth(total, events, spec.audio || {}))
  const out = join(OUT, `${id}.mp4`)
  const ff = ffmpeg([
    '-f', 'image2pipe', '-framerate', String(FPS), '-c:v', 'mjpeg', '-i', '-',
    '-i', wav,
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', '-profile:v', 'high',
    '-r', String(FPS), '-g', String(FPS * 2),
    // Reels plays loud; -16 LUFS keeps the track from sounding thin beside everything else.
    '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-c:a', 'aac', '-b:a', '192k', '-ar', '48000',
    '-shortest', '-movflags', '+faststart', out,
  ])
  let coverAt = spec.coverAt ?? Math.min(total - 0.1, (beats[0]?.start ?? 0) + (beats[0]?.dur ?? 2) * 0.85)
  for (let i = 0; i < frames; i++) {
    const t = i / FPS
    await page.evaluate(`window.renderAt(${t})`)
    const jpg = await page.screenshot({ type: 'jpeg', quality: 93 })
    if (!ff.p.stdin.write(jpg)) await new Promise((r) => ff.p.stdin.once('drain', r))
    if (i % (FPS * 5) === 0) process.stdout.write(`  ${id} ${Math.round((i / frames) * 100)}%\r`)
  }
  ff.p.stdin.end()
  await ff.done
  // the cover: the hook frame, which is what a trial reel lives or dies on
  await page.evaluate(`window.renderAt(${coverAt})`)
  await page.screenshot({ path: join(OUT, `${id}.jpg`), type: 'jpeg', quality: 88 })
  try { unlinkSync(wav) } catch { /* fine */ }

  const size = statSync(out).size
  spec.render = { hash: videoHash(spec), at: new Date().toISOString(), seconds: Number(total.toFixed(2)), fps: FPS, bytes: size, file: `out/reels/${id}.mp4`, cover: `out/reels/${id}.jpg`, coverAt: Number(coverAt.toFixed(2)) }
  writeFileSync(specPath, JSON.stringify(spec, null, 2) + '\n')
  console.log(`  ${id}.mp4  ${total.toFixed(1)}s  ${(size / 1e6).toFixed(1)}MB  in ${Math.round((Date.now() - t0) / 1000)}s`)
}

try {
  for (const id of ids) {
    if (flag('--stills')) await stills(id)
    else await render(id)
  }
} finally {
  await browser.close()
  server.close()
}
