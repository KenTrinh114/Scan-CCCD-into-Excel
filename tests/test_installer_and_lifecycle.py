"""Tests for installer hardening, startup temp cleanup, and clean GUI shutdown."""

import os
import time
import tkinter as tk
from pathlib import Path

from main import cleanup_leftover_temp_artifacts
from src.gui import CCCDScannerApp

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_installer_iss_hardening_preserves_appid_and_prevents_locks():
    iss_text = (PROJECT_ROOT / "installer.iss").read_text(encoding="utf-8")

    # Backward compatibility: AppId and AppName must remain unchanged
    assert "AppId={{8F9A2C41-5E3B-4A91-9D12-C78123456789}" in iss_text
    assert "AppName=App quét CCCD cho Nger ❤️" in iss_text
    assert "UsePreviousAppDir=yes" in iss_text

    # Force-close locked executables and native Python extensions before extraction
    assert "CloseApplications=force" in iss_text
    assert "CloseApplicationsFilter=*.exe,*.dll,*.pyd" in iss_text

    # InstallDelete removes leftover installer temps, locked exe/dlls, and legacy shortcuts
    for expected in (
        'Name: "{app}\\is-*.tmp"',
        'Name: "{app}\\*.tmp"',
        'Name: "{app}\\CCCDScanner.exe"',
        'Name: "{app}\\_internal"',
        'Name: "{app}\\assets"',
        'Name: "{userdesktop}\\*CCCD*version*.lnk"',
        'Name: "{userdesktop}\\*CCCD*v2*.lnk"',
        'Name: "{userdesktop}\\Quét QR CCCD sang Excel.lnk"',
    ):
        assert expected in iss_text

    # Icons set WorkingDir and keep canonical shortcut name
    assert 'Name: "{autodesktop}\\App quét CCCD cho Nger ❤️"; Filename: "{app}\\CCCDScanner.exe"; WorkingDir: "{app}"' in iss_text
    assert 'Name: "{autoprograms}\\App quét CCCD cho Nger ❤️"; Filename: "{app}\\CCCDScanner.exe"; WorkingDir: "{app}"' in iss_text

    # Run section supports both interactive checkbox and silent update relaunch
    assert "Flags: nowait postinstall skipifsilent" in iss_text
    assert "Check: IsSilentUpdate" in iss_text

    # Pascal Script PrepareToInstall performs graceful close + force tree kill + handle release wait
    assert "function IsSilentUpdate(): Boolean;" in iss_text
    assert "function PrepareToInstall(var NeedsRestart: Boolean): String;" in iss_text
    assert "'/IM CCCDScanner.exe'" in iss_text
    assert "'/F /IM CCCDScanner.exe /T'" in iss_text
    assert "Sleep(500)" in iss_text
    assert "Sleep(300)" in iss_text


def test_build_portable_bundles_split_icon():
    bat_text = (PROJECT_ROOT / "build_portable.bat").read_text(encoding="utf-8")
    assert '--add-data "assets\\icon_split.png;assets"' in bat_text


def test_cleanup_leftover_temp_artifacts(tmp_path):
    update_dir = tmp_path / "CCCDScanner_Update"
    stale_mei = tmp_path / "_MEI111111"
    fresh_mei = tmp_path / "_MEI222222"
    active_mei = tmp_path / "_MEI333333"
    unrelated_dir = tmp_path / "keep_me"

    for d in (update_dir, stale_mei, fresh_mei, active_mei, unrelated_dir):
        d.mkdir()
        (d / "dummy.txt").write_text("x", encoding="utf-8")

    # Set stale_mei and active_mei modification times older than 24h (48h ago)
    old_mtime = time.time() - 48 * 3600
    os.utime(stale_mei, (old_mtime, old_mtime))
    os.utime(active_mei, (old_mtime, old_mtime))

    cleanup_leftover_temp_artifacts(
        temp_dir=str(tmp_path),
        max_age_seconds=86400,
        current_meipass=str(active_mei),
    )

    assert not update_dir.exists()
    assert not stale_mei.exists()
    assert fresh_mei.exists()
    assert active_mei.exists()
    assert unrelated_dir.exists()


def test_gui_on_closing_cancels_timers_drains_queue_and_stops_workers(shared_root):
    win = tk.Toplevel(shared_root)
    win.withdraw()
    app = CCCDScannerApp(win)

    # Verify WM_DELETE_WINDOW protocol registered and initial timer/event state
    assert win.protocol("WM_DELETE_WINDOW") != ""
    assert not app._is_closing
    assert not app._stop_event.is_set()
    assert app._poll_job is not None

    # Populate pending timers and task queue items
    app._spinner_job = win.after(5000, lambda: None)
    app._move_poll_job = win.after(5000, lambda: None)
    app._resize_preview_job = win.after(5000, lambda: None)
    app.task_queue.put((1, 999, "fake.jpg", "FAST"))

    app._on_closing()

    assert app._is_closing is True
    assert app._stop_event.is_set() is True
    assert app._poll_job is None
    assert app._spinner_job is None
    assert app._move_poll_job is None
    assert app._resize_preview_job is None
    assert app.task_queue.empty() is True
    assert win.winfo_exists() == 0
    assert shared_root.winfo_exists() == 1

    # Idempotent if called again on an already-closed window
    app._on_closing()
