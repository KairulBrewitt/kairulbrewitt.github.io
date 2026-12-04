# Marketing strategy: TabiPlanner and TabiLog

Written 2026-12-04. The agent team reads this before planning a week. Change it when the numbers say so.

## Where we start
- Two Android apps on Google Play, each at "5+" installs, no ratings yet. Free with a banner, one payment
  for Pro (TabiPlanner) or Premium (TabiLog). No subscriptions, no accounts, offline.
- One developer, no ad budget assumed. So: organic short video first, store listing second,
  communities third, paid only once a creative has proven itself organically.
- The first goal is **learning which hooks bring installs**, not reach. Success at 90 days: a repeatable
  format per app that brings installs every week, 10+ ratings per app, and a known cost per install
  if we test paid.

## Positioning (one sentence each)
- **TabiPlanner**: your whole trip on one screen, from the spreadsheet you already have, with no signal.
  The competitor is Google Sheets, not other trip apps.
- **TabiLog**: a holiday budget for each person, in each currency, so nobody asks "how much do I have
  left?" ten times a day. The competitor is the envelope of cash and the shared note.
- **Together** (10% of posts): plan with TabiPlanner, spend with TabiLog. Same studio, same rules: no
  account, works offline, pay once.

## Who we talk to
Personas live in `config/apps/*.json`. Lead with these four, because their pain is visual and specific:
1. The spreadsheet planner going to Japan (TabiPlanner).
2. The off-the-rail-line day tripper with zero bars (TabiPlanner).
3. The parent holding three kids' holiday money (TabiLog).
4. Friends splitting one receipt four ways (TabiLog).

Japan first: it is the app's home turf (screens are Japan trips), the most planned trip in the
Australian and US Android audience, and it gives the generative videos a strong sense of place. Expand
to Korea, Europe and Southeast Asia once a format works.

## Channels, in order
| Channel | Why | Cadence |
|---|---|---|
| Instagram Reels (Trial reels for strangers) | Travel planners save and share reels; trial reels test hooks on non-followers. | 1 a day |
| TikTok | Same videos, biggest travel-planning discovery surface. | 1 a day |
| YouTube Shorts | Long-tail search ("japan itinerary app"), descriptions take a tracked Play link. | 4 a week |
| Google Play listing (ASO) | Where every install happens. Screenshots and the first line convert or lose the visit. | Review monthly |
| Communities (Reddit r/JapanTravel and r/JapanTravelTips, Facebook family-travel groups) | High intent. Value first, link only where the rules allow, posted by Kairul by hand. | 1 a week, drafted |
| Micro creators (travel families, Japan planners, 5k to 50k followers) | Borrowed trust. Free Pro codes, not payments, to start. | 3 outreach drafts a week |

LinkedIn, X and the newsletter are switched off in `config/business.json`; they do not reach this audience.

## Content: five formats, weekly mix
Set in `config/business.json` → `content_mix`. Each piece belongs to one app (or both) and one claim.

1. **How-to videos (3 a week)**: real screen, one feature, 15 to 30 seconds. Hook, the action at real
   speed, the result. Made from real screenshots and screen recordings by the screen-demo producer.
   Examples: paste a booking email into rows; split one receipt across three kids.
2. **Generative lifestyle videos (2 a week)**: people abroad living the moment the app helps with, made
   with Canva or Higgsfield video generation. A mum at a Kyoto konbini, kids holding their snacks, a
   phone glance and a smile. A couple at a rural Japanese station with no signal, phone out, calm. The
   phone screen is never generated: the shot hides it or the editor composites a real screenshot. These
   carry the emotion; the how-to videos carry the proof.
3. **POV / relatable (2 a week)**: text-on-screen over B-roll or screen. "POV: you're the parent holding
   everyone's yen." "Me opening FINAL_v3 (2).xlsx at Kyoto Station." Cheapest to make, often the most shared.
4. **Carousels (2 a week)**: saveable value. "A 10-day Japan itinerary template (CSV inside the app)",
   "How we gave three kids holiday money in yen". Instagram and TikTok photo mode.
5. **Community post (1 a week)**: a genuinely useful answer or template for a forum, drafted for Kairul.

Hook families to rotate (from the trial-reels work): recognition, pain named, specific number,
scenario mid-scene, watch-this demo, objection answered. The feedback loop moves the mix toward winners.

## Generative video rules (the honest version)
- Real app, real screens. Generated footage shows people, places and feelings; any visible phone UI is
  a real screenshot composited in the edit. If a shot needs to show the UI and compositing isn't
  possible, cut to the real screen recording instead.
- Label it. Instagram, TikTok and YouTube all require AI labels on realistic generated people. Captions
  say "Scenes generated, app screens real."
- No real people's likeness, no real brands or logos on signs, no children's faces in close-up (shoot
  kids from behind or as hands holding snacks).
- Spend is bounded: Canva's H3 Max engine first (cheapest), Seedance or Higgsfield only for a proven
  concept and with Kairul's go-ahead on the AI limit.

## Calendar (next six months)
| When | Moment | Lead with |
|---|---|---|
| Dec 2026 | Christmas/New Year trips, AU summer holidays | TabiLog (kids' holiday money), TabiPlanner offline day trips |
| Jan to Feb 2027 | Cherry blossom planning season, Japan bookings peak | TabiPlanner (import your sheet, paste bookings) |
| Late Mar to mid Apr 2027 | Sakura trips, AU Easter school holidays | Both: on-the-ground, offline, budgets |
| Apr to May 2027 | Golden Week, Northern summer planning | TabiPlanner (planning), TabiLog (families) |
| Jun to Jul 2027 | Northern summer holidays, AU winter school holidays | TabiLog (family budgets) |

The destination scout refreshes this monthly with dated sources.

## Measurement
- Every post gets a code. Play links carry it in `referrer=` (`python3 -m mkt apps link`), so Play
  Console's acquisition report counts store visits and installs per `utm_source` and `utm_campaign`.
- Weekly: export Play Console → Acquisition reports → CSV, then
  `python3 -m mkt apps import-play --app tabiplanner --file <csv>`. Installs feed the winner score
  (`install` weight in `config/business.json`).
- Instagram Reels can't carry links, so reels are scored on saves, shares and views, plus installs on the
  day they ran (an estimate, labelled as one). Comment-keyword DMs (TABI) give a measured path once
  Kairul switches on keyword DMs.
- North-star per app: installs per week from content. Guardrails: Pro/Premium purchases, ratings count.

## Flags found while reading the listings (for Kairul)
- TabiLog's listing says "No trackers, no analytics", but the app shows AdMob banners and Data safety
  declares device IDs shared. Play can treat that as misleading. Suggest rewording to "No account, no
  analytics in the app; the free version shows a banner ad."
- TabiPlanner's listing doesn't show the "Contains ads" label, but the free tier has a banner. Set
  "Contains ads" in Play Console → App content → Ads.
- TabiPlanner's Data safety declares Location collected and shared (likely AdMob); the listing says the
  trip is never uploaded. Both can be true, but the content never says "nothing leaves your phone".

## Non-negotiables
Nothing is posted, sent or changed in a store listing without Kairul's approval. No invented numbers,
reviews or testimonials. Pro and Premium features are always labelled as paid.
