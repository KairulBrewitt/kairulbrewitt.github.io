---
name: landing-page
description: Improve the TabiPlanner landing page that the Instagram bio links to, using the funnel numbers. Use when the user wants to work on the landing page, the bio link, store listing conversion, or asks why views are not turning into installs.
---

# Work on the landing page

The page is `tabiplanner/index.html` in this repo, served at
https://kairulbrewitt.github.io/tabiplanner/ by GitHub Pages. The Instagram bio
should link there.

It does one job: send a visitor who just watched a reel to Google Play with a
UTM referrer, so Play Console can count where installs came from. A visit with
`?r=14` tags the Play link `utm_content=r014` (use it in story link stickers
when re-sharing a specific reel); without it the source is `instagram / bio`.

## Use the numbers

`node "${CLAUDE_PLUGIN_ROOT}/bin/reels.mjs" funnel` shows views, store visits,
installs and Pro. Then:

- Low store visits per view: the reel or the profile is the problem. Check the
  bio line, the pinned reels, and that the link is the landing page.
- Visits fine, installs low: the Play listing is the problem (screenshots,
  first lines of the description). TabiPlanner's listing copy lives in the app
  repo at `docs/store-listing.md`.
- Installs fine, Pro low: that is the app, not marketing.

## Changing the page

Keep it fast and honest: one headline (the same line the reels use), real
screenshots, the free and Pro split stated plainly, the privacy link. The
claims rules in `strategy/product.json` apply here too: never "no ads" or
"nothing leaves your phone", Pro features labelled. Check it at 390px wide and
on desktop with a screenshot before committing.
