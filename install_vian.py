"""Install Desk to Desk for the current Windows user and create its Start menu shortcut."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from engine import VERSION
from windows_setup import powershell_arguments, system_binary
from windows_startup import configure, enabled

SHORTCUT = r"""
param([string]$Link, [string]$Launcher, [string]$Application, [string]$Folder)
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
$item = $shell.CreateShortcut($Link)
$item.TargetPath = $Launcher
$item.Arguments = '"' + $Application + '"'
$item.WorkingDirectory = $Folder
$item.Description = 'Dr. FixBoi Desk to Desk'
$item.IconLocation = (Join-Path $Folder 'desk-to-desk.ico') + ',0'
$item.Save()
"""


def install():
    source = Path(__file__).resolve().parent
    installed = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "VIAN" / VERSION
    installed.parent.mkdir(parents=True, exist_ok=True)
    if source != installed and not installed.exists():
        if source in installed.parents:
            raise ValueError("Extract Desk to Desk to a folder outside the installation directory.")
        with tempfile.TemporaryDirectory(prefix="install-", dir=installed.parent) as temp:
            stage = Path(temp) / "VIAN"
            shutil.copytree(source, stage)
            stage.rename(installed)
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    start_menu.mkdir(parents=True, exist_ok=True)
    launcher = installed / "python" / "pythonw.exe"
    app = installed / "drive_link.py"
    shortcut = start_menu / "Desk to Desk.lnk"
    values = [shortcut, launcher, app, installed]
    executable = system_binary("WindowsPowerShell", "v1.0", "powershell.exe")
    subprocess.run([str(executable), *powershell_arguments(SHORTCUT, values)], check=True)
    if enabled():
        configure(True, launcher=launcher, app=app)
    subprocess.Popen([str(launcher), str(app)], cwd=installed)


if __name__ == "__main__":
    try:
        install()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Desk to Desk setup could not finish: {error}", file=sys.stderr)
        sys.exit(1)
