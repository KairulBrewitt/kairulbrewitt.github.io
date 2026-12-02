---
name: trial-reels
description: Run the TabiPlanner Instagram trial reels system. Use when the user asks what to post, wants the reels status, the daily routine, the dashboard, or anything about the 100 trial reels, the posting calendar, views, installs or what has been learned so far.
---

# TabiPlanner trial reels

A system that markets TabiPlanner with Instagram **trial reels** (reels shown to
non-followers first, so each one is a cheap experiment). It writes the scripts,
renders the videos from real app screenshots, posts three a day, pulls views,
learns which hooks work and re-orders the queue towards them.

Everything lives in the plugin folder (`${CLAUDE_PLUGIN_ROOT}`, the repo's
`marketing/`). The CLI is `node "${CLAUDE_PLUGIN_ROOT}/bin/reels.mjs" <command>`;
below it is written `reels`.

| Where | What |
|---|---|
| `strategy/product.json` | facts, claims (free or Pro), never say list, house style |
| `strategy/audience.json` | the five personas: pains, wants |
| `strategy/hooks.json` | ten hook families, the psychology behind each, endings |
| `strategy/angles.json` | 25 angles, each a reel body with 4 hooks: the 100 scripts |
| `reels/specs/rNNN.json` | one composed script per reel (beats, caption, hashtags) |
| `data/plan.json` | the queue and the calendar |
| `data/ledger.json` | what was posted, when, and its views over time |
| `data/learnings.json` | effects per feature and the "learned:" lines |
| `data/funnel.json` | Play Console visits, installs, Pro by day |
| `out/` | videos, covers, the dashboard (not committed) |

## The daily routine

1. `reels status`: what is made, posted, queued, learned.
2. Post what is due: `reels post --due` (Instagram API) or, if Instagram is not
   connected, follow the `post-reels` skill to post from the app and record it
   with `reels posted rNNN`.
3. Once a day: `reels insights` (or `reels views rNNN <n>` by hand), then
   `reels learn`. Read the learned lines back to the user in plain words.
4. Weekly: import Play Console numbers (`reels funnel import file.csv`) and look
   at `reels funnel`.
5. `reels dashboard` writes `out/dashboard.html`; open it or send it to the user.
   `reels dashboard --demo` shows the same page with simulated numbers, always
   labelled as simulated.

## Rules that never bend

- Run `reels lint` after any edit to strategy or specs. Lint errors block posting.
- Every claim must be true of the app today and checkable by a viewer in a
  minute. Pro features are always labelled Pro on screen and in the caption.
- Never invent numbers. Views come from Instagram, installs from Play Console;
  per reel installs are estimates and must be called estimates.
- Never commit `marketing/.env` or print the Instagram token.
- House style: no dashes, no emoji, none of the banned words in product.json.

For new scripts use the `write-reels` skill; for finding what works elsewhere,
`research`; for interpreting results, `learn`; for the landing page,
`landing-page`.
