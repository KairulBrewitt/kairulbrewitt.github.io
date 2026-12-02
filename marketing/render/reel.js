/*
 * The reel engine. Everything on screen is a pure function of time:
 * window.renderAt(t) puts every element exactly where it belongs at t seconds,
 * so the renderer can step frame by frame and get the same video every time.
 *
 * A reel is a list of beats. A beat is one spoken line (the caption) over one
 * scene. Consecutive beats can share a scene with `continue: true`, which is
 * how the camera moves across a single phone screen while the lines change.
 */
(() => {
  const W = 1080, H = 1920
  const B = 14                 // phone bezel
  const SW = 640               // phone screen width in the reel
  const K = SW / 412           // app CSS px to reel px
  const SCREEN_H = 2399 / 1080 * SW
  const SB = 56                // the phone status bar drawn above the app

  const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x))
  const lerp = (a, b, t) => a + (b - a) * t
  const E = {
    out: (t) => 1 - Math.pow(1 - t, 3),
    in: (t) => t * t * t,
    inOut: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
    back: (t) => { const c1 = 1.5, c3 = c1 + 1; return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2) },
  }
  const prog = (t, start, dur) => clamp((t - start) / dur)
  const hash = (a, b) => { let h = (a * 374761393 + b * 668265263) | 0; h = (h ^ (h >>> 13)) * 1274126177; return ((h ^ (h >>> 16)) >>> 0) / 4294967295 }
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e }
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
  const ASSET = (name) => (name.includes('/') ? name : `../assets/app/${name}.png`)

  const spec = window.REEL
  /** "import.preview" -> [x, y, w, h] from the capture manifest; arrays pass through. */
  const boxOf = (v) => {
    if (!v || Array.isArray(v)) return v
    const [shot, key] = String(v).split('.')
    const b = window.APP_BOXES?.[shot]?.boxes?.[key]
    if (!b) console.warn('no measured box', v)
    return b || null
  }
  const centre = (v) => {
    if (!v) return v
    if (typeof v === 'string') { const b = boxOf(v); return b ? [b[0] + b[2] / 2, b[1] + b[3] / 2] : null }
    return v.length === 4 ? [v[0] + v[2] / 2, v[1] + v[3] / 2] : v
  }
  const root = document.getElementById('reel')
  const events = []            // sound cues for the audio track

  /* ------------------------------------------------------------ timeline */
  const WORD = spec.wordGap || 0.25
  let t0 = 0
  const beats = spec.beats.map((b, i) => {
    const words = b.say.trim().split(/\s+/)
    const need = words.length * WORD + 1.0
    const min = (b.scene && b.scene.min) || 0
    const dur = b.dur || Math.max(2.0, need, min)
    const beat = { ...b, i, words, start: t0, dur, theme: b.theme || spec.theme || 'light' }
    t0 += dur
    return beat
  })
  const TOTAL = t0 + (spec.tail ?? 0.6)

  /* ---------------------------------------------------------- background */
  const bgL = el('div', 'bg light'), bgD = el('div', 'bg dark')
  root.append(bgL, bgD)
  const themeAt = (t) => {
    // Cross-fade 0.35s into each beat's theme.
    let w = beats[0].theme === 'dark' ? 1 : 0
    for (const b of beats) {
      if (t < b.start) break
      const target = b.theme === 'dark' ? 1 : 0
      w = lerp(w, target, E.inOut(prog(t, b.start - 0.1, 0.35)))
    }
    return w
  }

  /* -------------------------------------------------------------- captions */
  const norm = (s) => s.toLowerCase().replace(/[^a-z0-9¥$%]+/g, '')
  for (const b of beats) {
    const cap = el('div', `cap ${b.theme}`)
    const hlWords = new Set((b.hl || []).flatMap((p) => p.split(/\s+/).map(norm)))
    const softWords = new Set((b.soft || []).flatMap((p) => p.split(/\s+/).map(norm)))
    const gap = Math.min(WORD, (b.dur * 0.72) / b.words.length)
    b.capEl = cap
    b.wordEls = []
    b.sels = []
    // A run of highlighted words shares one selection box, like a text selection.
    // A small word ("the", "a", "on") is highlighted only as part of a run that
    // also holds a real word, so "Keep the grid for the laptop" does not light up every "the".
    const STOP = new Set(['the', 'a', 'an', 'on', 'in', 'to', 'of', 'my', 'your', 'it', 'is', 'for', 'and', 'you', 'i', 'at', 'by', 'as'])
    const cand = b.words.map((w) => hlWords.has(norm(w)))
    for (let j = 0; j < cand.length;) {
      if (!cand[j]) { j++; continue }
      let k = j
      while (k < cand.length && cand[k]) k++
      if (b.words.slice(j, k).every((w) => STOP.has(norm(w)))) for (let q = j; q < k; q++) cand[q] = false
      j = k
    }
    let group = null
    b.words.forEach((w, j) => {
      const isHl = cand[j]
      const s = el('span', 'w' + (isHl ? ' hl' : '') + (softWords.has(norm(w)) ? ' soft' : ''), esc(w))
      const at = b.start + 0.1 + j * gap
      if (isHl && b.box !== false) {
        if (!group) {
          group = { g: el('span', 'grp'), sel: el('span', 'sel', '<i></i><i></i><i></i><i></i>'), at, until: at }
          group.g.append(group.sel)
          cap.append(group.g)
          b.sels.push(group)
        }
        group.g.append(s)
        group.until = at
      } else {
        group = null
        cap.append(s)
      }
      b.wordEls.push({ s, at })
    })
    if (b.capTop) cap.style.top = b.capTop + 'px'
    root.append(cap)
  }

  function drawCaptions(t) {
    for (let i = 0; i < beats.length; i++) {
      const b = beats[i]
      const next = beats[i + 1]
      const out = next ? E.in(prog(t, next.start - 0.02, 0.16)) : 0
      const visible = t >= b.start - 0.05 && out < 1
      b.capEl.style.display = visible ? 'flex' : 'none'
      if (!visible) continue
      b.capEl.style.opacity = String(1 - out)
      b.capEl.style.transform = `translateY(${-out * 24}px)`
      for (const w of b.wordEls) {
        const p = E.out(prog(t, w.at, 0.24))
        w.s.style.opacity = String(p)
        w.s.style.transform = `translateY(${(1 - p) * 26}px) scale(${0.96 + 0.04 * p})`
        w.s.style.filter = p < 1 ? `blur(${(1 - p) * 6}px)` : 'none'
      }
      for (const g of b.sels) {
        const q = E.out(prog(t, g.at + 0.1, Math.max(0.3, g.until - g.at + 0.25)))
        g.sel.style.transform = `scaleX(${q})`
        g.sel.style.opacity = String(Math.min(1, q * 3))
      }
    }
  }

  /* --------------------------------------------------------------- scenes */
  const shots = []
  for (const b of beats) {
    const sc = b.scene || { type: 'none' }
    if (sc.continue && shots.length) {
      const s = shots[shots.length - 1]
      s.beats.push(b)
    } else {
      shots.push({ type: sc.type, params: sc, beats: [b], start: b.start })
    }
  }
  for (const s of shots) {
    const last = s.beats[s.beats.length - 1]
    s.end = last.start + last.dur
    s.local = s.beats.map((b) => ({ ...(b.scene || {}), start: b.start - s.start, dur: b.dur, theme: b.theme }))
  }

  /** Phone camera: zoom about a point of the app screen, placed at (540, cy). */
  function camFor(c) {
    const z = c.zoom ?? (c.fit ? 0.86 : 1)
    if (!c.focus) {
      const top = c.top ?? (c.fit ? 590 : 600)
      return { z, tx: 540 - z * (B + SW / 2), ty: top }
    }
    const [u, v] = centre(c.focus)
    const cy = c.cy ?? 1120
    return { z, tx: 540 - z * (B + u * K), ty: cy - z * (B + SB + v * K) }
  }

  const SCENES = {}

  SCENES.none = () => ({ el: el('div'), update() {} })

  SCENES.phone = (shot) => {
    const root = el('div', 'scene')
    const phone = el('div', 'phone')
    const screen = el('div', 'screen')
    const nosignal = shot.local.some((l) => l.status === 'nosignal')
    const night = shot.local.some((l) => /night/.test(l.shot || ''))
    const status = el('div', 'status' + (night ? ' night' : ''), `<span class="clock">${esc(shot.params.clock || '9:41')}</span>` +
      (nosignal
        ? '<svg width="40" height="26" viewBox="0 0 44 30"><rect x="2" y="20" width="6" height="8" rx="1" fill="#C9C0B0"/><rect x="12" y="14" width="6" height="14" rx="1" fill="#C9C0B0"/><rect x="22" y="8" width="6" height="20" rx="1" fill="#C9C0B0"/><rect x="32" y="2" width="6" height="26" rx="1" fill="#C9C0B0"/><line x1="2" y1="2" x2="42" y2="28" stroke="#E24A2B" stroke-width="4"/></svg><span class="ns">No service</span>'
        : '<svg width="40" height="26" viewBox="0 0 44 30"><rect x="2" y="20" width="6" height="8" rx="1" fill="currentColor"/><rect x="12" y="14" width="6" height="14" rx="1" fill="currentColor"/><rect x="22" y="8" width="6" height="20" rx="1" fill="currentColor"/><rect x="32" y="2" width="6" height="26" rx="1" fill="currentColor"/></svg>') +
      '<span class="bat"></span>')
    screen.append(el('div', 'notch'), status)
    const imgWrap = el('div')
    imgWrap.style.position = 'relative'
    screen.append(imgWrap)
    phone.append(screen)
    root.append(phone)
    // every image this shot will show, in order of first use
    const names = []
    for (const l of shot.local) {
      if (l.shot && !names.includes(l.shot)) names.push(l.shot)
      for (const f of l.frames || []) if (!names.includes(f)) names.push(f)
    }
    const imgs = {}
    names.forEach((n, idx) => {
      const im = el('img', idx ? 'flip' : '')
      im.src = ASSET(n)
      im.style.opacity = idx ? '0' : '1'
      imgWrap.append(im)
      imgs[n] = im
    })
    screen.style.height = SB + SCREEN_H + 'px'
    const box = el('div', 'box', '<i></i><i></i><i></i><i></i>')
    const tag = el('div', 'tag')
    const tap = el('div', 'tap')
    const dim = el('div', 'dim')
    root.append(dim, box, tag, tap)

    // effective state per beat (image and camera inherit, marks do not)
    let img = names[0], cam = shot.local[0]
    const st = shot.local.map((l) => {
      if (l.shot) img = l.shot
      if (l.zoom != null || l.focus || l.fit || l.top != null) cam = l
      return { ...l, img, cam: camFor(cam), box: boxOf(l.box), tagAt: centre(l.tagAt), tap: centre(l.tap) }
    })
    // flipbook timing, if any beat carries frames
    for (const s of st) if (s.frames) {
      s.flipStart = s.start + (s.flipDelay ?? 0.25)
      s.flipDur = s.flipDur ?? Math.max(0.8, s.dur - 0.9)
      s.frames.forEach((f, i) => events.push({ t: shot.start + s.flipStart + (i / s.frames.length) * s.flipDur, kind: 'key' }))
    }
    for (const s of st) if (s.tap) events.push({ t: shot.start + s.start + (s.tapAt ?? 0.5), kind: 'tap' })

    return {
      el: root,
      update(lt) {
        let k = 0
        for (let i = 0; i < st.length; i++) if (lt >= st[i].start) k = i
        const cur = st[k], prev = st[k - 1] || cur
        const m = E.inOut(prog(lt, cur.start, 0.8))
        const z = lerp(prev.cam.z, cur.cam.z, m), tx = lerp(prev.cam.tx, cur.cam.tx, m), ty = lerp(prev.cam.ty, cur.cam.ty, m)
        phone.style.transform = `translate(${tx}px, ${ty}px) scale(${z})`
        const map = (u, v) => [tx + z * (B + u * K), ty + z * (B + SB + v * K)]

        // which image is showing
        let showing = cur.img
        if (cur.frames) {
          const f = clamp((lt - cur.flipStart) / cur.flipDur, 0, 0.9999)
          showing = lt < cur.flipStart ? cur.frames[0] : cur.frames[Math.floor(f * cur.frames.length)]
          if (lt > cur.flipStart + cur.flipDur && cur.after) showing = cur.after
        }
        const fade = prev.img !== cur.img && !cur.frames ? E.out(prog(lt, cur.start, 0.25)) : 1
        for (const n of names) {
          let o = 0
          if (n === showing) o = fade
          else if (n === prev.img && fade < 1 && !cur.frames) o = 1
          imgs[n].style.opacity = String(o)
          imgs[n].style.zIndex = n === showing ? '2' : '1'
        }

        // highlight box
        if (cur.box) {
          const [x, y, w, h] = cur.box
          const [ax, ay] = map(x, y), [bx, by] = map(x + w, y + h)
          const p = E.out(prog(lt, cur.start + (cur.boxAt ?? 0.55), 0.35))
          box.style.display = 'block'
          box.style.left = ax - 8 + 'px'; box.style.top = ay - 8 + 'px'
          box.style.width = bx - ax + 16 + 'px'; box.style.height = by - ay + 16 + 'px'
          box.style.opacity = String(p)
          box.style.transform = `scale(${1.08 - 0.08 * p})`
          dim.style.background = cur.spot ? `rgba(20,31,53,${0.38 * p})` : 'transparent'
          if (cur.spot) {
            dim.style.clipPath = `polygon(0 0, 100% 0, 100% 100%, 0 100%, 0 ${ay - 8}px, ${ax - 8}px ${ay - 8}px, ${ax - 8}px ${by + 8}px, ${bx + 8}px ${by + 8}px, ${bx + 8}px ${ay - 8}px, 0 ${ay - 8}px)`
          }
        } else { box.style.display = 'none'; dim.style.background = 'transparent' }

        // label pill
        if (cur.tag) {
          const at = cur.tagAt || (cur.box ? [cur.box[0] + cur.box[2] / 2, cur.box[1] + cur.box[3]] : [206, 400])
          const [px, py] = map(at[0], at[1])
          const p = E.back(prog(lt, cur.start + (cur.boxAt ?? 0.55) + 0.25, 0.4))
          tag.textContent = cur.tag
          tag.style.display = 'block'
          const tw = tag.offsetWidth
          const left = clamp(px - tw / 2, 50, W - 50 - tw)
          tag.style.left = left + 'px'; tag.style.top = py + 26 + 'px'
          tag.style.opacity = String(clamp(p * 1.5))
          tag.style.transform = `scale(${0.6 + 0.4 * p})`
        } else tag.style.display = 'none'

        // tap ripple
        if (cur.tap) {
          const [px, py] = map(cur.tap[0], cur.tap[1])
          const p = prog(lt, cur.start + (cur.tapAt ?? 0.5), 0.5)
          tap.style.display = p > 0 && p < 1 ? 'block' : 'none'
          tap.style.left = px + 'px'; tap.style.top = py + 'px'
          tap.style.transform = `scale(${0.5 + p})`
          tap.style.opacity = String(1 - p)
        } else tap.style.display = 'none'

      },
    }
  }

  /** A spreadsheet, on a laptop or crammed onto a phone. */
  const SHEET_COLS = ['', 'Day 1 · Wed 31 Mar', 'Day 2 · Thu 1 Apr', 'Day 3 · Fri 2 Apr', 'Day 4 · Sat 3 Apr', 'Day 5 · Sun 4 Apr']
  const SHEET_ROWS = [
    ['Where', 'Tokyo', 'Tokyo', 'Tokyo', 'Nikko', 'Tokyo'],
    ['Hotel', 'Gracery Shinjuku', 'Gracery Shinjuku', 'Gracery Shinjuku', 'Gracery Shinjuku', 'Gracery Shinjuku'],
    ['Morning', 'Land at Haneda 06:30', 'Tsukiji outer market', 'Meiji Jingu', 'Tobu train 08:00', 'Ueno Park'],
    ['Afternoon', 'Drop bags, Shinjuku', 'teamLab 11:30 (booked)', 'Takeshita St', 'Toshogu Shrine', 'Akihabara'],
    ['Evening', 'First ramen', 'Izakaya in Ebisu', 'Yakitori, Yurakucho', 'Back to Tokyo', 'Kappabashi'],
    ['Cost', '¥71,100', '¥9,000 + A$68', '¥6,000', '¥7,200', '¥16,000'],
    ['Notes', 'JR pass counter', 'book teamLab!!', 'go early', 'Tobu pass', 'the knife??'],
    ['Booked?', 'Y', 'Y', 'n', 'n', 'n'],
    ['', '', '', '', '', ''],
    ['', '', '', '', '', ''],
  ]
  function sheetTable(colW) {
    const letters = 'ABCDEFGHIJ'
    let h = '<table class="sheet"><colgroup><col style="width:54px">'
    SHEET_COLS.forEach((_, i) => { h += `<col style="width:${i === 0 ? 150 : colW}px">` })
    h += '</colgroup><tr><th></th>' + SHEET_COLS.map((_, i) => `<th>${letters[i]}</th>`).join('') + '</tr>'
    h += '<tr class="hd"><td class="rl">1</td>' + SHEET_COLS.map((c) => `<td>${esc(c)}</td>`).join('') + '</tr>'
    SHEET_ROWS.forEach((r, i) => {
      h += `<tr><td class="rl">${i + 2}</td>` + r.map((c, j) => `<td class="${j === 0 ? 'lab' : ''}">${esc(c)}</td>`).join('') + '</tr>'
    })
    return h + '</table>'
  }

  SCENES.sheet = (shot) => {
    const root = el('div', 'scene')
    const mode = shot.params.mode || 'laptop'
    if (mode === 'laptop') {
      const card = el('div', 'card')
      Object.assign(card.style, { left: '50px', top: '620px', width: '980px', height: '860px' })
      card.innerHTML = `<div class="chrome"><b></b><b></b><b></b><span>Japan trip 2027 (FINAL v3).xlsx</span></div>
        <div class="toolbar"><div class="doc"></div>Japan trip 2027 (FINAL v3) <small>Saved 2 days ago</small></div>
        <div class="fx"><em>fx</em><span>teamLab 11:30 (booked)</span></div>
        <div class="tw" style="transform-origin:0 0">${sheetTable(250)}</div>`
      root.append(card)
      const tw = card.querySelector('.tw')
      const cell = card.querySelectorAll('.sheet tr')[5].children[3]
      return {
        el: root,
        update(lt) {
          const p = E.inOut(prog(lt, 0.6, 2.2))
          tw.style.transform = `translateX(${-p * 260}px)`
          cell.classList.toggle('cur', lt > 0.9)
        },
      }
    }
    // the phone: the same sheet, too small to read, sliding about under a thumb
    const phone = el('div', 'phone')
    const screen = el('div', 'screen')
    screen.style.height = SCREEN_H + 'px'
    screen.style.background = '#fff'
    screen.innerHTML = `<div style="height:70px"></div><div class="toolbar" style="font-size:22px"><div class="doc"></div>Japan trip 2027 (FINAL v3)</div>
      <div class="fx" style="font-size:20px"><em>fx</em><span>Land at Haneda 06:30</span></div>
      <div class="tw" style="transform-origin:0 0">${sheetTable(250)}</div>`
    phone.append(screen)
    root.append(phone)
    const tw = screen.querySelector('.tw')
    const thumb = el('div', 'tap')
    root.append(thumb)
    const pz = shot.params.zoom || 1
    events.push({ t: shot.start + 0.9, kind: 'tap' }, { t: shot.start + 2.0, kind: 'tap' })
    return {
      el: root,
      update(lt) {
        const z = 0.92 * pz
        const tx = 540 - z * (B + SW / 2), ty = 600
        phone.style.transform = `translate(${tx}px, ${ty}px) scale(${z})`
        // pinch in, pan sideways, pinch out: the dance everyone knows
        const a = E.inOut(prog(lt, 0.4, 0.9)), b = E.inOut(prog(lt, 1.3, 1.2)), c = E.inOut(prog(lt, 2.5, 0.9))
        const s = lerp(lerp(0.62, 1.05, a), 0.5, c)
        const px = lerp(0, -560, b)
        tw.style.transform = `translate(${px}px, ${-a * 40}px) scale(${s})`
        const touch = lt > 0.5 && lt < 3.4
        thumb.style.display = touch ? 'block' : 'none'
        thumb.style.left = 540 + Math.sin(lt * 2.2) * 120 + 'px'
        thumb.style.top = 1150 + Math.cos(lt * 1.7) * 60 + 'px'
        thumb.style.opacity = '0.8'
      },
    }
  }

  /** A tablet in portrait showing the dense grid; `scroll` pans down that fraction. */
  SCENES.tablet = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const tab = el('div', 'tablet')
    const view = el('div', 'tview')
    const img = el('img')
    img.src = ASSET(p.shot || 'grid')
    view.append(img)
    tab.append(view)
    root.append(tab)
    const TW = 900, VH = 1160               // tablet screen width and visible height
    tab.style.left = (W - TW - 36) / 2 + 'px'
    tab.style.top = (p.y || 600) + 'px'
    view.style.width = TW + 'px'
    view.style.height = VH + 'px'
    img.style.width = TW + 'px'
    const full = TW * 1750 / 1200
    events.push({ t: shot.start + 0.9, kind: 'tap' })
    return {
      el: root,
      update(lt) {
        const s = E.inOut(prog(lt, 0.8, Math.max(1.2, shot.end - shot.start - 1.4)))
        img.style.transform = `translateY(${-s * (p.scroll ?? 0.25) * (full - VH)}px)`
      },
    }
  }

  /** A confirmation email; the useful bits light up one by one. */
  SCENES.mail = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const card = el('div', 'card')
    Object.assign(card.style, { left: '70px', top: p.top ? p.top + 'px' : '650px', width: '940px' })
    const lines = p.lines.map((l, i) => `<span class="ln">${(p.marks || []).includes(i) ? '<span class="mk"></span>' : ''}${esc(l)}</span>`).join('')
    card.innerHTML = `<div class="chrome"><b></b><b></b><b></b><span>${esc(p.app || 'Mail')}</span></div><div class="mail"><h3>${esc(p.title)}</h3><div class="from">${esc(p.from || '')}</div>${lines}</div>`
    root.append(card)
    const marks = [...card.querySelectorAll('.mk')]
    const paste = p.paste ? el('div', 'paste', 'Copy all') : null
    if (paste) { root.append(paste); paste.style.left = '640px' }
    marks.forEach((_, i) => events.push({ t: shot.start + 0.8 + i * 0.32, kind: 'pop' }))
    return {
      el: root,
      update(lt) {
        marks.forEach((m, i) => { const q = E.out(prog(lt, 0.8 + i * 0.32, 0.3)); m.style.transform = `scaleX(${q})`; m.style.opacity = String(q) })
        if (paste) {
          const q = E.back(prog(lt, 0.8 + marks.length * 0.32 + 0.2, 0.4))
          paste.style.top = card.offsetTop + card.offsetHeight - 40 + 'px'
          paste.style.opacity = String(clamp(q * 2))
          paste.style.transform = `scale(${0.7 + 0.3 * q})`
        }
      },
    }
  }

  /** Split-flap number, like the countdown in the app's header. */
  const FLAP_CHARS = '0123456789'
  SCENES.flap = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const text = String(p.text)
    const small = text.length > 6
    const size = small ? 'sm' : text.length > 3 ? 'md' : ''
    const row = el('div', 'flaps')
    const tiles = [...text].map(() => { const f = el('div', 'flap' + (size ? ' ' + size : '')); row.append(f); return f })
    root.append(row)
    const label = el('div', 'flaplabel', esc(p.label || ''))
    root.append(label)
    const kick = p.kicker ? el('div', 'kicker', esc(p.kicker)) : null
    if (kick) root.append(kick)
    const tileW = { sm: 64, md: 150, '': 210 }[size], tileH = { sm: 92, md: 210, '': 290 }[size]
    const tw = tileW * text.length + 14 * (text.length - 1)
    row.style.left = (W - tw) / 2 + 'px'
    row.style.top = (p.y || 820) + 'px'
    label.style.left = '0'; label.style.right = '0'; label.style.top = (p.y || 820) + tileH + 44 + 'px'
    if (kick) kick.style.top = (p.y || 820) - 90 + 'px'
    const settle = [...text].map((_, i) => 0.35 + i * 0.16 + 0.45)
    settle.forEach((s) => events.push({ t: shot.start + s, kind: 'flap' }))
    return {
      el: root,
      update(lt) {
        tiles.forEach((f, i) => {
          const ch = text[i]
          if (lt >= settle[i] || !/[0-9]/.test(ch)) { f.textContent = ch === ' ' ? '' : ch; return }
          const step = Math.floor(lt / 0.055)
          f.textContent = FLAP_CHARS[Math.floor(hash(i + 1, step) * 10)]
        })
        const q = E.out(prog(lt, settle[settle.length - 1] + 0.05, 0.4))
        label.style.opacity = String(q)
        label.style.transform = `translateY(${(1 - q) * 20}px)`
        if (kick) kick.style.opacity = String(E.out(prog(lt, 0.1, 0.4)))
      },
    }
  }

  /** Departures board rows, flipping in letter by letter. */
  SCENES.board = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const board = el('div', 'board')
    board.style.top = (p.y || 640) + 'px'
    board.innerHTML = `<h4>${esc(p.title || 'DEPARTURES')}</h4>`
    const widths = [5, 11, 7]
    const cells = []
    p.rows.forEach((r, ri) => {
      const row = el('div', 'brow')
      r.forEach((txt, ci) => {
        const cell = el('div', 'cell')
        const s = String(txt).toUpperCase().padEnd(widths[ci]).slice(0, widths[ci])
        for (let k = 0; k < s.length; k++) {
          const c = el('div', 'ch' + (ci === 2 && /ON TIME|BOOKED|LANDED|DONE|READY|SAVED/.test(String(txt).toUpperCase()) ? ' ok' : ''))
          cell.append(c)
          cells.push({ c, ch: s[k], at: 0.3 + ri * 0.28 + ci * 0.1 + k * 0.035 })
        }
        row.append(cell)
      })
      board.append(row)
    })
    p.rows.forEach((_, ri) => events.push({ t: shot.start + 0.3 + ri * 0.28 + 0.4, kind: 'flap' }))
    root.append(board)
    const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
    return {
      el: root,
      update(lt) {
        for (let i = 0; i < cells.length; i++) {
          const x = cells[i]
          if (lt >= x.at + 0.3) x.c.textContent = x.ch
          else if (lt >= x.at) x.c.textContent = A[Math.floor(hash(i, Math.floor(lt / 0.05)) * A.length)]
          else x.c.textContent = ''
        }
      },
    }
  }

  /** A checklist that gets a hanko seal per line. */
  SCENES.stamps = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const list = el('div', 'stamps')
    list.style.top = (p.y || 640) + 'px'
    const rows = p.items.map((raw, i) => {
      const it = typeof raw === 'string' ? { text: raw } : raw
      const r = el('div', 'srow', `<div>${esc(it.text)}${it.sub ? `<small>${esc(it.sub)}</small>` : ''}</div>`)
      const seal = el('div', 'seal' + (it.no ? ' no' : ''), it.no ? '×' : '済')
      r.append(seal)
      list.append(r)
      const at = 0.25 + i * (p.every || 0.6)
      events.push({ t: shot.start + at + 0.38, kind: it.no ? 'pop' : 'stamp' })
      return { r, seal, at }
    })
    root.append(list)
    return {
      el: root,
      update(lt) {
        for (const x of rows) {
          const a = E.out(prog(lt, x.at, 0.35))
          x.r.style.opacity = String(a)
          x.r.style.transform = `translateY(${(1 - a) * 40}px)`
          const s = prog(lt, x.at + 0.3, 0.16)
          const settle = E.out(prog(lt, x.at + 0.46, 0.25))
          x.seal.style.opacity = String(s > 0 ? 1 : 0)
          const sc = s < 1 ? lerp(1.9, 0.92, E.in(s)) : lerp(0.92, 1, settle)
          x.seal.style.transform = `scale(${sc}) rotate(${-12 + 4 * settle}deg)`
        }
      },
    }
  }

  /** Spreadsheet column against the app column. */
  SCENES.compare = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const g = el('div', 'cmp')
    g.style.top = (p.y || 660) + 'px'
    const colA = el('div', 'col a', `<h5>${esc(p.a.title)}</h5>`)
    const colB = el('div', 'col b', `<h5>${esc(p.b.title)}</h5>`)
    const items = []
    const n = Math.max(p.a.items.length, p.b.items.length)
    for (let i = 0; i < n; i++) {
      if (p.a.items[i]) { const r = el('div', 'ci', `<b>×</b><span>${esc(p.a.items[i])}</span>`); colA.append(r); items.push({ r, at: 0.3 + i * 0.45 }) }
      if (p.b.items[i]) { const r = el('div', 'ci', `<b>済</b><span>${esc(p.b.items[i])}</span>`); colB.append(r); items.push({ r, at: 0.5 + i * 0.45 }) }
      events.push({ t: shot.start + 0.5 + i * 0.45, kind: 'pop' })
    }
    g.append(colA, colB)
    root.append(g)
    return {
      el: root,
      update(lt) {
        for (const x of items) { const a = E.out(prog(lt, x.at, 0.3)); x.r.style.opacity = String(a); x.r.style.transform = `translateX(${(1 - a) * 24}px)` }
      },
    }
  }

  /** Big words, stacked. */
  SCENES.big = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const box = el('div', 'big')
    box.style.top = (p.y || 760) + 'px'
    if (p.size) box.style.fontSize = p.size + 'px'
    const lines = p.lines.map((l, i) => {
      const s = el('span', 'l' + (l.hl ? ' hl' : ''), esc(l.text || l))
      box.append(s)
      events.push({ t: shot.start + 0.2 + i * (p.every || 0.45), kind: 'pop' })
      return { s, at: 0.2 + i * (p.every || 0.45) }
    })
    root.append(box)
    const kick = p.kicker ? el('div', 'kicker', esc(p.kicker)) : null
    if (kick) { kick.style.top = (p.y || 760) - 80 + 'px'; root.append(kick) }
    return {
      el: root,
      update(lt) {
        for (const x of lines) { const a = E.out(prog(lt, x.at, 0.35)); x.s.style.opacity = String(a); x.s.style.transform = `translateY(${(1 - a) * 50}px) scale(${0.9 + 0.1 * E.back(prog(lt, x.at, 0.45))})` }
        if (kick) kick.style.opacity = String(E.out(prog(lt, 0, 0.3)))
      },
    }
  }

  /** The ending: icon, name, where to get it. */
  SCENES.cta = (shot) => {
    const p = shot.params
    const root = el('div', 'scene')
    const box = el('div', 'cta')
    box.style.top = (p.y || 600) + 'px'
    box.innerHTML = `<img class="icon" src="../assets/brand/icon.png">
      <h2>${esc(p.name || 'TabiPlanner')}</h2>
      <p>${esc(p.line || 'Your whole trip itinerary on one screen.')}</p>
      <div class="gp"><svg viewBox="0 0 48 48"><path fill="currentColor" d="M8 5.5v37c0 1.2 1.3 2 2.4 1.3L42 26.2c1.1-.6 1.1-2.1 0-2.7L10.4 4.2C9.3 3.5 8 4.3 8 5.5z"/></svg>${esc(p.button || 'Free on Google Play')}</div>
      <div class="bio">${esc(p.bio || 'LINK IN BIO')}</div>
      ${p.fine ? `<div class="fine">${esc(p.fine)}</div>` : ''}`
    root.append(box)
    const parts = [...box.children]
    events.push({ t: shot.start + 0.15, kind: 'stamp' })
    return {
      el: root,
      update(lt) {
        parts.forEach((c, i) => {
          const a = i === 0 ? E.back(prog(lt, 0.05, 0.5)) : E.out(prog(lt, 0.25 + i * 0.12, 0.35))
          c.style.opacity = String(clamp(a))
          c.style.transform = i === 0 ? `scale(${0.5 + 0.5 * a}) rotate(${(1 - a) * -8}deg)` : `translateY(${(1 - a) * 30}px)`
        })
      },
    }
  }

  const stage = el('div', 'stage')
  root.append(stage)
  if (spec.capBottom) stage.style.setProperty('--cap-bottom', spec.capBottom + 'px')
  const live = shots.map((s) => {
    const make = SCENES[s.type] || SCENES.none
    const inst = make(s)
    inst.el.classList.add(s.beats[0].theme)
    stage.append(inst.el)
    events.push({ t: s.start, kind: 'whoosh' })
    return { s, inst }
  })
  // Scenes sit under the captions.
  for (const b of beats) root.append(b.capEl)

  function drawScenes(t) {
    for (let i = 0; i < live.length; i++) {
      const { s, inst } = live[i]
      const isLast = i === live.length - 1
      const end = isLast ? TOTAL : s.end
      const vis = t >= s.start - 0.01 && t < end + 0.3
      inst.el.style.display = vis ? 'block' : 'none'
      if (!vis) continue
      const lt = t - s.start
      const e = E.out(prog(lt, 0.04, 0.5))
      const x = isLast ? 0 : E.in(prog(t, s.end - 0.12, 0.22))
      inst.el.style.opacity = String(Math.min(clamp(e * 1.4), 1 - x))
      inst.el.style.transform = `translateY(${(1 - e) * 110 - x * 60}px) scale(${0.93 + 0.07 * e - 0.05 * x})`
      inst.update(lt)
    }
  }

  window.REEL_TOTAL = TOTAL
  window.REEL_EVENTS = events.sort((a, b) => a.t - b.t)
  window.REEL_BEATS = beats.map((b) => ({ start: b.start, dur: b.dur, say: b.say }))
  window.renderAt = (t) => {
    const w = themeAt(t)
    bgD.style.opacity = String(w)
    drawScenes(t)
    drawCaptions(t)
  }
  window.renderAt(0)
})()
