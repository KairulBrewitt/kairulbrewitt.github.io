---
description: "Phase 01 Research: run the seven research agents in parallel, then the synthesizer"
argument-hint: "[extra seed terms]"
---
Run the Research half of Phase 01.

1. In ONE message, launch these agents in parallel with the Agent tool: destination-scout, trend-spotter, buyer-question-miner, keyword-scout, competitor-analyst, news-scout, audience-insights. If the user gave extra seed terms ($ARGUMENTS), pass them to trend-spotter and keyword-scout as `--terms`.
2. When all seven are back, launch research-synthesizer and paste every report into its prompt.
3. Report back in 5 lines or fewer: top signals, ideas added (ids and scores), and any service that was skipped.
