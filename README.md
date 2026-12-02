# kairulbrewitt.github.io

The GitHub Pages **user site** for this account. It exists to serve two things at
the domain root, which a project site (`/minato-studio/`) cannot do:

- `app-ads.txt` — the IAB authorized-sellers file. AdMob crawls
  `https://kairulbrewitt.github.io/app-ads.txt` because that domain is the
  developer website on the TabiLog and TabiPlanner Play listings. Without it,
  both apps sit in "Limited ad serving".
- `index.html` — a redirect so the bare domain lands on the real site.

The site itself is at https://github.com/KairulBrewitt/minato-studio.

If a mediation partner is ever added in AdMob, its line goes in `app-ads.txt`
too, or that partner's demand stops serving.

## Also here

- `tabiplanner/`: the TabiPlanner landing page,
  https://kairulbrewitt.github.io/tabiplanner/. The Instagram bio links here;
  its Google Play buttons carry a UTM referrer (`?r=14` on the URL tags a
  specific reel) so Play Console can count where installs came from.
- `marketing/`: the TabiPlanner trial reels toolkit (100 reel scripts, the
  renderer, posting calendar, Instagram posting, learning loop and dashboard).
  See `marketing/README.md`. It is excluded from the Pages build by
  `_config.yml`.
- `marketing/ci/trial-reels.yml`: a GitHub workflow that posts due reels and
  pulls their views. Copy it to `.github/workflows/` to use it; it stays off
  until the `IG_USER_ID` and `IG_ACCESS_TOKEN` secrets exist.

The toolkit is also a Claude Code plugin:

```
/plugin install tabi-reels --marketplace KairulBrewitt/kairulbrewitt.github.io
```
