# h3analyzer

Parses Heroes III HotA autosave folders (`NNN.GMk`, N = month/week/day) and builds
per-day timelines per player: gold, towns, heroes, army power, buildings.

    uv sync --extra dev
    uv run h3analyzer analyze "<path to save folder>" --out out/match1   # CSVs + report.html
    uv run pytest

Status: parser verified on HotA 44/10 (towns/heroes cross-checked against player counters
in all 51 saves of the sample match). Not done yet: mines/income, calibrated advantage score.
Army power uses unverified community AI values (`src/h3analyzer/data/creatures.json`).
