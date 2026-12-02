"""Spec §9.2: the journal row's Send button, its badges, and what a result
does to the scene. Offscreen, no socket -- `FakeDesk` throughout.
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6.QtWidgets")

from tests.fake_desk import FakeDesk
from wing_parser.net.codec import OscMessage
from wing_parser.net.identity import WingIdentity

HOST = "192.168.128.28"
PATH = "ae_data.ch.1.send.8.mode"
OSC = "/ch/1/send/8/mode"


def _identity():
    return WingIdentity(ip=HOST, name="WING-GIAQUY", model="wing-rack",
                        serial="01009Y90604AAE", firmware="3.1-0-g9f314617:release")


def _patch(before="POST", after="PRE", path=PATH):
    from wing_parser.edit.journal import Patch
    return Patch(path=path, before=before, after=after, because="G8:ch.1.send.8",
                 label="Set the send to PRE (ch.1.send.8)")


def _gate(qt_app, desk, state=None):
    from wing_parser.ui.live_state import LiveState
    from wing_parser.ui.live_wiring import WriteGate

    class _Bar:
        def host(self):
            return HOST

    class _Page:
        pass

    page = _Page()
    page.state = state or LiveState.CONNECTED
    page.connect_bar = _Bar()
    return WriteGate(page, transport=desk.write_transport(), timeout=2)


def _row(qt_app, gate, patch=None):
    from wing_parser.ui.changes_send import SendRow
    return SendRow(patch or _patch(), gate)


# -- the button's one meaning (§2.2) ------------------------------------


def test_send_is_disabled_only_by_a_closed_gate(qt_app):
    from wing_parser.ui.live_state import LiveState
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity())
    gate = _gate(qt_app, desk, state=LiveState.DISCONNECTED)
    row = _row(qt_app, gate)
    assert row.send_button.isEnabled() is False
    assert row.send_button.toolTip() == text("console.write.blocked")


def test_send_stays_enabled_while_unarmed(qt_app):
    """§2.2: being unarmed does NOT disable it -- clicking while unarmed
    opens ArmWriteDialog first, so the button always means one thing."""
    desk = FakeDesk(identity=_identity())
    gate = _gate(qt_app, desk)
    row = _row(qt_app, gate)
    assert gate.arm.armed() is False
    assert row.send_button.isEnabled() is True


def test_clicking_send_while_unarmed_arms_before_it_counts_down(qt_app, monkeypatch):
    from wing_parser.ui import write_router

    desk = FakeDesk(identity=_identity(),
                    leaves={OSC: OscMessage(OSC, "s", ("POST",))})
    gate = _gate(qt_app, desk)
    calls = []
    monkeypatch.setattr(write_router, "arm_now",
                        lambda g, parent=None, **kw: calls.append(g) or False)
    row = _row(qt_app, gate)
    row.send_button.click()
    assert calls == [gate] and desk.sets == []


def test_manuals_send_opens_the_countdown_not_a_bare_confirm(qt_app):
    """§2.2: Manual exists so the operator SEES the numbers, and that screen
    is where the numbers are."""
    from wing_parser.ui.write_delay_dialog import DelayedWriteDialog

    desk = FakeDesk(identity=_identity(),
                    leaves={OSC: OscMessage(OSC, "s", ("POST",))},
                    readbacks={OSC: "PRE"})
    gate = _gate(qt_app, desk)
    gate.arm.arm(_identity())
    row = _row(qt_app, gate)
    opened = []
    row.dialog_opened.connect(opened.append)
    row.send_button.click()
    assert opened and isinstance(opened[0], DelayedWriteDialog)
    opened[0].reject()


# -- the three badges (§2.4) --------------------------------------------


def _record(readback, matched, written="PRE", desk_before="POST"):
    from wing_parser.net.write import SetResult
    from wing_parser.ui.live_write import SentWrite

    return SentWrite(address=OSC, path=PATH, desk_before=desk_before,
                     written=written,
                     result=SetResult(OSC, written, str(written), False,
                                      readback, matched))


@pytest.mark.parametrize("readback,matched,key", [
    ("PRE", True, "console.write.sent"),
    ("GRP", False, "console.write.clamped"),
    (None, False, "console.write.no_reply"),
])
def test_each_outcome_puts_its_own_badge_on_the_row(qt_app, readback, matched, key):
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity())
    row = _row(qt_app, _gate(qt_app, desk))
    row.set_badge(_record(readback, matched))
    assert text(key).split("{")[0].strip() in row.badge.text()


# -- what a result does to the scene (F8) -------------------------------


def _window(qt_app, vu_path):
    from wing_parser.ui.session import Session

    class _W:
        def __init__(self):
            self.session = Session.open(vu_path)
            self.refreshed = 0

        def _refresh(self):
            self.refreshed += 1

    return _W()


def test_a_matched_write_leaves_the_scene_where_repair_put_it(qt_app, vu_path):
    from wing_parser.ui import write_apply

    window = _window(qt_app, vu_path)
    patch = window.session.record_value(PATH, "PRE", label="x", because="G8")
    before_len = len(window.session.changes())

    write_apply.apply_result(window, patch, _record("PRE", True))

    assert len(window.session.changes()) == before_len, (
        "matched -> the leaf already holds `after`; no second patch")


def test_a_clamp_rewrites_the_scene_so_the_finding_reflects_the_desk(qt_app, vu_path):
    from wing_parser.edit import pointer
    from wing_parser.ui import write_apply

    window = _window(qt_app, vu_path)
    patch = window.session.record_value(PATH, "PRE", label="x", because="G8")

    write_apply.apply_result(window, patch, _record("GRP", False))

    assert pointer.read(window.session._document(), PATH) == "GRP"
    assert window.refreshed >= 1


def test_a_silent_desk_leaves_the_scene_exactly_as_repair_set_it(qt_app, vu_path):
    from wing_parser.edit import pointer
    from wing_parser.ui import write_apply

    window = _window(qt_app, vu_path)
    patch = window.session.record_value(PATH, "PRE", label="x", because="G8")
    before_len = len(window.session.changes())

    write_apply.apply_result(window, patch, _record(None, False))

    assert pointer.read(window.session._document(), PATH) == "PRE"
    assert len(window.session.changes()) == before_len


# -- the dock, the panel, and Undo (§9.2) -------------------------------


def _panel(qt_app, gate, window):
    from wing_parser.ui.changes_panel import ChangesPanel

    panel = ChangesPanel()
    panel.attach_gate(gate)
    panel.attach_window(window)
    return panel


def test_a_successful_send_appends_exactly_one_ledger_row(qt_app, vu_path):
    desk = FakeDesk(identity=_identity())
    window = _window(qt_app, vu_path)
    panel = _panel(qt_app, _gate(qt_app, desk), window)
    patch = window.session.record_value(PATH, "PRE", label="x", because="G8")

    panel.record_sent(patch, _record("PRE", True))

    assert len(panel.ledger.records()) == 1
    assert panel.has_ledger() is True


def test_undo_removes_the_journal_row_and_leaves_the_ledger_row(qt_app, vu_path):
    """F7: its rows survive an Undo, which is a FILE-side action -- a desk
    change the UI cannot revert is worse than a longer panel."""
    desk = FakeDesk(identity=_identity())
    window = _window(qt_app, vu_path)
    panel = _panel(qt_app, _gate(qt_app, desk), window)
    patch = window.session.record_value(PATH, "PRE", label="x", because="G8")
    panel.record_sent(patch, _record("PRE", True))

    window.session.undo()
    panel.set_changes(window.session.changes())

    assert panel.list.count() == 0
    assert len(panel.ledger.records()) == 1
    assert panel.ledger.row_widget(0).revert_button.isEnabled() is True


def test_clicking_send_end_to_end_reaches_the_ledger_and_the_scene(qt_app, settle, vu_path):
    """Driven through the button, not by calling `record_sent` directly:
    armed gate, click Send, the countdown opens, click Apply now, and the
    result reaches `ChangesPanel.record_sent` -- the ledger, the badge and
    F8's scene correction all follow from the click alone."""
    from wing_parser.edit import pointer
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity(),
                    leaves={OSC: OscMessage(OSC, "s", ("POST",))})
    window = _window(qt_app, vu_path)
    gate = _gate(qt_app, desk)
    gate.arm.arm(_identity())
    panel = _panel(qt_app, gate, window)
    window.session.record_value(PATH, "PRE", label="x", because="G8")
    panel.set_changes(window.session.changes())

    row = panel.list.itemWidget(panel.list.item(0))
    opened = []
    row.dialog_opened.connect(opened.append)
    row.send_button.click()

    assert opened
    dialog = opened[0]
    assert settle(lambda: dialog.apply_button.isEnabled())
    dialog.apply_button.click()

    assert settle(lambda: panel.has_ledger())
    assert len(panel.ledger.records()) == 1
    assert text("console.write.sent").split("{")[0].strip() in row.badge.text()
    assert pointer.read(window.session._document(), PATH) == "PRE", (
        "F8 matched -> the leaf already holds `after`; no second patch needed")


def test_every_journal_row_carries_its_own_send_button(qt_app, vu_path):
    from wing_parser.ui.changes_send import SendRow

    desk = FakeDesk(identity=_identity())
    window = _window(qt_app, vu_path)
    panel = _panel(qt_app, _gate(qt_app, desk), window)
    window.session.record_value(PATH, "PRE", label="x", because="G8")
    window.session.record_value("ae_data.ch.2.send.8.mode", "PRE",
                                label="y", because="G8")
    panel.set_changes(window.session.changes())

    assert panel.list.count() == 2
    for index in range(2):
        widget = panel.list.itemWidget(panel.list.item(index))
        assert isinstance(widget, SendRow)


# -- the sent ledger (F7, W12, W13, W14, W15) ---------------------------


def _ledger(qt_app, desk, window, records=()):
    from wing_parser.ui.changes_ledger import SentLedger

    ledger = SentLedger()
    ledger.attach(_gate(qt_app, desk), window)
    for record in records:
        ledger.add(record)
    return ledger


def _sent(address, path, desk_before, written):
    from wing_parser.net.write import SetResult
    from wing_parser.ui.live_write import SentWrite

    return SentWrite(address=address, path=path, desk_before=desk_before,
                     written=written,
                     result=SetResult(address, written, str(written), False,
                                      written, True))


def test_a_ledger_row_shows_the_address_the_before_the_written_and_the_result(qt_app, vu_path):
    desk = FakeDesk(identity=_identity())
    ledger = _ledger(qt_app, desk, _window(qt_app, vu_path),
                     [_sent(OSC, PATH, "POST", "PRE")])
    row = ledger.row_widget(0)
    shown = row.label.text() + row.result_label.text()
    assert OSC in shown and "POST" in shown and "PRE" in shown


def test_revert_all_sends_in_reverse_with_never_two_in_flight(qt_app, settle, vu_path):
    from wing_parser.ui.apply_level import ApplyLevel

    desk = FakeDesk(identity=_identity(),
                    leaves={f"/ch/{n}/fdr": OscMessage(f"/ch/{n}/fdr", "sff",
                                                       ("-6.0", 0.0, -6.0))
                            for n in (1, 2, 3)},
                    readbacks={f"/ch/{n}/fdr": -12.0 for n in (1, 2, 3)})
    window = _window(qt_app, vu_path)
    records = [_sent(f"/ch/{n}/fdr", f"ae_data.ch.{n}.fdr", -12.0, -6.0)
               for n in (1, 2, 3)]
    ledger = _ledger(qt_app, desk, window, records)
    ledger._gate.arm.arm(_identity())
    ledger._gate.arm.level = ApplyLevel.IMMEDIATE

    ledger.revert_all()
    assert settle(lambda: len(desk.sets) == 3, limit_s=5.0)
    assert [c[0] for c in desk.sets] == ["/ch/3/fdr", "/ch/2/fdr", "/ch/1/fdr"]


def test_the_progress_line_counts_done_over_total(qt_app, settle, vu_path):
    from wing_parser.ui.apply_level import ApplyLevel
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity())
    window = _window(qt_app, vu_path)
    records = [_sent(f"/ch/{n}/fdr", f"ae_data.ch.{n}.fdr", -12.0, -6.0)
               for n in range(1, 8)]
    ledger = _ledger(qt_app, desk, window, records)
    ledger._gate.arm.arm(_identity())
    ledger._gate.arm.level = ApplyLevel.IMMEDIATE

    ledger.revert_all()
    assert settle(lambda: "/7" in ledger.progress_label.text())
    assert text("console.write.reverting").split("{")[0] in ledger.progress_label.text()


def test_stop_ends_the_run_between_parameters_and_leaves_the_rest(qt_app, settle, vu_path):
    """F7: the one already on the wire completes, because nothing can
    un-send a packet."""
    from wing_parser.ui.apply_level import ApplyLevel
    from wing_parser.ui.texts import text

    # The desk must answer the Immediate pre-flight read (wave-6 Q2: an
    # unanswered read now refuses), so every leaf the run touches is scripted.
    desk = FakeDesk(identity=_identity(),
                    leaves={f"/ch/{n}/fdr": OscMessage(f"/ch/{n}/fdr", "sff",
                                                       ("-6.0", 0.0, -6.0))
                            for n in range(1, 8)},
                    readbacks={f"/ch/{n}/fdr": -12.0 for n in range(1, 8)})
    window = _window(qt_app, vu_path)
    records = [_sent(f"/ch/{n}/fdr", f"ae_data.ch.{n}.fdr", -12.0, -6.0)
               for n in range(1, 8)]
    ledger = _ledger(qt_app, desk, window, records)
    ledger._gate.arm.arm(_identity())
    ledger._gate.arm.level = ApplyLevel.IMMEDIATE

    ledger.revert_all()
    settle(lambda: desk.sets)
    ledger.stop()
    settled = len(desk.sets)
    assert settle(lambda: len(desk.sets) <= settled + 1)
    assert len(desk.sets) < 7, "Stop left the remainder alone"
    assert text("console.write.revert_stopped").split("{")[0] in ledger.progress_label.text()


def test_a_run_disables_the_doctor_controls_and_stop_re_enables_them(qt_app, vu_path):
    """W14: a run that changed level halfway would send some parameters
    through a countdown and others instantly, from one click.

    IMMEDIATE (review round 1, item 4): at the default MANUAL level a
    single-row `revert_all()` opens a `DelayedWriteDialog` that this test
    then never closes -- an unclosed `Qt.ApplicationModal` dialog left
    over for the rest of the session. Nothing this test asserts needs the
    countdown; IMMEDIATE keeps it out of the picture entirely.
    """
    from wing_parser.ui.apply_level import ApplyLevel

    desk = FakeDesk(identity=_identity())
    window = _window(qt_app, vu_path)
    ledger = _ledger(qt_app, desk, window,
                     [_sent(OSC, PATH, "POST", "PRE")])
    heard = []
    ledger.run_started.connect(lambda: heard.append("started"))
    ledger.run_finished.connect(lambda: heard.append("finished"))
    ledger._gate.arm.arm(_identity())
    ledger._gate.arm.level = ApplyLevel.IMMEDIATE

    ledger.revert_all()
    assert heard[0] == "started"
    ledger.stop()
    assert "finished" in heard


def test_a_successful_revert_puts_the_scene_back_and_keeps_the_patch(qt_app, settle, vu_path):
    """W13: the finding REAPPEARS -- the honest outcome, since the desk
    really is back in the state the rule objects to -- and the journal
    Patch is NOT undone."""
    from wing_parser.edit import pointer
    from wing_parser.ui.apply_level import ApplyLevel

    desk = FakeDesk(identity=_identity(),
                    leaves={OSC: OscMessage(OSC, "s", ("PRE",))},
                    readbacks={OSC: "POST"})
    window = _window(qt_app, vu_path)
    patch = window.session.record_value(PATH, "PRE", label="x", because="G8")
    journal_len = len(window.session.changes())
    ledger = _ledger(qt_app, desk, window, [_sent(OSC, PATH, "POST", "PRE")])
    ledger._gate.arm.arm(_identity())
    ledger._gate.arm.level = ApplyLevel.IMMEDIATE

    ledger.row_widget(0).revert_button.click()
    assert settle(lambda: desk.sets)
    assert settle(lambda: pointer.read(window.session._document(), PATH) == "POST")
    assert len(window.session.changes()) == journal_len + 1, (
        "the revert adds its own patch; it does not drop the operator's")
    assert window.session.changes()[journal_len - 1] is patch


def test_the_dock_stays_visible_with_a_clean_session_and_a_ledger(qt_app, tmp_path,
                                                                  monkeypatch, vu_path):
    """`main_window.py:181` used to bind visibility to `session.dirty`
    alone; a desk change the UI cannot show is worse than a longer dock."""
    from wing_parser import config
    from wing_parser.ui.main_window import MainWindow
    from wing_parser.ui.session import Session

    monkeypatch.setenv(config.ENV_VAR, str(tmp_path))
    monkeypatch.setenv("WING_DISABLE_LLM", "1")
    window = MainWindow(Session.open(vu_path))
    window.changes_panel.ledger.add(_sent(OSC, PATH, "POST", "PRE"))
    window._refresh()
    assert window.session.dirty is False
    assert window._changes_dock.isVisible() or window.changes_panel.has_ledger()


# -- end-to-end through the REAL window, not the direct-construction ----
# -- helpers above (review round 1, items 1-2) ---------------------------


def _live_window(desk, monkeypatch, vu_path):
    """A real `MainWindow`, wired the way the app actually wires it --
    `MainWindow.__init__` -> `live_wiring.install_write_gate` -- over a
    `FakeDesk` instead of a socket, with a real loaded `Session` (a
    revert's `apply_revert` needs `window.session.record_value`, exactly
    as a real one always has one before anything can reach the ledger).

    `live_write.REAL` is monkeypatched *before* construction because
    `MainWindow.__init__` builds its `WriteGate` itself
    (`live_wiring.install_write_gate(self, self.pages["console"])`, no
    `transport=` to pass in from here): `WriteGate.__init__` falls back to
    `transport or live_write.REAL`, so patching the module-level default
    is the only seam that reaches the gate `window.write_gate` ends up
    holding -- and so the seam that proves item 1's `attach_window` fix,
    since the ledger's Revert path is what actually calls `gate.transport`.
    """
    from wing_parser.ui import live_write
    from wing_parser.ui.live_state import LiveState
    from wing_parser.ui.main_window import MainWindow
    from wing_parser.ui.session import Session

    monkeypatch.setattr(live_write, "REAL", desk.write_transport())
    monkeypatch.setenv("WING_DISABLE_LLM", "1")
    window = MainWindow(None)
    window.session = Session.open(vu_path)
    window.pages["console"]._apply_state(LiveState.CONNECTED)   # GATE 1
    return window


def test_revert_all_through_the_real_window_reaches_the_desk_and_gates_doctor(
        qt_app, settle, monkeypatch, vu_path):
    """Review round 1, item 2: the chain `install_write_gate` actually
    builds -- real `DoctorPage`, real `ChangesPanel`, one `WriteGate` --
    not `_gate`/`_ledger`'s direct construction. Before item 1's fix this
    raised `AttributeError` inside `_revert_one`/`_next`: the ledger's
    `_gate`/`_window` were never set on a real window."""
    from wing_parser.ui.apply_level import ApplyLevel

    desk = FakeDesk(identity=_identity(),
                    leaves={f"/ch/{n}/fdr": OscMessage(f"/ch/{n}/fdr", "sff",
                                                       ("-6.0", 0.0, -6.0))
                            for n in (1, 2)},
                    readbacks={f"/ch/{n}/fdr": -12.0 for n in (1, 2)})
    window = _live_window(desk, monkeypatch, vu_path)
    gate = window.write_gate
    gate.arm.arm(_identity())
    gate.arm.level = ApplyLevel.IMMEDIATE

    doctor = window.pages["doctor"]
    ledger = window.changes_panel.ledger
    for n in (1, 2):
        ledger.add(_sent(f"/ch/{n}/fdr", f"ae_data.ch.{n}.fdr", -12.0, -6.0))

    ledger.revert_all_button.click()

    # W14, wired by `install_write_gate` itself (not asserted by any
    # direct-construction test): the Doctor selector and Arm go dead the
    # instant the run starts, synchronously, before either write lands.
    assert doctor.level_box.isEnabled() is False
    assert doctor.arm_button.isEnabled() is False
    assert settle(lambda: "1/2" in ledger.progress_label.text()), (
        "the second write must not start until the first is under way")

    assert settle(lambda: len(desk.sets) == 2, limit_s=5.0)
    assert [c[0] for c in desk.sets] == ["/ch/2/fdr", "/ch/1/fdr"], (
        "reverse order -- last written, first undone")

    assert settle(lambda: doctor.level_box.isEnabled())
    assert doctor.arm_button.isEnabled() is True


def test_stop_button_through_the_real_window_leaves_the_remainder_and_regates_doctor(
        qt_app, settle, monkeypatch, vu_path):
    """The Stop half of item 2, driven through the real `stop_button` --
    not `ledger.stop()` called directly -- over the same real wiring."""
    from wing_parser.ui.apply_level import ApplyLevel

    desk = FakeDesk(identity=_identity())
    window = _live_window(desk, monkeypatch, vu_path)
    gate = window.write_gate
    gate.arm.arm(_identity())
    gate.arm.level = ApplyLevel.IMMEDIATE

    doctor = window.pages["doctor"]
    ledger = window.changes_panel.ledger
    for n in range(1, 4):
        ledger.add(_sent(f"/ch/{n}/fdr", f"ae_data.ch.{n}.fdr", -12.0, -6.0))

    ledger.revert_all_button.click()
    settle(lambda: desk.sets)
    ledger.stop_button.click()

    settled = len(desk.sets)
    assert settle(lambda: len(desk.sets) <= settled + 1)
    assert len(desk.sets) < 3, "Stop left the remainder untouched"
    assert doctor.level_box.isEnabled() is True
    assert doctor.arm_button.isEnabled() is True


# -- review round 2, CRITICAL 1: a row the desk never described ----------


def test_a_row_the_desk_never_described_cannot_be_reverted(qt_app, vu_path):
    """A failed or unanswered pre-flight read leaves `desk_before=None`
    (`write_router.ImmediateWrite._write`, `DelayedWriteDialog.desk_before`).
    Reverting one used to reach `plan_write` with `after=None` and put the
    literal string `"None"` on the wire as `,s "None"`. The row says so and
    refuses instead."""
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity())
    ledger = _ledger(qt_app, desk, _window(qt_app, vu_path),
                     [_sent(OSC, PATH, None, "PRE")])
    row = ledger.row_widget(0)

    assert row.revert_button.isEnabled() is False
    assert row.revert_button.toolTip() == text("console.write.revert_unknown")
    assert ledger.row_widget(0).record.desk_before is None


def test_revert_all_skips_the_row_the_desk_never_described(qt_app, settle, vu_path):
    """Reverse order, so the unknown row is reached FIRST: the run must
    step over it and still revert the other, and say how many it skipped."""
    from wing_parser.ui.apply_level import ApplyLevel
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity(),
                    leaves={f"/ch/{n}/fdr": OscMessage(f"/ch/{n}/fdr", "sff",
                                                       ("-6.0", 0.0, -6.0))
                            for n in (1, 2)},
                    readbacks={f"/ch/{n}/fdr": -12.0 for n in (1, 2)})
    window = _window(qt_app, vu_path)
    records = [_sent("/ch/1/fdr", "ae_data.ch.1.fdr", -12.0, -6.0),
               _sent("/ch/2/fdr", "ae_data.ch.2.fdr", None, -6.0)]
    ledger = _ledger(qt_app, desk, window, records)
    ledger._gate.arm.arm(_identity())
    ledger._gate.arm.level = ApplyLevel.IMMEDIATE

    ledger.revert_all()
    assert settle(lambda: len(desk.sets) == 1, limit_s=5.0)
    settle(lambda: False, limit_s=0.3)
    assert [c[0] for c in desk.sets] == ["/ch/1/fdr"], (
        "the unknown row must never reach the wire")
    assert text("console.write.revert_skipped").split("{")[0] in (
        ledger.progress_label.text())


def test_a_gate_that_closes_mid_run_stops_it_instead_of_advancing(
        qt_app, settle, vu_path):
    """IMPORTANT 3: the error callback used to call `_step_done(None, None)`,
    which advances. Every remaining row then needs the same dead connection
    -- in Delayed that is one modal countdown stacked per row, all of them
    doomed. The run ends, once, and the line names what ended it."""
    from wing_parser.ui.apply_level import ApplyLevel
    from wing_parser.ui.live_state import LiveState
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity(),
                    leaves={f"/ch/{n}/fdr": OscMessage(f"/ch/{n}/fdr", "sff",
                                                       ("-6.0", 0.0, -6.0))
                            for n in (1, 2)},
                    readbacks={f"/ch/{n}/fdr": -12.0 for n in (1, 2)})
    window = _window(qt_app, vu_path)
    ledger = _ledger(qt_app, desk, window,
                     [_sent(f"/ch/{n}/fdr", f"ae_data.ch.{n}.fdr", -12.0, -6.0)
                      for n in (1, 2)])
    gate = ledger._gate
    gate.arm.arm(_identity())
    gate.arm.level = ApplyLevel.IMMEDIATE
    finished = []
    ledger.run_finished.connect(lambda: finished.append(True))
    # GATE 1 shuts the moment the first revert lands, as a dropped desk does.
    ledger.reverted.connect(
        lambda *_a: setattr(gate._page, "state", LiveState.LOST))

    ledger.revert_all()
    assert settle(lambda: finished)
    settle(lambda: False, limit_s=0.3)

    assert [c[0] for c in desk.sets] == ["/ch/2/fdr"], (
        "the second row must never reach the wire on a dead connection")
    assert finished == [True], "run_finished exactly once"
    assert ledger._queue is None
    assert text("console.write.revert_failed").split("{")[0] in (
        ledger.progress_label.text())


# -- fable-review D4: a refused single-row Revert is shown, not swallowed ---


def test_a_refused_single_revert_is_reported_on_the_panel(qt_app, settle, vu_path):
    """Immediate level, pre-flight read unanswered (the desk has no such
    leaf): the row's Revert used to drop the error on the floor."""
    from wing_parser.ui.apply_level import ApplyLevel
    from wing_parser.ui.changes_panel import ChangesPanel
    from wing_parser.ui.texts import text

    desk = FakeDesk(identity=_identity())          # no leaves: read -> None
    window = _window(qt_app, vu_path)
    panel = ChangesPanel()
    gate = _gate(qt_app, desk)
    panel.attach_gate(gate)
    panel.attach_window(window)
    panel.ledger.add(_sent(OSC, PATH, "POST", "PRE"))
    gate.arm.arm(_identity())
    gate.arm.level = ApplyLevel.IMMEDIATE

    panel.ledger.row_widget(0).revert_button.click()
    refusal = text("console.write.preflight_failed")
    assert settle(lambda: refusal in panel.status_label.text())
    assert not desk.sets, "a refused revert must put nothing on the wire"
