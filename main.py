"""Application entry point for CCCD QR Bulk Extractor."""

import os
import sys
import time
import ctypes
import shutil
import tempfile

def enable_high_dpi() -> None:
    """Enable Windows high DPI scaling and register AppUserModelID for taskbar icon."""
    if sys.platform == "win32":
        try:
            # Set Process DPI Awareness (Per-Monitor v2 or System-aware)
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        try:
            # Register explicit AppUserModelID so Windows taskbar displays the custom app icon
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Nger.CCCDScanner.App.v1")
        except Exception:
            pass

def cleanup_leftover_temp_artifacts(
    temp_dir: str | None = None,
    max_age_seconds: int = 86400,
    current_meipass: str | None = None,
) -> None:
    """Remove leftover update staging folders and stale PyInstaller _MEI* temp directories."""
    base_temp = temp_dir or tempfile.gettempdir()
    active_meipass = current_meipass if current_meipass is not None else getattr(sys, "_MEIPASS", None)
    active_norm = os.path.normcase(os.path.abspath(active_meipass)) if active_meipass else None

    update_staging = os.path.join(base_temp, "CCCDScanner_Update")
    try:
        if os.path.isdir(update_staging):
            shutil.rmtree(update_staging, ignore_errors=True)
    except OSError:
        pass

    cutoff = time.time() - max_age_seconds
    try:
        with os.scandir(base_temp) as entries:
            for entry in entries:
                try:
                    if not entry.name.startswith("_MEI") or not entry.is_dir(follow_symlinks=False):
                        continue
                    if active_norm and os.path.normcase(os.path.abspath(entry.path)) == active_norm:
                        continue
                    if entry.stat().st_mtime < cutoff:
                        shutil.rmtree(entry.path, ignore_errors=True)
                except OSError:
                    continue
    except OSError:
        pass


def main() -> None:
    enable_high_dpi()
    cleanup_leftover_temp_artifacts()
    from src.gui import launch_gui
    launch_gui()

if __name__ == "__main__":
    main()
