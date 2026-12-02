# The one-person marketing department

A 36-agent marketing team that runs inside Claude Code. It runs research → writing →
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
and keyword DMs, and the interactive 36-agent architecture map. Sample data is badged **SAMPLE** and
never touches your real database.

Requirements: Python 3.10+ (standard library only, nothing to `pip install`), ffmpeg, and
[Claude Code](https://claude.com/claude-code) for the agents.

---

## The 36 agents

| Phase | Agents |
|---|---|
| **Research** (7) | trend-spotter · buyer-question-miner · keyword-scout · competitor-analyst · news-scout · audience-insights · research-synthesizer |
| **Write** (8) | content-strategist · hook-writer · short-form-scriptwriter · linkedin-writer · newsletter-writer · caption-writer · brand-voice-editor · notion-sync |
| **Create** (8) | creative-director · video-generator · motion-graphics · image-designer · voice-director · voiceover-producer · video-editor · asset-qa |
| **Publish** (7) | approval-desk · revision-handler · scheduler · distributor · email-sender · community-manager · keyword-dm-responder |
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

### 3. Connect the services you use
Anything you skip is reported as skipped and never faked. `python3 -m mkt doctor` shows what's live.

| Service | What it does here | How to connect |
|---|---|---|
| **Slack** | approval desk `#content-approvals`, morning brief | App with bot scopes `chat:write`, `reactions:read`, `channels:history`, `groups:history`; set `SLACK_BOT_TOKEN`, `SLACK_APPROVALS_CHANNEL`, `SLACK_APPROVER_IDS` |
| **Notion** | drafts and the content queue | Internal integration → `NOTION_TOKEN`, then `python3 -m mkt notion setup --parent <page-id>` |
| **Higgsfield** | video clips, motion graphics, covers (MCP video engine) | Already in `.mcp.json`. In Claude Code run `/mcp` → higgsfield → sign in (paid plan; generations use credits) |
| **ElevenLabs** | narration plus word timings for captions | `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID` (`python3 -m mkt voice list`) |
| **Instagram** | Reels, comments, keyword DMs, insights | Business/Creator account plus a Meta app; long-lived token → `INSTAGRAM_ACCESS_TOKEN`, `INSTAGRAM_USER_ID` |
| **TikTok** | direct post (or send to your TikTok inbox) | `TIKTOK_CLIENT_KEY/SECRET`, then `python3 -m mkt auth tiktok` |
| **Google** | YouTube Shorts, Calendar (booked calls), Gmail (newsletter draft) | OAuth client (Desktop), then `python3 -m mkt auth google` |
| **LinkedIn** | text and video posts | App with Share on LinkedIn + OpenID, then `python3 -m mkt auth linkedin` |
| **X** | posts with video | OAuth 2.0 app, then `python3 -m mkt auth x` |
| **Stripe** | revenue | Restricted read key → `STRIPE_API_KEY` |
| **HubSpot** | first-touch attribution, meetings, call notes | Private app token → `HUBSPOT_TOKEN` |
| SerpApi (optional) | reliable Google Trends | `SERPAPI_KEY` (otherwise the free endpoints are used, and they rate-limit) |

Each OAuth helper opens the consent page, catches the redirect on `http://127.0.0.1:8765/callback`
(register that URI in the developer console), and writes the tokens to `.env`.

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
  verified and the user must be on `SLACK_APPROVER_IDS`), by ✅ reaction (the bot's own reactions are
  ignored), in the local dashboard, or at an interactive terminal (`python3 -m mkt approve <id>`).
- At approval, the package is fingerprinted: captions, draft text, and the video file's SHA-256. If anything
  changes afterwards, the approval is void and the package goes back to the queue.
- `.claude/settings.json` denies the agents `mkt approve`, direct database access, `.env`, and editing the
  `mkt/` code itself.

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
.claude/agents/           the 36 agents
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
