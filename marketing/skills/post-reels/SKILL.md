---
name: post-reels
description: Post TabiPlanner trial reels to Instagram, by the Graph API or by hand from the Instagram app, and record them. Use when the user wants to post today's reels, connect Instagram, set up automatic posting, or fix a failed post.
---

# Posting trial reels

CLI: `node "${CLAUDE_PLUGIN_ROOT}/bin/reels.mjs"` (written `reels`).

## Automatic (Instagram Graph API)

Needs an Instagram **professional** account (creator or business) and a token.
1. In Meta for Developers, create an app with the Instagram product
   ("Instagram API with Instagram Login"), add the account as a tester, and
   generate a long lived token with `instagram_business_basic`,
   `instagram_business_content_publish` and `instagram_business_manage_insights`.
2. Put `IG_USER_ID` and `IG_ACCESS_TOKEN` in `marketing/.env` (copy
   `.env.example`). Never paste the token into chat, a commit or a log.
3. `reels post --due --dry` shows what would go out. `reels post --due` posts the
   reel whose slot has come: it renders if needed, creates a REELS container
   with `trial_params` (graduation `MANUAL` by default, set in config.json),
   uploads the MP4 straight from disk, waits for processing and publishes.
4. Hands off: `ci/trial-reels.yml` (copied to the repo's `.github/workflows/`) runs hourly
   on the default branch, posts what is due, pulls views every six hours, runs
   the learning loop and commits the ledger. It stays off until the two values
   are added as repository secrets.

Tokens from Instagram Login last 60 days; refresh before then.

## By hand (works today, no setup)

1. `reels next 3` shows what is due. The videos are `out/reels/rNNN.mp4`
   (send the user the file, or open the dashboard and use Download MP4).
2. `reels caption rNNN` prints the caption with hashtags.
3. In the Instagram app: new reel, pick the video, paste the caption, then in
   the sharing options turn on **Trial** so it is shown to non-followers first.
4. Record it: `reels posted rNNN --url https://www.instagram.com/reel/...`.
5. A day or more later, from the reel's insights: `reels views rNNN 1234 --likes 40 --shares 3`.

## If a post fails

- `container ... ERROR`: usually the video spec; re-render with `reels render rNNN`.
- Permission errors: the token lacks a scope above, or the account is not professional.
- Rate limits: the API allows 50 published posts a day per account; three is well inside it.
- Nothing is recorded in the ledger until publish succeeds, so a failed run is safe to repeat.
