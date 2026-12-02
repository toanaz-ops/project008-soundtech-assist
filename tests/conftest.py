import json
import os
import tempfile
from pathlib import Path

import pytest

from wing_parser import WingScene, config

REPO_ROOT = Path(__file__).resolve().parents[1]
USER_FILES = REPO_ROOT / "user-files"


_HOME_VARS = ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA")
_GUARDED = _HOME_VARS + ("GIT_DIR", "GIT_WORK_TREE", config.LIBRARY_ENV_VAR)
_SAVED_ENV: dict = {}
_HOME_TMP: dict = {}


def pytest_sessionstart(session):
    """Tests never touch the real home, the in-repo library or an inherited git dir.

    Windows Path.home() reads USERPROFILE, so all four home variables are
    redirected before collection, and the library store defaults to a
    throwaway folder instead of the tracked `knowledge/library`.
    """
    _SAVED_ENV.update({k: os.environ.get(k) for k in _GUARDED})
    tmp = tempfile.TemporaryDirectory(prefix="pytest_home_")
    _HOME_TMP["dir"] = tmp
    for key in _HOME_VARS:
        os.environ[key] = tmp.name
    os.environ[config.LIBRARY_ENV_VAR] = str(Path(tmp.name) / "library")
    for key in ("GIT_DIR", "GIT_WORK_TREE"):
        os.environ.pop(key, None)


def pytest_sessionfinish(session, exitstatus):
    for key, value in _SAVED_ENV.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    tmp = _HOME_TMP.pop("dir", None)
    if tmp is not None:
        try:
            tmp.cleanup()
        except OSError:
            pass


def _mutated_scene(vu_path, tmp_path, mutate, name="mutated.snap"):
    """Load the sample scene with a caller-supplied mutation applied to its
    raw `ae_data`, without ever writing directly to the checked-in fixture.

    `mutate` receives `doc["ae_data"]` and edits it in place (e.g. flip a
    send's `on` flag, drop a dyn block). Later tasks that need a synthetic
    real-file variant import this rather than repeating the read/mutate/
    write dance each test in this suite already does by hand.
    """
    doc = json.loads(vu_path.read_text(encoding="utf-8"))
    mutate(doc["ae_data"])
    out = tmp_path / name
    out.write_text(json.dumps(doc), encoding="utf-8")
    return WingScene.load(out)


@pytest.fixture(scope="session")
def factory_path() -> Path:
    return USER_FILES / "factory-scene.snap"


@pytest.fixture(scope="session")
def vu_path() -> Path:
    return USER_FILES / "example-Vu.snap"


def _shut_down_qt(app) -> None:
    """Destroy every widget while the QApplication is still alive.

    Tests build top-level widgets and drop the Python reference without
    closing them. Left to interpreter shutdown, PySide6 6.12 destroys the
    QApplication first and then crashes (exit 0xC0000409) finishing off
    the orphaned widgets. Deleting them here, in order, avoids that.
    close() runs MainWindow.closeEvent, which saves ui-state.json: this is
    safe only while `_isolated_knowledge_dir` outlives this fixture.
    """
    import gc

    from PySide6.QtCore import QCoreApplication, QEvent

    gc.collect()
    for widget in app.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
    gc.collect()


@pytest.fixture(scope="session")
def qt_app():
    """One QApplication for the whole run; Qt permits only one.

    `importorskip` rather than a hard import: PySide6 is the optional
    `ui` extra, and the engine and CLI must stay testable on a machine
    with no GUI installed at all.
    """
    widgets = pytest.importorskip("PySide6.QtWidgets")
    app = widgets.QApplication.instance() or widgets.QApplication([])
    yield app
    _shut_down_qt(app)


@pytest.fixture(scope="session", autouse=True)
def _isolated_knowledge_dir(tmp_path_factory):
    """Point every test at a throwaway knowledge directory by default.

    Without this, the suite reads `config.knowledge_dir()`'s real default
    -- the in-repo `knowledge/toanaz/`. The README's own "Add a
    show-specific override" section tells a user to drop a `.yaml` file
    into `knowledge/toanaz/shows/`; doing that on a real checkout used to
    turn tests red, because tests that never pass an explicit
    `directory=` were silently reading whatever a user had actually put
    there. `knowledge/toanaz/classifier.yaml` ships with `channels: {}`,
    `buses: {}`, and `cuesheet: {}`, and the shipped `principles.yaml`
    holds `principles: []` -- no standing principle has been needed yet
    -- so an empty tmp directory (nothing on disk at all) resolves
    identically to the shipped default: both `layers._principles` calls
    yield `[]`. This costs no coverage. A test that deliberately needs
    the real in-repo directory opts in explicitly with
    `monkeypatch.delenv(config.ENV_VAR, ...)` or by constructing its own
    `directory=` fixture, the way `test_classifier_cache.py` and
    `test_advisory_resolver.py` already do.

    A plain `monkeypatch` fixture is function-scoped and cannot be
    requested from a session-scoped fixture, so the environment variable
    is set and restored by hand instead.
    """
    directory = tmp_path_factory.mktemp("knowledge")
    previous = os.environ.get(config.ENV_VAR)
    os.environ[config.ENV_VAR] = str(directory)
    yield directory
    if previous is None:
        os.environ.pop(config.ENV_VAR, None)
    else:
        os.environ[config.ENV_VAR] = previous


@pytest.fixture(autouse=True)
def _english_ui_language():
    """The UI language is a module global (`ui/texts.py`); reset it around
    every test so a test that sets Vietnamese, or `__main__.main` reading
    a saved choice, can never leak into the next one. Qt-free import."""
    from wing_parser.ui import texts

    texts.set_language("en")
    yield
    texts.set_language("en")


@pytest.fixture
def settle(qt_app):
    """Pump Qt events until predicate() holds; queued signals need this.

    Worker results arrive across a thread boundary and are only
    delivered while the event loop runs -- tests pump instead of sleep.
    """
    import time

    def _settle(predicate, limit_s=2.0):
        deadline = time.monotonic() + limit_s
        while time.monotonic() < deadline:
            if predicate():
                return True
            qt_app.processEvents()
            time.sleep(0.005)
        return False

    return _settle
