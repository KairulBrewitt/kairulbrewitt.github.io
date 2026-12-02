---
name: learn
description: Read TabiPlanner trial reel results and turn them into decisions. Use when the user asks how the reels are doing, which hooks work, why views dropped, what to post next, or wants the hook library improved from real numbers.
---

# Learning from the numbers

CLI: `node "${CLAUDE_PLUGIN_ROOT}/bin/reels.mjs"` (written `reels`).

1. Refresh: `reels insights` (API) or ask the user for the latest views and
   record them with `reels views rNNN <views>`.
2. `reels learn`. It compares every reel at least a day old with the account's
   own median (on views at three days old where a snapshot exists), estimates
   the effect of each feature (hook family, ending, opening scene, hook length,
   angle, theme, Pro or free) with shrinkage so one lucky reel cannot dominate,
   writes `data/learnings.json` and, once nine reels are scored, re-orders the
   unposted queue: predicted lift plus an exploration bonus, never the same
   angle or hook family twice in a row.
3. Tell the user what was learned in plain words, with the counts. "End on a
   question: 1.6x the median over 8 reels" is a finding; one reel is an anecdote.
4. Turn findings into scripts with the `write-reels` skill: more hooks in the
   winning families and shapes, new hooks for winning angles, and retire hooks
   that are clearly losing (delete them from angles.json, then `reels compose`).
5. `reels funnel` for the whole chain. If views rise and installs do not, the
   problem is after the reel: use the `landing-page` skill.

Trial reels can be graduated to all followers. A reel at 2x the median or
better is a candidate: tell the user which ones, they graduate it in the app.

Be honest about noise: until each family has three or more reels, say the
results are early. Never present estimated per reel installs as measured.
