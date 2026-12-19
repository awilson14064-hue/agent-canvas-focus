"""Build the graphical launcher and register it for the current Windows user."""

import os
import subprocess
from pathlib import Path

import pythoncom
from branding import APP_ID, APP_NAME, DESCRIPTION, ICON
from win32com import storagecon
from win32com.propsys import propsys, pscon
from win32com.shell import shell, shellcon

ROOT = Path(__file__).resolve().parents[1]


def build(folder):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / f"{APP_NAME}.exe"
    subprocess.run(
        [
            compiler,
            "/nologo",
            "/target:winexe",
            "/optimize+",
            f"/win32icon:{ICON}",
            f"/out:{exe}",
            ROOT / "win/Launcher.cs",
        ],
        check=True,
    )
    return exe


def shortcut(path, exe):
    link = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER, shell.IID_IShellLink
    )
    file = link.QueryInterface(pythoncom.IID_IPersistFile)
    if path.exists():
        file.Load(str(path), storagecon.STGM_READWRITE)
        if Path(link.GetPath(shell.SLGP_RAWPATH)[0]) != exe or link.GetArguments():
            raise FileExistsError(f"Another shortcut already uses {path}")
    link.SetPath(str(exe))
    link.SetWorkingDirectory(str(ROOT))
    link.SetIconLocation(str(exe), 0)
    link.SetDescription(DESCRIPTION)
    # Explorer groups the Python-hosted windows with this launchable shortcut.
    store = link.QueryInterface(propsys.IID_IPropertyStore)
    store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(APP_ID, pythoncom.VT_LPWSTR))
    store.Commit()
    file.Save(str(path), 0)


def main():
    programs = Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PROGRAMS, None, 0))
    path = programs / f"{APP_NAME}.lnk"
    shortcut(path, build(ROOT / "build/windows"))
    print(f"Installed {path}")


if __name__ == "__main__":
    main()
