# The one-person marketing department

> **Set up for TabiPlanner and TabiLog.** The strategy is in [`STRATEGY.md`](STRATEGY.md), the app facts
> every agent must stick to are in [`config/apps/`](config/apps), and the real app screens videos may show
> are in [`assets/`](assets). Seven agents were added for app marketing: destination-scout,
> app-product-marketer, claims-checker, screen-demo-producer (how-to videos from real screens),
> lifestyle-video-director (generative videos of people using the apps abroad, via Canva or Higgsfield),
> aso-specialist (Play listing drafts) and creator-outreach (drafts only). Installs are tracked with
> Play links that carry each post's code in `referrer=` and a weekly Play Console import
> (`python3 -m mkt apps import-play`).

A 43-agent marketing team that runs inside Claude Code. It runs research → writing →
video creation → publishing → tracking as one closed loop, and nothing goes live
until you tap **Approve**.

```
   Research ──► Write ──► Create ──► Publish ──► Track
 (Google Trends, (3 scripts,  (Higgsfield   (Slack approval, (post → booked call
  comments, DMs) 5 LinkedIn,   video, Eleven- then IG, TikTok,  → revenue, Stripe)
      ▲          1 newsletter  Labs voice,    Shorts, LinkedIn,       │
      │          → Notion)     ffmpeg edit)   X, email)               │
      └──────────── top 10% winners feed next week's queue ◄──────────┘
```

Every morning you get one page in Slack: **what worked** ("Reel #14 → 14 booked calls · $18,500"),
**what's booked** ("6 calls today · first at 10:30") and **what's next** ("Approve 3 drafts in Slack · 2 min").

---

## See it in 60 seconds (no keys needed)

```bash
cd marketing-department
python3 -m mkt demo --serve        # fills data/demo.db with SAMPLE data and opens the dashboard
# → http://localhost:8787
```

The dashboard has the morning brief, the approval desk (Approve & publish / Edit), the post tracker
with revenue attribution, the feedback loop and content queue, "posts everywhere", research, comments
and keyword DMs, and the interactive agent architecture map. Sample data is badged **SAMPLE** and
never touches your real database.

Requirements: Python 3.10+ (standard library only, nothing to `pip install`), ffmpeg, and
[Claude Code](https://claude.com/claude-code) for the agents.

---

## The 43 agents

| Phase | Agents |
|---|---|
| **Research** (8) | destination-scout · trend-spotter · buyer-question-miner · keyword-scout · competitor-analyst · news-scout · audience-insights · research-synthesizer |
| **Write** (10) | app-product-marketer · content-strategist · hook-writer · short-form-scriptwriter · linkedin-writer · newsletter-writer · caption-writer · brand-voice-editor · claims-checker · notion-sync |
| **Create** (10) | creative-director · screen-demo-producer · lifestyle-video-director · video-generator · motion-graphics · image-designer · voice-director · voiceover-producer · video-editor · asset-qa |
| **Publish** (9) | approval-desk · revision-handler · scheduler · distributor · email-sender · community-manager · keyword-dm-responder · aso-specialist · creator-outreach |
| **Track** (6) | post-tracker · lead-attributor · revenue-attributor · performance-analyst · feedback-looper · morning-brief |

Claude Code is the orchestrator (`CLAUDE.md`). Each agent is a file in `.claude/agents/` that you can
read and edit. The agents decide what to say and make. The `mkt` toolbelt does the deterministic work:
API calls, storage, ffmpeg, the approval gate and the attribution maths.

---

## Set it up for real

### 1. Initialise
```bash
cd marketing-department
python3 -m mkt init      # creates .env, config/business.json, config/brand-voice.md, data/mkt.db
```

### 2. Tell it who you are
- `config/business.json`: niche terms, ICP, offer (booking URL and Stripe payment link), lead magnet
  (keyword such as `LOOP` and its URL), content mix, channels, posting times, timezone.
- `config/brand-voice.md`: tone, banned words, proof points, and 3-5 of your best posts verbatim.
  Writers may only make claims that are in this file or in your tracked numbers.

### 3. Connect your accounts
Anything you skip is reported as skipped and never faked. `python3 -m mkt doctor` shows what's live.
All keys go in `marketing-department/.env`, which is git-ignored and which the agents are not allowed to
read. Short-lived tokens are cached in `data/tokens.json` (also git-ignored). Never commit either file.

> On Windows, run the same commands with `py -3` (or `python`) instead of `python3`, and use Task Scheduler
> or WSL instead of `scripts/cron.example`.

#### What you need, at a glance

**Required before anything can be approved**

| Service | `.env` keys | Where you get them |
|---|---|---|
| Slack (approval desk) | `SLACK_BOT_TOKEN`, `SLACK_APPROVALS_CHANNEL`, `SLACK_APPROVER_IDS` | A Slack app you create at api.slack.com/apps |
| Dashboard (if you approve there) | `DASHBOARD_PASSWORD` (needed only if `mkt serve` is reachable beyond localhost), `DASHBOARD_APPROVER` | You choose them |

You can skip Slack and approve only in the local dashboard or at the terminal, but set it up if you
want approvals on your phone.

**Publishing channels** (only the ones turned on in `config/business.json` → `channels`)

| Channel | `.env` keys | Filled by | Where you get them |
|---|---|---|---|
| Instagram Reels | `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_USER_ID` | you | Meta app dashboard (developers.facebook.com) |
|  | `INSTAGRAM_MESSAGING_ID`, `META_GRAPH_HOST`, `META_GRAPH_VERSION`, `MEDIA_PUBLIC_BASE_URL` | you, optional | see the Instagram steps |
| TikTok | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` | you | developers.tiktok.com |
|  | `TIKTOK_REFRESH_TOKEN` | `mkt auth tiktok` | |
|  | `TIKTOK_MODE`, `TIKTOK_PRIVACY` | you | |
| YouTube Shorts + Gmail newsletter draft | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | you | console.cloud.google.com |
|  | `GOOGLE_REFRESH_TOKEN` | `mkt auth google` | |
|  | `YOUTUBE_PRIVACY`, `NEWSLETTER_TO` | you | |
| LinkedIn | `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET` | you | linkedin.com/developers |
|  | `LINKEDIN_ACCESS_TOKEN`, `LINKEDIN_AUTHOR_URN` | `mkt auth linkedin` | |
| X | `X_CLIENT_ID` (+ `X_CLIENT_SECRET` for a confidential client) | you | developer.x.com |
|  | `X_REFRESH_TOKEN` | `mkt auth x` | |
|  | `X_LONG_POSTS` | you, optional | `1` only with X Premium |

**Making the content** (optional, but the Create phase stops without them)

| Service | `.env` keys | Where you get them |
|---|---|---|
| ElevenLabs (narration) | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, `ELEVENLABS_MODEL` | elevenlabs.io → Profile → API keys; voice ID from `python3 -m mkt voice list` |
| Higgsfield (video) | none in `.env` | `.mcp.json` already lists it. In Claude Code run `/mcp` → higgsfield → sign in. Cap spend with `HIGGSFIELD_MAX_GENERATIONS` |
| Notion (drafts, queue) | `NOTION_TOKEN`, then `NOTION_DRAFTS_DB`, `NOTION_QUEUE_DB` (filled by `mkt notion setup`) | notion.so/my-integrations |

**Tracking and research** (read-only, optional)

| Service | `.env` keys | Where you get them |
|---|---|---|
| Google Calendar (booked calls) | same Google keys as above, `GOOGLE_CALENDAR_ID` | |
| Stripe (revenue) | `STRIPE_API_KEY` | Dashboard → Developers → API keys → restricted key, read access to Checkout Sessions |
| HubSpot (CRM attribution) | `HUBSPOT_TOKEN`, optional `HUBSPOT_UTM_CONTENT_PROPERTY`, `BOOKED_CALLS_SOURCE` | Settings → Integrations → Private apps |
| SerpApi (Google Trends) | `SERPAPI_KEY` | serpapi.com (without it the free endpoints are used, and they rate-limit) |
| YouTube competitor research | `YOUTUBE_API_KEY` | Google Cloud → Credentials → API key |

#### Step by step

**0. Before you connect anything**
```bash
cd marketing-department
python3 -m mkt init        # creates .env from .env.example (mode 600)
python3 -m mkt doctor      # everything shows as not connected; that's expected
```
Every OAuth helper below (`python3 -m mkt auth <provider>`) opens the consent page, catches the redirect on
`http://127.0.0.1:8765/callback` and writes the tokens into `.env`. Register exactly that redirect URI in
each developer console. Run the helpers yourself in a terminal, not through an agent.

**1. Slack: the approval desk** (do this first)
1. Create a Slack channel such as `#content-approvals`.
2. At api.slack.com/apps → **Create New App** → From scratch → pick your workspace.
3. **OAuth & Permissions** → Bot Token Scopes: `chat:write`, `reactions:read`, `channels:history`,
   `groups:history`. **Install to Workspace** and copy the *Bot User OAuth Token* (`xoxb-…`) into `SLACK_BOT_TOKEN`.
4. In Slack, `/invite @your-app` in the approvals channel. Copy the channel ID (channel name → *About*,
   bottom of the panel) into `SLACK_APPROVALS_CHANNEL`.
5. Copy your own member ID (your profile → ⋯ → *Copy member ID*) into `SLACK_APPROVER_IDS`. Add anyone else
   allowed to approve, comma-separated. **Don't leave this blank**: when it is blank, any person in the
   channel can approve with a ✅.
6. Optional, for the *Approve & publish* buttons: **Basic Information** → copy *Signing Secret* into
   `SLACK_SIGNING_SECRET`, set `DASHBOARD_PASSWORD`, run `python3 -m mkt serve` behind a tunnel
   (cloudflared or ngrok), and set **Interactivity & Shortcuts** → Request URL to
   `https://<your-tunnel>/slack/interactions`. If you don't want to expose anything, skip this: ✅ reactions
   and thread replies work through `python3 -m mkt approvals sync`.

**2. Instagram Reels**
1. Switch the Instagram account to a **Professional** (Business or Creator) account. For Facebook Login,
   link it to a Facebook Page.
2. At developers.facebook.com create an app (type *Business*) and add the **Instagram** product.
3. Request these permissions: `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`,
   `instagram_manage_messages`, `instagram_manage_insights` (with Instagram Login they are named
   `instagram_business_*`). For your own account, Development mode with you as an app role is enough.
4. Generate a **long-lived** user access token from the app dashboard and put it in `INSTAGRAM_ACCESS_TOKEN`.
   Put the Instagram professional account ID in `INSTAGRAM_USER_ID`.
5. Instagram Login instead of Facebook Login: set `META_GRAPH_HOST=https://graph.instagram.com`.
6. Optional: `INSTAGRAM_MESSAGING_ID` (the Facebook Page ID, for keyword DMs with Facebook Login) and
   `MEDIA_PUBLIC_BASE_URL` (a public HTTPS URL that serves `./out`; otherwise videos upload directly).
7. Long-lived tokens last about 60 days and `mkt` does not renew them. Put a reminder in your calendar
   to refresh the token in the app dashboard.

**3. TikTok**
1. At developers.tiktok.com create an app, add **Login Kit** and **Content Posting API**, and turn on
   *Direct Post*.
2. Scopes: `user.info.basic`, `video.publish`, `video.upload`, `video.list`. Add the redirect URI above.
3. Copy the client key and secret into `TIKTOK_CLIENT_KEY` and `TIKTOK_CLIENT_SECRET`, then run
   `python3 -m mkt auth tiktok`.
4. Until TikTok audits your app, posts can only be private. Either set `TIKTOK_PRIVACY=SELF_ONLY`, or set
   `TIKTOK_MODE=inbox` so approved videos land in your TikTok inbox and you press Post in the app.
   Apply for the audit in the developer portal when you want direct public posting.

**4. Google: YouTube Shorts, Gmail newsletter drafts, Calendar**
1. At console.cloud.google.com create a project and enable **YouTube Data API v3**, **Gmail API** and
   **Google Calendar API**.
2. **OAuth consent screen**: External, add yourself as a test user, then **Publish app** (move it to
   *In production*). While it stays in *Testing*, Google expires the refresh token after 7 days and
   publishing quietly stops. For your own use you can click through the "unverified app" warning.
3. **Credentials** → Create OAuth client ID → *Desktop app*. Copy the ID and secret into
   `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`, then run `python3 -m mkt auth google` and sign in with the
   account that owns the YouTube channel.
4. YouTube locks videos uploaded from an API project that hasn't passed Google's API compliance audit to
   **private**. Start with `YOUTUBE_PRIVACY=private`, check the first Shorts in YouTube Studio, and apply
   for the audit (YouTube API Services audit form) before you rely on public uploads.
5. The email channel never sends anything: it creates a **Gmail draft** addressed to `NEWSLETTER_TO`, which
   you send yourself.

**5. LinkedIn**
1. At linkedin.com/developers create an app (it needs a LinkedIn Page; your own is fine) and add the
   products **Share on LinkedIn** and **Sign In with LinkedIn using OpenID Connect**.
2. **Auth** tab: add the redirect URI above, then copy the client ID and secret into `LINKEDIN_CLIENT_ID` and
   `LINKEDIN_CLIENT_SECRET`.
3. Run `python3 -m mkt auth linkedin`. It fills `LINKEDIN_ACCESS_TOKEN` and `LINKEDIN_AUTHOR_URN` (your
   personal profile). To post as a company page, set `LINKEDIN_AUTHOR_URN=urn:li:organization:<id>`, which
   needs LinkedIn's Community Management API approval.
4. The token lasts 60 days and there is no refresh token for this product. Re-run
   `python3 -m mkt auth linkedin` every ~2 months.

**6. X**
1. At developer.x.com create a project and app. The X API is paid (usage-based credits as of 2026), so add
   credits or a plan first; posting volume depends on it.
2. **User authentication settings**: OAuth 2.0, app permissions *Read and write*, type *Native App*
   (public client) or *Web App* (confidential, then also set `X_CLIENT_SECRET`), callback URI as above.
3. Copy the OAuth 2.0 client ID into `X_CLIENT_ID` and run `python3 -m mkt auth x`
   (scopes `tweet.read`, `tweet.write`, `users.read`, `media.write`, `offline.access`).
4. Set `X_LONG_POSTS=1` only if the account has Premium; otherwise captions over 280 characters fail on purpose.

**7. Make your first real post safely**
1. `python3 -m mkt doctor` and check every channel you turned on shows `connected: true`.
2. For the first week, turn on only one or two channels in `config/business.json`, and use the private
   settings: `YOUTUBE_PRIVACY=private`, `TIKTOK_MODE=inbox`.
3. Run the loop up to approval (`/publish` in Claude Code), approve **one** package, then
   `python3 -m mkt publish --dry-run` to see exactly what would go out.
4. Run `python3 -m mkt publish --package <id>` yourself and check the post on each platform.
5. Only then install the schedule from `scripts/cron.example`.

### 4. Run it
Open Claude Code in this folder (`cd marketing-department && claude`):

| Command | What happens |
|---|---|
| `/weekly-loop` | Track last week → Research → Write → Create → send everything to approval |
| `/research` `/write` `/create` `/publish` `/track` | one phase at a time |
| `/engage` | comment replies in your voice and keyword DMs |
| `/morning-brief` | the one-page brief, to Slack |
| `/dept-status` | what's waiting on you, and what's broken |

To put it on autopilot, `scripts/cron.example` has the schedule: approvals and publishing every 5 minutes,
keyword DMs every 15, the brief at 7:00, and the full loop on Monday morning.

---

## How "nothing goes live until you approve" is enforced

It is enforced in code (`mkt/publish.py`), not just asked of the agents in a prompt:

- A package publishes only if a **person** approved it: by Slack button (the request signature is
  verified), by ✅ reaction (the bot's own reactions are ignored), in the local dashboard, or at an
  interactive terminal (`python3 -m mkt approve <id>`). In Slack, only people on `SLACK_APPROVER_IDS` can
  approve. If that list is blank, anyone in the channel can, so always set it.
- At approval, the package is fingerprinted: captions, draft text, and the video file's SHA-256. If anything
  changes afterwards, the approval is void and the package goes back to the queue.
- `.claude/settings.json` denies the agents `mkt approve`, direct database access, `.env`, and editing the
  `mkt/` code itself.
- Comment replies are drafted and wait for your approval too (`engage.auto_reply` is `false`), and the email
  channel only ever creates a Gmail draft for you to send.

Two things go out without a per-item tap, and you can switch both off:
- **Keyword DMs.** With `engage.auto_dm: true` (the default), anyone who comments your keyword on Instagram
  gets the fixed `lead_magnet.dm_template` message as a private reply. You approve the wording once, in
  `config/business.json`. Set `auto_dm` to `false` to stop them.
- **Comment replies, if you turn on `engage.auto_reply`.** Leave it `false` to keep approving each reply.

Buttons in Slack need Slack to reach `python3 -m mkt serve` (set the app's Interactivity URL to
`https://<your-tunnel>/slack/interactions`, and set `SLACK_SIGNING_SECRET` and `DASHBOARD_PASSWORD` first).
If you don't want to expose anything, use reactions and thread replies instead: they're picked up by
`python3 -m mkt approvals sync`.

## How a post gets credit for a booked call or a sale

Every package gets a code (`p14` for "Reel #14"). Captions use placeholders that expand per channel:
- `{link}` becomes your booking URL with `utm_source=<channel>&utm_content=p14`.
- `{pay_link}` becomes your Stripe Payment Link with `client_reference_id=p14`.
- `{magnet_link}` becomes the tracked lead-magnet URL; `{keyword}` becomes `LOOP`.

Booked calls come from Google Calendar (event titles matching `booked_call_pattern`) or HubSpot meetings.
Revenue comes from paid Stripe Checkout Sessions. Attribution uses, in order: the code on the conversion
itself, then an earlier attributed call from the same email, then the contact's first-touch UTMs in HubSpot.
Anything unproven stays **unattributed**; nothing is guessed. Winners are the top 10% by a score that
weighs revenue and booked calls far above views.

---

## Honest limits
- **Platform rules still apply.** TikTok apps that haven't passed TikTok's audit can only post privately; use
  `TIKTOK_MODE=inbox` to finish posts in the app instead. Instagram needs a professional account and only allows
  one private-reply DM per comment, within 7 days. X's API tier decides your posting volume.
- **API versions age.** LinkedIn (`LINKEDIN_VERSION`) and Meta (`META_GRAPH_VERSION`) retire versions after
  about a year. If a call starts failing with a version error, bump the version.
- **Higgsfield costs credits** per generation; `HIGGSFIELD_MAX_GENERATIONS` caps each run.
- **The connectors are tested against recorded request shapes, not your live accounts.** Run
  `python3 -m mkt publish --dry-run` and a first post by hand on each channel before you trust the schedule.

## Project layout
```
CLAUDE.md                 orchestrator instructions
.claude/agents/           the 43 agents
.claude/commands/         /weekly-loop, /research, /write, /create, /publish, /track, /engage, ...
.claude/settings.json     permissions (agents can't approve or touch secrets)
.mcp.json                 Higgsfield MCP
config/                   business.json + brand-voice.md (examples included)
mkt/                      the toolbelt: connectors/, research, content, create, publish, engage, track, brief, server
mkt/dashboard/            the local dashboard
scripts/cron.example      the autopilot schedule
tests/                    python3 -m unittest discover -s tests
```

## Tests
```bash
python3 -m unittest discover -s tests
```
63 tests cover the approval gate (agents can't approve; edits after approval void it), Slack signature,
reaction and thread handling, attribution, the brief, keyword DMs, caption timing, every connector's request
shape, the dashboard's access rules, and a real ffmpeg render (1080×1920, captions burned in, -14 LUFS).
