# Copyright (C) 2026 Loveless Gaming
# SPDX-License-Identifier: GPL-3.0-or-later
"""The live status line: cut to the window, and cleared cleanly after the window is resized."""
import io, os, shutil, sys, threading

from loveless_console.core import ui


def fake_ui(color=True):
    u = ui.ConsoleUI.__new__(ui.ConsoleUI)
    u.color, u.lock, u.status_shown, u.status_len = color, threading.RLock(), True, 0
    return u


def size(cols):
    return lambda fallback=(120, 30): os.terminal_size((cols, 30))


def test_fit_width_keeps_colour_and_cuts_visible_text():
    t = ui.C['red'] + 'E3' + ui.C['reset'] + ' | RAM 4000 MB'
    cut = ui.fit_width(t, 8)
    assert ui._ANSI.sub('', cut) == 'E3 | RAM'
    assert cut.endswith(ui.C['reset'])
    assert ui.fit_width(t, 200) == t


def test_clear_steps_over_rows_after_window_shrinks(monkeypatch):
    u = fake_ui()
    u.status_len = 150                       # drawn in a wide window
    monkeypatch.setattr(shutil, 'get_terminal_size', size(100))   # now two rows after re-wrap
    buf = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', buf)
    u._clear_status()
    assert buf.getvalue() == '\033[1A\r\033[J'
    assert u.status_shown is False


def test_clear_is_one_row_when_line_fits(monkeypatch):
    u = fake_ui()
    u.status_len = 99
    monkeypatch.setattr(shutil, 'get_terminal_size', size(100))
    buf = io.StringIO()
    monkeypatch.setattr(sys, 'stdout', buf)
    u._clear_status()
    assert buf.getvalue() == '\r\033[J'
