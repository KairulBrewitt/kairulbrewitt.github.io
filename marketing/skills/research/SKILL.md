---
name: research
description: Find winning and outlier reels in the Japan travel and trip planning niche and turn their patterns into hooks for TabiPlanner. Use when the user asks for research, competitor or creator analysis, trending formats, or ideas for new hooks.
---

# Research: find the winners and outliers

CLI: `node "${CLAUDE_PLUGIN_ROOT}/bin/reels.mjs"` (written `reels`).

## With the API (Facebook Login tokens)

`reels research --tags japantravel,japanitinerary --accounts someone,someoneelse`
pulls top reels per hashtag and recent reels from public professional accounts
(Business Discovery), and saves outliers to `data/research.json`: reels in the
top fifth of their hashtag, and reels with 3x or more their own account's median
likes. Hashtag search is limited to 30 distinct hashtags a week per account.
Defaults for tags and accounts live in `config.json` under `research`.

These endpoints need `graphHost` set to `graph.facebook.com` and a Facebook
Login token. With an Instagram Login token they fail; use the manual route.

## By hand

Ask the user for links to reels they have seen do well (Japan itinerary,
travel planning, spreadsheet and productivity creators), or browse ones they
point to. For each, note: the first line on screen, the hook family it uses
(strategy/hooks.json), the first frame, the length, how it ends.

## Turning research into hooks

For every outlier, name the lever, not the topic. "Day 1 in Tokyo, here's
exactly what I did" is a scenario plus list hook with a specific place and
time. Write TabiPlanner hooks with the same shape and true claims, add them to
the right angle in `strategy/angles.json`, then follow the `write-reels` skill.
Never copy another creator's words, footage or audio.
