# TabiPlanner trial reels

A system for marketing TabiPlanner with Instagram **trial reels**: reels that
Instagram shows to non-followers first, so every post is a cheap experiment on
strangers. It writes the scripts, renders the videos from real app
screenshots, schedules three a day, posts them, pulls the views, learns which
hooks work and re-orders the queue towards them. It is also a Claude Code
plugin (`tabi-reels`), so Claude can run the loop for you.

```
strategy/  product facts and claims, personas, 10 hook families, 25 angles
   |  reels compose
reels/specs/r001..r100.json      100 scripts, linted against the house style
   |  reels render
out/reels/r001.mp4 ...           1080x1920, 30fps, synthesised soundtrack, cover
   |  reels post --due           (or post from the app, then reels posted r001)
data/ledger.json                 what went out, when, and its views over time
   |  reels insights, reels learn
data/learnings.json              "learned: end on a question, 1.6x median (8 reels)"
   |  re-orders data/plan.json   (more of what works, still testing the rest)
data/funnel.json                 Play Console visits, installs and Pro by day
   |  reels dashboard
out/dashboard.html               views per post, ledger, funnel, calendar, hooks
```

## Set up

```sh
cd marketing
npm install
npx playwright install chromium     # once, for rendering
# ffmpeg must be on your PATH
node bin/reels.mjs status
```

Optional: `npm link` to get a `reels` command. Everything below uses `reels`
for `node bin/reels.mjs`.

## Every day

| | |
|---|---|
| `reels status` | scripts, rendered, posted, views, installs, up next, learned |
| `reels next 6` | the next reels with their slot times |
| `reels render --next 10` | render the next ten in posting order |
| `reels post --due` | post the reel whose slot has come (Instagram API) |
| `reels posted r001 --url <link>` | record a reel you posted from the app |
| `reels caption r001` | the caption to paste when posting by hand |
| `reels insights` / `reels views r001 1234` | views, by API or by hand |
| `reels learn` | score what worked, re-order the queue |
| `reels funnel import play.csv` | Play Console export (UTF-16 handled) |
| `reels dashboard` | `out/dashboard.html`; `--demo` for simulated numbers, `--hub` for a shareable bundle in `out/hub/` |

## Posting

**By hand, today:** get `out/reels/rNNN.mp4` onto the phone (or use the hub's
Save MP4 button), new reel in Instagram, paste `reels caption rNNN`, switch on
**Trial** in the sharing options, post, then `reels posted rNNN`.

**Automatically:** needs an Instagram professional account and a token (see
`.env.example`). Locally, `reels post --due`. Hands off: copy
`ci/trial-reels.yml` to `.github/workflows/` in this repo. It runs hourly on the default branch once the
`IG_USER_ID` and `IG_ACCESS_TOKEN` repository secrets exist: it posts what is
due, pulls views every six hours, runs the learning loop and commits the
ledger. Posting uses the Graph API's resumable upload with `trial_params`, so
no public video URL is needed.

The calendar is three a day at 07:30, 12:30 and 19:30 in `config.json`'s
time zone. Change `timezone`, `slots` or `perDay` there and run `reels plan`.

## Writing more

Scripts are data: edit `strategy/angles.json` (an angle is a reel body plus
hooks), run `reels compose` and `reels lint`. Lint blocks dashes, emoji,
banned words, anything on the never say list (for example "no ads", because the
free tier has a banner), unlabelled Pro features, hooks over 12 words, missing
screenshots and over-length captions. `node render/render.mjs r012 --stills`
makes a contact sheet to check a reel without rendering it.

New app screens: `npm run capture <names>` drives the real TabiPlanner build
(the app repo checked out next to this one) through Playwright with a fixed
clock and measures the boxes reels point at by label, into
`assets/app/manifest.json`.

## How the learning works

Each reel is compared with the account's own median on log views at three
days old. Every feature (hook family, ending, opening scene, hook length,
angle, theme, Pro or free) gets an effect estimate shrunk towards zero, so one
lucky reel cannot dominate. Effects of 15% or more over two or more reels
become "learned:" lines. After nine scored reels the unposted queue is ranked
by predicted lift plus an exploration bonus for features barely tried, never
the same angle or hook family twice in a row.

Installs per reel are an estimate: each day's installs are shared among the
reels collecting views that day, by views and recency. It is labelled as an
estimate everywhere. For a measured signal, re-share a strong reel to your
story with a link sticker to the landing page with `?r=` and its number; the
landing page passes that to Play as `utm_content`.

## Files

```
bin/reels.mjs          the CLI
lib/                   compose, lint, plan, learn, funnel, instagram, dashboard
render/                reel.html + reel.js (a reel as a pure function of time),
                       render.mjs (Chromium frames to ffmpeg), audio.mjs (music, sfx)
capture/               drives the real app for screenshots
assets/                app screenshots and measured boxes, brand icon
strategy/              product.json, audience.json, hooks.json, angles.json
reels/specs/           the composed scripts
data/                  plan, ledger, learnings, funnel (committed, so the history is kept)
skills/                the Claude Code plugin skills
ci/trial-reels.yml     the GitHub workflow for hands off posting (copy to .github/workflows/)
out/                   videos, covers, dashboards (not committed, rebuilt from specs)
```

Secrets go in `marketing/.env`, which is git ignored. This repository is
public, so the ledger and funnel numbers committed under `data/` are public
too; move `marketing/` to a private repository if that matters.
