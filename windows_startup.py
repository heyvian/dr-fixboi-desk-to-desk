"""Opt-in Windows sign-in launch for the current user."""

from pathlib import Path
import sys
import winreg


RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "DrFixBoiDeskToDesk"


def enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            command, _ = winreg.QueryValueEx(key, VALUE_NAME)
    except FileNotFoundError:
        return False
    return bool(command)


def configure(start_at_sign_in, *, launcher=None, app=None):
    if start_at_sign_in:
        launcher = Path(launcher or sys.executable).resolve()
        if launcher.name.lower() == "python.exe" and launcher.with_name("pythonw.exe").is_file():
            launcher = launcher.with_name("pythonw.exe")
        app = Path(app).resolve() if app else Path(__file__).resolve().with_name("drive_link.py")
        command = f'"{launcher}" -B "{app}" --startup'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, command)
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except FileNotFoundError:
            pass
