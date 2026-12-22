# Missing 1080p FSL & FuckingFast Checker

Scans all **1080p** entries from `vijay0157/movies-playlist` and lists only the movies where **neither FSL Server (`r2.cloudflarestorage.com`) nor FuckingFast (`fuckingfast.net`)** is available.

## Outputs
- `missing_1080p.txt` — human-readable list with title, quality, `filesdl.in` link, and available fallback servers (`Pixeldrain`, `10Gbps`, etc.)
- `missing_1080p.m3u` — M3U playlist of those entries
- `missing_1080p.json` — structured JSON report

## Setup on GitHub
1. Create a new GitHub repository and push the files in this folder to `main`.
2. Open **Actions → Check Missing 1080p FSL & FuckingFast → Run workflow** (it also runs daily at `04:00 UTC`).
