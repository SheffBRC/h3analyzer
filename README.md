# h3analyzer

Parses Heroes III HotA autosave folders (`NNN.GMk`, N = month/week/day) and builds
per-day timelines per player: gold, towns, heroes, army power, buildings.

    uv sync --extra dev
    uv run h3analyzer analyze "<path to save folder>" --out out/match1   # CSVs + report.html
    uv run pytest

## Web UI

The page is available in Russian, English and Ukrainian (RU / EN / UA switcher; see `docs/translations.md`).

    uv run h3analyzer serve            # http://127.0.0.1:8000

Drop a match folder, `.GM1…` files or a `.zip` onto the page (or pick them with the buttons).
Files are analysed in memory and never stored. On loopback you can also type a local folder
path. Charts: win-probability index (weights adjustable live), gold, income, mines, army, towns,
hero levels, and a per-day snapshot (resources, towns with buildings and garrisons, heroes with
armies, skills, artifacts and spell books), a chronicle of events (captured towns, lost heroes,
army collapses; derived by diffing consecutive saves) and a map of towns, mines and hero positions
for the selected day. The map also shows the catalogue of all placed objects (neutral guards, resources,
artifacts, dwellings, banks, shrines...) with toggleable layers and an obstacle density layer built from scenery.
The terrain (dirt, sand, grass, snow, swamp, highlands, wasteland...), rivers and roads are drawn from the save's tile
records, and guards or items disappear from the map on the day they are defeated / picked up (the chronicle lists them). Multiplayer `.GM2` saves of versions 44.10/44.11 are decoded too (see `src/h3analyzer/gm2.py`);
older multiplayer formats (44.9) are analysed without heroes.

Live watching of a running game (checks once a minute, updates the charts when new saves appear):
- local server: type the folder path and press "Следить за партией";
- hosted server (Render etc.): press "Следить за папкой партии (в браузере)" (Chrome/Edge only).
  The browser polls the folder and uploads only new saves; the server keeps them in memory per session.

Accounts: optional Google sign-in and a personal cabinet that keeps analysed matches in the compact `.h3a` format
(~50 KB per match); see `docs/accounts.md` for the setup.

Privacy policy: `GET /privacy`.

API: `GET /api/health`, `GET /api/config`, `POST /api/analyze` (multipart `files`),
`POST /api/analyze-path` (`{"path": ...}`, enabled only when serving on 127.0.0.1),
`POST /api/folder-state` (same restriction), `POST /api/watch/sync` (multipart: `manifest`, `session`, `files`).
Limits: 300 files, 40 MB per file, 400 MB total, 128 MB per unpacked save.

Status: parser verified on HotA 44/10 (towns/heroes cross-checked against player counters
in all 51 saves of the sample match). Not done yet: mines/income, calibrated advantage score.
Army power uses unverified community AI values (`src/h3analyzer/data/creatures.json`).
