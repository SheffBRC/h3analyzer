---
title: H3 Analyzer
emoji: 🏰
colorFrom: red
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# h3analyzer

Parses Heroes III HotA autosave folders (`NNN.GMk`, N = month/week/day) and builds
per-day timelines per player: gold, towns, heroes, army power, buildings.

    uv sync --extra dev
    uv run h3analyzer analyze "<path to save folder>" --out out/match1   # CSVs + report.html
    uv run pytest

## Web UI

    uv run h3analyzer serve            # http://127.0.0.1:8000

Drop a match folder, `.GM1…` files or a `.zip` onto the page (or pick them with the buttons).
Files are analysed in memory and never stored. On loopback you can also type a local folder
path. Charts: win-probability index (weights adjustable live), gold, income, mines, army, towns,
hero levels.

API: `GET /api/health`, `GET /api/config`, `POST /api/analyze` (multipart `files`),
`POST /api/analyze-path` (`{"path": ...}`, enabled only when serving on 127.0.0.1).
Limits: 300 files, 40 MB per file, 400 MB total, 128 MB per unpacked save.

Status: parser verified on HotA 44/10 (towns/heroes cross-checked against player counters
in all 51 saves of the sample match). Not done yet: mines/income, calibrated advantage score.
Army power uses unverified community AI values (`src/h3analyzer/data/creatures.json`).
