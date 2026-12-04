# The daily videos: one unique video per app, every day

Kairul's standing ask (2026-12-04): **one unique video for TabiPlanner and one for TabiLog every day**,
ready by 9 AM Sydney, drafted for approval. Nothing is posted until Kairul approves it.

## Hard rules
1. **Every video shows or mentions the app.** The app name is on screen the whole time (top pill) and on
   the end card. Lifestyle videos also show the app on the phone: the real screenshot is composited onto
   the green phone plate. A video with neither fails.
2. **Real screens only.** Never generate, draw or mock app UI. TabiLog has no screenshots yet
   (`assets/tabilog/` is empty), so until Kairul adds them the TabiLog phone shows a plain title card
   (app name and one-line promise), and no TabiLog how-to videos are made.
3. **Unique.** Never repeat a concept id in `/mnt/project-files/tabi-marketing/daily/log.json`; vary the
   place, hook family and claim day to day. When `plans/daily-concepts.json` runs out, write new
   concepts in the same shape.
4. **Facts** come from `config/apps/*.json`; `python3 -m mkt apps lint --app <app> --on-screen` passes on
   the on-screen text and the caption. Generated scenes are labelled ("Scenes generated, app screens real").
5. **Spend**: Canva `create-video` on the `h3max` engine with the `generic` guide only, at most one
   generation per app per day plus one retry. Any other engine needs Kairul's go-ahead.

## Steps (run from `marketing-department/`)
0. `pip install opencv-python-headless numpy pillow` if `python3 -c "import cv2"` fails. ffmpeg must be on PATH.
1. Read `log.json` (create it as `{"days": []}` if missing) and `plans/daily-concepts.json`. Pick today's
   concept for each app: alternate formats (TabiPlanner: lifestyle one day, how-to the next; TabiLog:
   lifestyle or POV), and lean toward the season (see `STRATEGY.md` calendar).
2. **Lifestyle**: write a 15 s, 4-beat Canva `create-video` spec like the samples: one beat is a
   first-person close-up with the phone upright, facing the camera, still, its whole screen "a flat,
   evenly lit, solid bright green rectangle, corners visible"; no readable signs or logos; children only
   as hands or from behind; no speech; an original music bed. Poll until done, then download the
   `download_url` with curl (media.canva.com is allowed).
   Then `python3 scripts/screen_composite.py work/comp-<app>.json` with the real screen for the green beat
   (TabiLog: the title card made by `scripts/title_card.py tabilog`), 4 short on-screen lines, the app name
   pill, the end card and the AI label. Check 4 frames yourself: the green must be fully covered.
3. **How-to** (TabiPlanner): `python3 scripts/screen_demo.py work/demo-<id>.json` from the concept's beats.
4. **POV**: text over a generated plate as in Lifestyle, or over real screens.
5. Write the caption (hook, 1 to 2 lines, CTA "Free on Google Play, link in bio", 3 to 5 hashtags, AI line
   when generated) and lint it.
6. Save to `/mnt/project-files/tabi-marketing/daily/<YYYY-MM-DD>/<app>.mp4` and `<app>-caption.txt`,
   append both concept ids to `log.json`, then post both videos with their captions in the project chat
   for Kairul's approval, attached as files. Say which app, the concept, and that nothing has been posted.
