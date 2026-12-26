"""Fetch SF Mono from Apple's own download, on the owner's computer and at the owner's request.
Apple's licence covers use on its own platforms; the files are never put in the repository."""
import os, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path

from . import appstate

URL = "https://devimages-cdn.apple.com/design/resources/download/SF-Mono.dmg"
ARCHIVES = (".dmg", ".pkg", ".cpio", ".hfs", "payload", "payload~")


def seven_zip():
    found = shutil.which("7z") or shutil.which("7za")
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if not found and base and (Path(base) / "7-Zip" / "7z.exe").is_file():
            found = str(Path(base) / "7-Zip" / "7z.exe")
    if not found:
        raise RuntimeError("needs 7-Zip to open Apple's download: winget install 7zip.7zip")
    return found


def unpack(image, work, run):
    """The fonts sit a few archives deep (dmg, pkg, payload): open each until they show up."""
    queue, done = [Path(image)], set()
    for depth in range(12):
        if not queue:
            break
        archive = queue.pop(0)
        out = Path(work) / f"x{depth}"
        run([seven_zip(), "x", "-y", f"-o{out}", str(archive)], stdout=subprocess.DEVNULL, check=False)
        for p in out.rglob("*"):
            if p.is_file() and p not in done and p.name.lower().endswith(ARCHIVES):
                done.add(p)
                queue.append(p)
    # Apple's own files are SF-Mono-Regular.otf; other copies are SFMono-Regular.otf
    return {p.name.replace("SF-Mono-", "SFMono-"): p for p in Path(work).rglob("*.otf")
            if p.name.startswith(("SFMono", "SF-Mono"))}


def keep(found):
    """Where the app and the overlay look; the regular and bold faces get fixed names."""
    folder = appstate.home() / "fonts"
    folder.mkdir(parents=True, exist_ok=True)
    for name, path in found.items():
        shutil.copy(path, folder / name)
    for name, fixed in (("SFMono-Regular.otf", "sfmono.otf"), ("SFMono-Bold.otf", "sfmono-bold.otf")):
        if name in found:
            shutil.copy(found[name], folder / fixed)
    return folder


def install_for_user(folder):
    """So every Windows program knows "SF Mono". This user only, no administrator."""
    if sys.platform != "win32":
        return
    import winreg
    target = Path(os.environ["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts"
    target.mkdir(parents=True, exist_ok=True)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
        for f in folder.glob("*.otf"):
            if not f.name.startswith("SF"):  # sfmono.otf is our own copy of Regular, not another face
                continue
            there = target / f.name
            if not (there.is_file() and there.read_bytes() == f.read_bytes()):  # Windows locks a font in use
                shutil.copy(f, there)
            winreg.SetValueEx(key, f"{f.stem} (OpenType)", 0, winreg.REG_SZ, str(target / f.name))


def fetch(download=urllib.request.urlretrieve, run=subprocess.run):
    seven_zip()
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "SF-Mono.dmg"
        download(URL, image)
        found = unpack(image, tmp, run)
        if "SFMono-Regular.otf" not in found:
            raise RuntimeError("Apple's download did not contain SF Mono as expected")
        folder = keep(found)
    install_for_user(folder)
    return folder
