# Third-party notices

- `src/h3analyzer/data/creatures.json`: creature ids and names derive from
  [h3sed](https://github.com/suurjaak/h3sed) (MIT, Copyright 2020 Erki Suurjaak),
  as ported in [h3forge](https://github.com/WiverNz/h3forge). AI values are community
  figures and are unverified.
- `src/h3analyzer/data/names.json`: artifact, spell and skill ids/names also derive from
  [h3sed](https://github.com/suurjaak/h3sed) (MIT, Copyright 2020 Erki Suurjaak).
- Save-format knowledge was gained by reverse engineering HotA 44/10 saves and from the
  public format notes of h3forge and h3-map-objects. No code from those projects is included.

- `src/h3analyzer/gm2.py` documents the masking of the hero array in multiplayer saves; it was derived
  by analysing saves of 27 games and contains no game data (only a key layout table).

Heroes of Might and Magic III and Horn of the Abyss are trademarks of their respective owners.
This project contains no game assets and no savegames.
