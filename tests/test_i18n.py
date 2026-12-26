"""The site speaks Russian, English and Ukrainian: every language must have the same keys and nothing may be hard-coded."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from h3analyzer.web import errors

STATIC = Path(__file__).parent.parent / "src" / "h3analyzer" / "web" / "static"
node = pytest.mark.skipif(shutil.which("node") is None, reason="node is needed to evaluate the dictionaries")


def _load(name: str, var: str) -> dict:
    code = f"global.window = {{}}; require({json.dumps(str(STATIC / 'i18n' / name))}); console.log(JSON.stringify(window.{var}));"
    return json.loads(subprocess.run(["node", "-e", code], check=True, capture_output=True, text=True).stdout)


@node
def test_ui_dictionaries_have_the_same_keys_and_no_empty_values():
    ui = _load("ui.js", "I18N_UI")
    assert set(ui) == {"ru", "en", "uk"}
    for lang in ("en", "uk"):
        assert set(ui[lang]) == set(ui["ru"]), (lang, set(ui["ru"]) ^ set(ui[lang]))
    for lang, d in ui.items():
        assert all(isinstance(v, str) and v.strip() for v in d.values()), lang
        for key, v in d.items():  # placeholders must match across languages
            assert sorted(re.findall(r"\{(\w+)\}", v)) == sorted(re.findall(r"\{(\w+)\}", ui["en"][key])), (lang, key)


@node
def test_every_server_error_code_has_a_translation():
    ui = _load("ui.js", "I18N_UI")
    for lang in ui:
        missing = [c for c in errors.MESSAGES if f"err.{c}" not in ui[lang]]
        assert not missing, (lang, missing)


@node
def test_every_event_and_warning_code_is_rendered():
    ui = _load("ui.js", "I18N_UI")
    src = (Path(__file__).parent.parent / "src" / "h3analyzer")
    text = "\n".join(p.read_text() for p in (src / "web").glob("*.py"))
    events = set(re.findall(r'_ev\(\s*ref,[^"]*"[a-z_]+", \w+,\s*"([a-z_]+)"', text)) | set(re.findall(r'"code": "([a-z_]+)"', (src / "web" / "mapobjects.py").read_text()))
    assert {"town_captured", "hero_lost", "region_cleared", "guards_defeated"} <= events
    for code in events:
        assert f"ev.{code}" in ui["en"], code
    for code in re.findall(r'warning\("([a-z_]+)"', text) + ["heroes_not_found"]:
        assert f"wr.{code}" in ui["en"], code


@node
def test_term_dictionaries_cover_the_same_names():
    terms = _load("terms.js", "I18N_TERMS")
    assert set(terms) == {"ru", "uk"}
    for kind, names in terms["ru"].items():
        assert set(terms["uk"][kind]) == set(names), kind
        assert all(isinstance(v, str) and v for v in names.values()) and all(isinstance(v, str) and v for v in terms["uk"][kind].values())


def test_game_names_in_the_data_tables_are_all_translated():
    """Every creature / artifact / spell / skill the analyser can name has a translation."""
    node_ok = shutil.which("node")
    if not node_ok:
        pytest.skip("node is needed")
    from h3analyzer import creatures, names

    terms = _load("terms.js", "I18N_TERMS")["ru"]
    tables = names._tables()
    assert not [n for n in tables["artifacts"].values() if n not in terms["artifact"]]
    assert not [n for n in tables["spells"].values() if n not in terms["spell"]]
    assert not [n for n in tables["skills"] if n not in terms["skill"]]
    assert not [n for n in names.HERO_CLASSES if n not in terms["class"]]
    assert not [n for n in names.TOWN_TYPES.values() if n not in terms["town"]]
    assert not [creatures.name(i) for i in creatures.table() if creatures.name(i) not in terms["creature"]]


def test_pages_have_no_hard_coded_cyrillic_outside_the_dictionaries():
    """index.html is language-neutral: all of its texts come from i18n/ui.js."""
    html = (STATIC / "index.html").read_text()
    assert not re.search(r"[А-Яа-яЁёІіЇїЄє]", html)
    for lang in ("ru", "en", "uk"):
        assert f'data-lang="{lang}"' in html


def test_backend_modules_emit_no_russian_text():
    src = Path(__file__).parent.parent / "src" / "h3analyzer" / "web"
    for p in src.glob("*.py"):
        assert not re.search(r"[А-Яа-я]", p.read_text()), p.name
