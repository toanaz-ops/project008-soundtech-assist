"""Persistence: geometry, last page and recent scenes survive a restart.

The store is plain functions over one JSON file under
config.knowledge_dir() — no Qt — so the round trips are testable
without a QApplication. The window-level tests cover the wiring.
"""

import json

import pytest

pytest.importorskip("PySide6.QtWidgets")

from wing_parser.ui import state_store


# -- pure store logic ---------------------------------------------------


def test_save_then_load_round_trips_a_state(tmp_path):
    state = {
        "geometry": "aabbcc", "page": "diff", "recent": ["x.snap"],
        "consoles": [], "apply_delay": 5, "language": "en", "last_show": None, "author": "",
        "automix_mode": "draft",
    }
    state_store.save(tmp_path, state)
    assert state_store.load(tmp_path) == state


def test_load_without_a_file_yields_defaults(tmp_path):
    assert state_store.load(tmp_path) == {
        "geometry": None, "page": None, "recent": [], "consoles": [],
        "apply_delay": 5, "language": "en", "last_show": None, "author": "", "automix_mode": "draft",
    }


def test_load_of_corrupt_json_yields_defaults_not_an_exception(tmp_path):
    (tmp_path / state_store.STATE_FILE).write_text("{not json", encoding="utf-8")
    assert state_store.load(tmp_path)["recent"] == []


def test_normalize_drops_junk_and_keeps_known_shape():
    state = {
        "geometry": 12345,               # not a hex string
        "page": "no-such-page",          # not a PAGE_ORDER key
        "recent": ["ok.snap", 7, None],  # junk entries
        "extra": True,                   # unknown key
    }
    clean = state_store.normalize(state)
    assert clean == {
        "geometry": None, "page": None, "recent": ["ok.snap"], "consoles": [],
        "apply_delay": 5, "language": "en", "last_show": None, "author": "", "automix_mode": "draft",
    }


def test_normalize_refuses_a_scalar_where_a_list_belongs():
    """I2: a string is iterable, and iterating it yields characters.

    A hand-edited `ui-state.json` saying `"consoles": "192.168.1.1"` was
    read as eight one-character consoles, which `window_state`
    faithfully pushed into the ConnectBar dropdown. The field is a list
    or it is nothing.
    """
    clean = state_store.normalize(
        {"consoles": "192.168.1.1", "recent": "D:/x.snap"}
    )
    assert clean["consoles"] == []
    assert clean["recent"] == []


def test_remember_recent_moves_to_top_and_dedupes():
    recents = state_store.remember_recent(
        ["a.snap", "b.snap", "c.snap"], "b.snap"
    )
    assert recents == ["b.snap", "a.snap", "c.snap"]


def test_remember_recent_caps_the_list():
    seed = [f"f{i}.snap" for i in range(state_store.MAX_RECENT)]
    recents = state_store.remember_recent(seed, "new.snap")
    assert recents[0] == "new.snap"
    assert len(recents) == state_store.MAX_RECENT
    assert "f7.snap" not in recents


def test_forget_recent_removes_one_entry():
    recents = state_store.forget_recent(["a.snap", "b.snap"], "a.snap")
    assert recents == ["b.snap"]


def test_consoles_survive_a_save_and_load_round_trip(tmp_path):
    state = {
        "geometry": "aabbcc", "page": "diff", "recent": ["x.snap"],
        "consoles": ["192.168.1.10", "wing.local"], "apply_delay": 5,
        "language": "en", "last_show": None, "author": "", "automix_mode": "draft",
    }
    state_store.save(tmp_path, state)
    assert state_store.load(tmp_path) == state


def test_a_state_file_without_consoles_degrades_to_an_empty_list(tmp_path):
    (tmp_path / state_store.STATE_FILE).write_text(
        json.dumps({"geometry": None, "page": None, "recent": []}),
        encoding="utf-8",
    )
    assert state_store.load(tmp_path)["consoles"] == []


def test_remember_console_moves_an_address_to_the_top_without_duplicating_it():
    consoles = state_store.remember_console(
        ["192.168.1.10", "192.168.1.11", "192.168.1.12"], "192.168.1.11"
    )
    assert consoles == ["192.168.1.11", "192.168.1.10", "192.168.1.12"]


def test_remember_console_caps_the_list_at_max_recent():
    seed = [f"192.168.1.{i}" for i in range(state_store.MAX_RECENT)]
    consoles = state_store.remember_console(seed, "192.168.1.99")
    assert consoles[0] == "192.168.1.99"
    assert len(consoles) == state_store.MAX_RECENT
    assert "192.168.1.7" not in consoles


def test_remember_console_compares_plain_strings_not_paths():
    # Path() would normalize "wing.local/" and "wing.local" to the same
    # thing, and would treat "a/b" as a path with a parent -- addresses
    # are opaque strings, not filesystem paths.
    consoles = state_store.remember_console(
        ["wing.local/", "a/b"], "wing.local"
    )
    assert consoles == ["wing.local", "wing.local/", "a/b"]


def test_forget_console_removes_only_that_address():
    consoles = state_store.forget_console(
        ["192.168.1.10", "192.168.1.11"], "192.168.1.10"
    )
    assert consoles == ["192.168.1.11"]


# -- apply delay (F6) -----------------------------------------------------


def test_apply_delay_round_trips_through_save_and_load(tmp_path):
    state_store.save(tmp_path, {
        "geometry": None, "page": None, "recent": [], "consoles": [],
        "apply_delay": 12,
    })
    assert state_store.load(tmp_path)["apply_delay"] == 12


def test_apply_delay_is_in_defaults_and_defaults_to_five():
    assert state_store.DEFAULTS["apply_delay"] == 5


def test_a_state_file_without_apply_delay_degrades_to_the_default(tmp_path):
    (tmp_path / state_store.STATE_FILE).write_text(
        json.dumps({"recent": [], "consoles": []}), encoding="utf-8")
    assert state_store.load(tmp_path)["apply_delay"] == 5


@pytest.mark.parametrize("stored,expected", [
    (0, 3), (2, 3), (3, 3), (60, 60), (999, 60),
    ("five", 5), (None, 5), (True, 5), ([], 5),
])
def test_a_hand_edited_apply_delay_normalises_inside_three_to_sixty(stored, expected):
    assert state_store.normalize({"apply_delay": stored})["apply_delay"] == expected


# -- language (bilingual UI) -----------------------------------------------


def test_language_defaults_to_english():
    assert state_store.DEFAULTS["language"] == "en"


@pytest.mark.parametrize("stored,expected", [
    ("en", "en"), ("vi", "vi"), ("fr", "en"), ("VI", "en"), ("", "en"),
    (None, "en"), (7, "en"), (["vi"], "en"), (True, "en"),
])
def test_a_stored_language_outside_the_known_two_reads_as_english(stored, expected):
    assert state_store.normalize({"language": stored})["language"] == expected


def test_a_state_file_without_a_language_degrades_to_english(tmp_path):
    (tmp_path / state_store.STATE_FILE).write_text(
        json.dumps({"recent": []}), encoding="utf-8")
    assert state_store.load(tmp_path)["language"] == "en"


def test_save_language_keeps_every_other_field(tmp_path):
    state_store.save(tmp_path, {
        "geometry": "aabbcc", "page": "diff", "recent": ["x.snap"],
        "consoles": ["10.0.0.5"], "apply_delay": 12,
    })
    state_store.save_language(tmp_path, "vi")
    assert state_store.load(tmp_path) == {
        "geometry": "aabbcc", "page": "diff", "recent": ["x.snap"],
        "consoles": ["10.0.0.5"], "apply_delay": 12, "language": "vi", "last_show": None, "author": "", "automix_mode": "draft",
    }


# -- last show (wave 5, W8') ------------------------------------------------


def test_last_show_defaults_to_none():
    assert state_store.DEFAULTS["last_show"] is None


def test_last_show_round_trips_through_save_and_load(tmp_path):
    show = {"code": "AZ-1501", "name": "BIDV Gala", "venue": "GEM Center"}
    state_store.save(tmp_path, {"last_show": show})
    assert state_store.load(tmp_path)["last_show"] == show


@pytest.mark.parametrize("stored", [
    "AZ-1", 7, ["AZ-1"], {"name": "x"}, {"code": 5}, {"code": None}, None,
])
def test_a_junk_last_show_reads_as_none(stored):
    assert state_store.normalize({"last_show": stored})["last_show"] is None


def test_last_show_clamps_name_and_venue_to_eighty_and_drops_junk_keys():
    clean = state_store.normalize({"last_show": {
        "code": "AZ-1", "name": "n" * 200, "venue": 3, "extra": True}})
    assert clean["last_show"] == {"code": "AZ-1", "name": "n" * 80, "venue": ""}


# -- window wiring ------------------------------------------------------


@pytest.fixture
def isolated_state(qt_app, monkeypatch, tmp_path):
    from wing_parser import config

    monkeypatch.setenv("WING_DISABLE_LLM", "1")
    monkeypatch.setattr(
        config, "knowledge_dir", lambda override=None: tmp_path
    )
    from wing_parser.ui.main_window import MainWindow

    return tmp_path, MainWindow


def test_geometry_and_last_page_survive_close_and_reopen(isolated_state):
    tmp_path, MainWindow = isolated_state
    from PySide6.QtCore import QSize

    first = MainWindow(None)
    first.resize(1010, 604)
    first.switch_to("channels")
    first.close()
    second = MainWindow(None)
    assert second.size() == QSize(1010, 604)
    assert second.stack.currentWidget() is second.pages["channels"]


def test_recent_menu_lists_most_recent_first_and_opens(
        isolated_state, vu_path):
    tmp_path, MainWindow = isolated_state

    window = MainWindow(None)
    window._remember_recent(str(vu_path))
    other = tmp_path / "other.snap"
    other.write_text(vu_path.read_text(encoding="utf-8"), encoding="utf-8")
    window._remember_recent(str(other))
    labels = [a.text() for a in window._recent_menu.actions()]
    assert len(labels) == 2
    window._recent_menu.actions()[0].trigger()
    assert window.session is not None
    assert window.session.path == other


def test_opening_a_scene_records_it_in_the_recent_menu(
        isolated_state, vu_path, monkeypatch):
    _tmp_path, MainWindow = isolated_state
    from PySide6.QtWidgets import QFileDialog

    window = MainWindow(None)
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName",
        staticmethod(lambda *a, **k: (str(vu_path), "")),
    )
    window.open_file()
    labels = [a.text() for a in window._recent_menu.actions()]
    assert labels == [vu_path.name]


def test_clicking_a_missing_recent_entry_degrades_and_drops_it(
        isolated_state, monkeypatch):
    tmp_path, MainWindow = isolated_state
    from PySide6.QtWidgets import QMessageBox

    shown = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda *a, **k: shown.append(a))
    gone = tmp_path / "deleted.snap"
    gone.write_text("{}", encoding="utf-8")

    window = MainWindow(None)
    window._remember_recent(str(gone))
    gone.unlink()
    window._recent_menu.actions()[0].trigger()
    assert len(shown) == 1, "the operator is told the file is gone"
    labels = [a.text() for a in window._recent_menu.actions()]
    assert labels == [], "the dead entry is removed from the menu"
    assert window.session is None, "a missing file opens nothing"


def test_the_persisted_file_is_json_under_the_knowledge_dir(isolated_state):
    tmp_path, MainWindow = isolated_state
    window = MainWindow(None)
    window._remember_recent("x.snap")
    window.close()
    raw = json.loads(
        (tmp_path / state_store.STATE_FILE).read_text(encoding="utf-8")
    )
    assert raw["recent"] == ["x.snap"]
    assert raw["page"] == "doctor"
    assert isinstance(raw["geometry"], str)


def test_save_is_atomic_and_leaves_no_temp_file(tmp_path):
    state_store.save(tmp_path, {"language": "vi"})
    assert state_store.load(tmp_path)["language"] == "vi"
    assert [p.name for p in tmp_path.iterdir()] == [state_store.STATE_FILE]


def test_partial_save_skips_when_existing_state_is_unreadable(tmp_path):
    (tmp_path / state_store.STATE_FILE).mkdir()  # exists but read raises OSError
    state_store.save_language(tmp_path, "vi")  # must not raise or replace it
    assert (tmp_path / state_store.STATE_FILE).is_dir()
