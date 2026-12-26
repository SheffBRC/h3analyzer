# Translations of game terms and of the site

The site is available in Russian, English and Ukrainian (switcher RU / EN / UA in the header; the choice is kept in
`localStorage`, the first visit follows the browser language, `?lang=xx` forces one). How it is built:

- The server sends **language-neutral data**: canonical English game names and `{code, args}` for every sentence
  (errors, warnings, chronicle events, map notes). Matches saved in the cabinet stay valid in any language.
- `static/i18n/ui.js` – interface texts in three languages (English is the fallback for a missing key);
  `static/i18n/terms.js` – game terms (ru, uk; English is the identity); `static/i18n/core.js` – the runtime
  (`H3I.t`, `H3I.creature`, `H3I.event`, ...). Nothing is hard-coded in `index.html`; `tests/test_i18n.py` checks that
  the three dictionaries have the same keys and placeholders, that every server error/warning/event code has a text and
  that every creature/artifact/spell/skill/class/town the analyser can name has a translation.
- Player names, hero names, town names and the map name come from the save itself and are shown as they are.
- Add a language: add it to `LANGS`/`LOCALE` in `core.js`, a block in `ui.js` and `terms.js`, a block in `privacy.html`,
  a button in the header.

The Russian and Ukrainian names of units, artifacts, spells, skills, towns, buildings, objects and terrain in
`src/h3analyzer/web/static/i18n/terms.js` were written by hand from memory of the Russian client; the Ukrainian ones are
my own rendering (there is no official Ukrainian localisation of Heroes III). **They can differ from what your game shows.**
To fix a name, edit the string in `terms.js` (one entry per line, key = canonical English name from the game tables).

## Most worth checking (least certain)

- unit **Air Elemental**: ru `Воздушный элементаль`, uk `Повітряний елементаль`
- unit **Argali**: ru `Аргали`, uk `Аргалі`
- unit **Automaton**: ru `Автомат`, uk `Автомат`
- unit **Ayssid**: ru `Айссид`, uk `Айссід`
- unit **Bellwether Armadillo**: ru `Вожак броненосцев`, uk `Ватажок броненосців`
- unit **Crew Mate**: ru `Юнга`, uk `Юнга`
- unit **Dragon Fly**: ru `Драконья стрекоза`, uk `Драконяча бабка`
- unit **Dreadnought**: ru `Дредноут`, uk `Дредноут`
- unit **Earth Elemental**: ru `Земляной элементаль`, uk `Земляний елементаль`
- unit **Enchanter**: ru `Заклинатель`, uk `Заклинач`
- unit **Energy Elemental**: ru `Энергетический элементаль`, uk `Енергетичний елементаль`
- unit **Evil Eye**: ru `Злобное око`, uk `Лихе око`
- unit **Fangarm**: ru `Фангарм`, uk `Фангарм`
- unit **Fire Elemental**: ru `Огненный элементаль`, uk `Вогняний елементаль`
- unit **Gunslinger**: ru `Ганфайтер`, uk `Ганфайтер`
- unit **Haspid**: ru `Хаспид`, uk `Хаспід`
- unit **Ice Elemental**: ru `Ледяной элементаль`, uk `Крижаний елементаль`
- unit **Jotunn Warlord**: ru `Йотун-полководец`, uk `Йотун-воєначальник`
- unit **Juggernaut**: ru `Джаггернаут`, uk `Джаггернаут`
- unit **Kobold Foreman**: ru `Кобольд-десятник`, uk `Кобольд-десятник`
- unit **Magic Elemental**: ru `Магический элементаль`, uk `Магічний елементаль`
- unit **Magma Elemental**: ru `Магматический элементаль`, uk `Магмовий елементаль`
- unit **Mountain Ram**: ru `Горный баран`, uk `Гірський баран`
- unit **Olgoi-Khorkhoi**: ru `Олгой-хорхой`, uk `Олгой-хорхой`
- unit **Pit Lord**: ru `Повелитель бездны`, uk `Володар безодні`
- unit **Pixie**: ru `Пикси`, uk `Піксі`
- unit **Psychic Elemental**: ru `Психический элементаль`, uk `Психічний елементаль`
- unit **Seaman**: ru `Матрос`, uk `Матрос`
- unit **Sentinel Automaton**: ru `Автомат-страж`, uk `Автомат-вартовий`
- unit **Serpent Fly**: ru `Змеиная стрекоза`, uk `Зміїна бабка`
- unit **Sorceress**: ru `Чародейка`, uk `Чарівниця`
- unit **Sprite**: ru `Спрайт`, uk `Спрайт`
- unit **Storm Elemental**: ru `Штормовой элементаль`, uk `Штормовий елементаль`
- unit **Stormbird**: ru `Буревестник`, uk `Буревісник`
- unit **Water Elemental**: ru `Водяной элементаль`, uk `Водяний елементаль`
- unit **Wight**: ru `Привидение`, uk `Привид`
- unit **Wolf Raider**: ru `Налётчик на волке`, uk `Нападник на вовку`
- unit **Wraith**: ru `Призрак`, uk `Примара`
- unit **Yeti Runemaster**: ru `Йети-мастер рун`, uk `Єті-майстер рун`
- spell **Animate Dead**: ru `Оживление мертвецов`, uk `Оживлення мерців`
- skill **Armorer**: ru `Защита`, uk `Захист`
- class **Beastmaster**: ru `Повелитель зверей`, uk `Володар звірів`
- town **Bulwark**: ru `Бастион`, uk `Бастіон`
- town **Conflux**: ru `Сопряжение`, uk `Сполучення`
- object **Corpse**: ru `Останки`, uk `Останки`
- town **Cove**: ru `Причал`, uk `Причал`
- object **Cyclops Stockpile**: ru `Склад циклопов`, uk `Склад циклопів`
- class **Demoniac**: ru `Демонолог`, uk `Демоніст`
- spell **Dimension Door**: ru `Дверь в пространстве`, uk `Двері в просторі`
- town **Dungeon**: ru `Темница`, uk `Підземелля`
- skill **Estates**: ru `Владения`, uk `Володіння`
- town **Factory**: ru `Фабрика`, uk `Фабрика`
- spell **Frenzy**: ru `Неистовство`, uk `Несамовитість`
- object **Griffin Conservatory**: ru `Питомник грифонов`, uk `Розплідник грифонів`
- object **Hill Fort**: ru `Форт на холме`, uk `Форт на пагорбі`
- object **Imp Cache**: ru `Тайник бесов`, uk `Схованка бісів`
- skill **Interference**: ru `Помехи`, uk `Перешкоди`
- object **Keymaster**: ru `Палатка ключника`, uk `Намет ключника`
- object **Lean To**: ru `Навес`, uk `Навіс`
- object **Learning Stone**: ru `Камень знаний`, uk `Камінь знань`
- class **Planeswalker**: ru `Странник`, uk `Мандрівник`
- object **Redwood Observatory**: ru `Обсерватория из красного дерева`, uk `Обсерваторія з червоного дерева`
- terrain **Rough**: ru `Каменистая`, uk `Кам'яниста`
- object **Shrine**: ru `Святилище заклинаний`, uk `Храм заклять`
- spell **Slayer**: ru `Истребитель`, uk `Винищувач`

## Everything else

- **Artifacts** (162): all names are my translation; the original game's artifacts follow the Russian client's wording as I remember it, the HotA additions
  (ids 143-165: Horn of the Abyss, Charm of Eclipse, Seal of Sunset, Plate of Dying Light, Sleepkeeper, ...) are the least certain.
- **HotA creatures** of Cove, Factory and Bulwark (ids 151-199) are the least certain among the units.
