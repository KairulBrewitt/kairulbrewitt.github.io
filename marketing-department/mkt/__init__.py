"""mkt: the toolbelt behind the one-person marketing department.

Deterministic work lives here: API calls, storage, ffmpeg, the approval gate,
attribution maths. Judgment (what to say, what to make, what won) lives in the
Claude Code agents under .claude/agents/, which call this package through
`python3 -m mkt ...`.
"""

__version__ = "1.0.0"
