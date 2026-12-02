---
name: write-reels
description: The TabiPlanner reel script engine. Use when the user wants new trial reel scripts, new hooks, a new angle, or to rewrite reels that underperformed, including writing more hooks in the families the learning loop says are winning.
---

# Writing TabiPlanner reels

Scripts are data, not prose. You edit `strategy/angles.json` and the composer
turns it into `reels/specs/rNNN.json`. CLI: `node "${CLAUDE_PLUGIN_ROOT}/bin/reels.mjs"`
(written `reels` below).

## Before writing, read

1. `strategy/product.json`: the only claims you may make, which are Pro, the
   neverSay list and the house style.
2. `strategy/hooks.json`: the ten families and their levers.
3. `data/learnings.json` if it exists: which families, endings, openings and
   hook lengths are beating the median. Write more of what wins, and keep one
   in five hooks in an untested or losing family so the loop keeps learning.
4. `data/research.json` if it exists: outlier hooks from the niche. Borrow the
   shape (the lever, the rhythm), never the words.

## An angle

```json
{ "id": "kebab-id", "name": "Short name", "theme": "light|dark", "claims": ["claim ids from product.json"],
  "open": { scene for the hook },
  "body": [ { "say": "one spoken line", "hl": ["words", "to", "highlight"], "scene": { ... } } ],
  "ctaLine": "line under the app name on the end card",
  "caption": "Instagram caption without hashtags", "hashtags": ["max", "five"],
  "hooks": [ { "family": "recognition", "say": "Hook line under 12 words.", "hl": ["key", "words"] } ] }
```

A hook may carry its own `scene` (replacing `open`) and `drop: [0]` to skip a
body beat it already covers.

## Scenes (see render/reel.js)

- `phone`: a real screenshot. `shot` (assets/app/*.png), `zoom`, `focus`
  ("shot.key" from assets/app/manifest.json, or [x, y] in app pixels on a
  412 wide screen), `cy`, `box`, `tag` (pill label), `tap`, `status: "nosignal"`,
  `frames` for a flipbook, `continue: true` to keep the same phone and move the camera.
- `sheet` (`mode: laptop|phone`), `mail` (a booking email), `flap` (split flap
  number), `board` (departures board rows), `stamps` (hanko checklist),
  `compare`, `big` (stacked words), `tablet` (the dense grid), `cta`.

Need a screen that is not captured yet? Add it to `capture/capture-app.mjs` and
run `npm run capture <name>` with the TabiPlanner repo next to this one.

## Then

1. `reels compose` writes the specs, keeps render stamps, re-plans the calendar.
2. `reels lint` must show 0 errors. Fix warnings unless there is a reason.
3. Check the look: `node render/render.mjs rNNN --stills` makes
   `out/reels/rNNN-stills.jpg`; read the image. Look for captions over the
   phone, boxes that miss their target, tags off screen, highlights on small words.
4. Render: `reels render --next 10`.

## Voice

Talk to one person about their trip. Specific beats general: Nikko, 08:00,
zero bars. Recognise the spreadsheet; never knock other apps. No dashes, no
emoji, no hype words. Ending lines rotate: plain, question, bio.
