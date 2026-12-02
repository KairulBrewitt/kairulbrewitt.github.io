/**
 * The soundtrack, synthesised, so there is no licence question at all.
 *
 * Same idea as TabiPlanner's own intro music (src/ui/introSound.ts): a four
 * bar I V vi IV in D major with a rocking quaver arpeggio, which is where the
 * sense of travel comes from. On top of that, small sound cues placed on the
 * reel's own events: a flap clatter when a split-flap settles, a thud when a
 * hanko seal lands, a soft whoosh on every scene change.
 *
 * Instagram tip: trial reels often do better with a trending sound added in
 * the app. Post with this track, or mute it in the editor and add one.
 */

const SR = 48000

const N = {
  D2: 73.42, A1: 55.0, B1: 61.74, G1: 49.0, D3: 146.83, E3: 164.81, Fs3: 185.0, G3: 196.0, A3: 220.0, B3: 246.94,
  Cs4: 277.18, D4: 293.66, E4: 329.63, Fs4: 369.99, G4: 392.0, A4: 440.0, B4: 493.88, Cs5: 554.37, D5: 587.33, E5: 659.25, Fs5: 739.99,
}
// I V vi IV, voiced close so the pad moves by step
const CHORDS = [
  { bass: N.D2, pad: [N.D3, N.Fs3, N.A3], arp: [N.D4, N.Fs4, N.A4, N.D5] },
  { bass: N.A1, pad: [138.59, N.E3, N.A3], arp: [N.Cs4, N.E4, N.A4, N.Cs5] },
  { bass: N.B1, pad: [N.D3, N.Fs3, N.B3], arp: [N.B3, N.D4, N.Fs4, N.B4] },
  { bass: N.G1, pad: [N.D3, N.G3, N.B3], arp: [N.B3, N.D4, N.G4, N.B4] },
]
const ARP = [0, 1, 2, 3, 2, 1, 2, 1]

function rng(seed) {
  let s = seed >>> 0
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296 }
}

export function synth(total, events = [], { bpm = 100, music = 1, sfx = 1, seed = 7 } = {}) {
  const len = Math.ceil((total + 0.05) * SR)
  const L = new Float32Array(len), R = new Float32Array(len)
  const rand = rng(seed)
  const beat = 60 / bpm, bar = beat * 4

  const add = (i, l, r = l) => { if (i >= 0 && i < len) { L[i] += l; R[i] += r } }

  // ---------------------------------------------------------------- music
  if (music > 0) {
    const bars = Math.ceil(total / bar) + 1
    for (let b = 0; b < bars; b++) {
      const c = CHORDS[b % 4]
      const t0 = b * bar
      // pad, slow attack, one bar long with overlap
      for (const f of c.pad) {
        const start = Math.floor(t0 * SR), n = Math.floor((bar + 0.4) * SR)
        for (let k = 0; k < n; k++) {
          const t = k / SR
          const env = Math.min(1, t / 0.35) * Math.min(1, (bar + 0.4 - t) / 0.4)
          const v = (Math.sin(2 * Math.PI * f * t) + 0.5 * Math.sin(2 * Math.PI * f * 1.003 * t) + 0.18 * Math.sin(2 * Math.PI * f * 2 * t)) * 0.018 * env * music
          add(start + k, v, v)
        }
      }
      // bass on 1 and 3
      for (const off of [0, 2]) {
        const start = Math.floor((t0 + off * beat) * SR), n = Math.floor(beat * 1.8 * SR)
        for (let k = 0; k < n; k++) {
          const t = k / SR
          const env = Math.exp(-t * 2.2) * Math.min(1, t / 0.01)
          const v = (Math.sin(2 * Math.PI * c.bass * 2 * t) + 0.35 * Math.sin(2 * Math.PI * c.bass * 4 * t)) * 0.09 * env * music
          add(start + k, v, v)
        }
      }
      // arpeggio, quavers, panned left and right in turn
      for (let q = 0; q < 8; q++) {
        const f = c.arp[ARP[q]]
        const start = Math.floor((t0 + q * beat / 2) * SR), n = Math.floor(0.5 * SR)
        const pan = q % 2 ? 0.35 : -0.35
        for (let k = 0; k < n; k++) {
          const t = k / SR
          const env = Math.exp(-t * 7) * Math.min(1, t / 0.004)
          const v = (Math.sin(2 * Math.PI * f * t) + 0.25 * Math.sin(2 * Math.PI * f * 3 * t) * Math.exp(-t * 14)) * 0.05 * env * music
          add(start + k, v * (1 - pan), v * (1 + pan))
        }
      }
      // soft kick on every beat after the first bar, and a hat on the offbeat
      if (b >= 1) {
        for (let q = 0; q < 4; q++) {
          const start = Math.floor((t0 + q * beat) * SR), n = Math.floor(0.22 * SR)
          let ph = 0
          for (let k = 0; k < n; k++) {
            const t = k / SR
            const f = 45 + 85 * Math.exp(-t * 30)
            ph += 2 * Math.PI * f / SR
            const v = Math.sin(ph) * Math.exp(-t * 16) * 0.16 * music
            add(start + k, v, v)
          }
          const hs = Math.floor((t0 + q * beat + beat / 2) * SR), hn = Math.floor(0.05 * SR)
          let prev = 0
          for (let k = 0; k < hn; k++) {
            const w = rand() * 2 - 1
            const hp = w - prev; prev = w
            const v = hp * Math.exp(-k / SR * 70) * 0.012 * music
            add(hs + k, v * 0.8, v * 1.2)
          }
        }
      }
    }
  }

  // ----------------------------------------------------------------- cues
  const cue = {
    whoosh(i) {
      const n = Math.floor(0.42 * SR)
      let lp = 0
      for (let k = 0; k < n; k++) {
        const t = k / SR
        const env = Math.sin(Math.PI * Math.min(1, t / 0.42)) ** 2
        const a = 0.02 + 0.25 * env
        lp += a * ((rand() * 2 - 1) - lp)
        const v = lp * env * 0.22
        add(i + k, v * (1 - t), v * (0.4 + t))
      }
    },
    stamp(i) {
      const n = Math.floor(0.25 * SR)
      let ph = 0
      for (let k = 0; k < n; k++) {
        const t = k / SR
        ph += 2 * Math.PI * (70 + 60 * Math.exp(-t * 40)) / SR
        const v = Math.sin(ph) * Math.exp(-t * 22) * 0.5 + (rand() * 2 - 1) * Math.exp(-t * 120) * 0.12
        add(i + k, v)
      }
    },
    flap(i) {
      for (let c = 0; c < 7; c++) {
        const s = i + Math.floor(c * 0.026 * SR), n = Math.floor(0.006 * SR)
        for (let k = 0; k < n; k++) add(s + k, (rand() * 2 - 1) * Math.exp(-k / n * 4) * 0.14 * (1 - c / 9))
      }
    },
    pop(i) {
      const n = Math.floor(0.09 * SR)
      for (let k = 0; k < n; k++) { const t = k / SR; add(i + k, Math.sin(2 * Math.PI * (900 - 2500 * t) * t) * Math.exp(-t * 45) * 0.08) }
    },
    key(i) {
      const n = Math.floor(0.012 * SR)
      for (let k = 0; k < n; k++) add(i + k, (rand() * 2 - 1) * Math.exp(-k / n * 5) * 0.07)
    },
    tap(i) {
      const n = Math.floor(0.03 * SR)
      for (let k = 0; k < n; k++) { const t = k / SR; add(i + k, Math.sin(2 * Math.PI * 1400 * t) * Math.exp(-t * 160) * 0.06) }
    },
  }
  if (sfx > 0) for (const e of events) cue[e.kind]?.(Math.floor(e.t * SR))

  // ---------------------------------------------------------------- master
  const fadeOut = Math.floor(0.9 * SR)
  const out = Buffer.alloc(44 + len * 4)
  for (let i = 0; i < len; i++) {
    let g = Math.min(1, i / (0.04 * SR))
    if (i > len - fadeOut) g *= (len - i) / fadeOut
    const l = Math.tanh(L[i] * 1.4) * g, r = Math.tanh(R[i] * 1.4) * g
    out.writeInt16LE(Math.round(l * 32000), 44 + i * 4)
    out.writeInt16LE(Math.round(r * 32000), 46 + i * 4)
  }
  // WAV header
  out.write('RIFF', 0); out.writeUInt32LE(36 + len * 4, 4); out.write('WAVE', 8)
  out.write('fmt ', 12); out.writeUInt32LE(16, 16); out.writeUInt16LE(1, 20); out.writeUInt16LE(2, 22)
  out.writeUInt32LE(SR, 24); out.writeUInt32LE(SR * 4, 28); out.writeUInt16LE(4, 32); out.writeUInt16LE(16, 34)
  out.write('data', 36); out.writeUInt32LE(len * 4, 40)
  return out
}
