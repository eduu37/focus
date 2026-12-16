"""Compila Focus en un único .exe para Windows y arma el zip para GitHub Releases.

Uso:
    python build.py

Resultado:
    dist/Focus.exe
    dist/Focus-windows.zip
"""
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
BUILD = ROOT / "build"
ICON = ROOT / "assets" / "focus.ico"


def main():
    exe = DIST / "Focus.exe"
    if exe.exists():
        exe.unlink()

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--onefile", "--windowed",
        "--name", "Focus",
        "--distpath", str(DIST),
        "--workpath", str(BUILD),
        "--specpath", str(BUILD),
        "--hidden-import", "win32timezone",
        "--collect-all", "uiautomation",
    ]
    if ICON.exists():
        cmd += ["--icon", str(ICON)]
    cmd.append(str(ROOT / "main.py"))

    print("Compilando Focus.exe ...")
    subprocess.run(cmd, cwd=str(ROOT), check=True)
    if not exe.exists():
        raise SystemExit("No se creó dist/Focus.exe")

    zip_path = DIST / "Focus-windows.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(exe, "Focus.exe")

    size_mb = exe.stat().st_size / (1024 * 1024)
    print(f"Listo: {exe} ({size_mb:.1f} MB)")
    print(f"Listo: {zip_path}")

    # Limpieza de la carpeta temporal de compilación.
    shutil.rmtree(BUILD, ignore_errors=True)


if __name__ == "__main__":
    main()
