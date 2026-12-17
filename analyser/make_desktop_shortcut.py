"""
Put a "Sovereign Analyser" shortcut (with an icon) on your Windows desktop.

Run it once from this folder:      py make_desktop_shortcut.py

The shortcut starts SovereignAnalyser.pyw with the same Python that ran this
script, so it finds the libraries you installed. You can move or rename the
shortcut afterwards. If you move THIS FOLDER, run this script again.
"""

import os
import subprocess
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "sovereign.ico")
LAUNCHER = os.path.join(HERE, "SovereignAnalyser.pyw")


def make_icon(path: str) -> None:
    """A simple blue badge with a white S (drawn here, so there is no image file to lose)."""
    from pitch import _font  # reuse the font finder
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([8, 8, size - 8, size - 8], radius=56, fill=(31, 111, 235, 255))
    d.rounded_rectangle([28, 28, size - 28, size - 28], radius=40, outline=(255, 255, 255, 255),
                        width=8)
    d.text((size / 2, size / 2 + 6), "S", fill=(255, 255, 255, 255), font=_font(150, True),
           anchor="mm")
    img.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


POWERSHELL = r"""
$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop 'Sovereign Analyser.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
$s.TargetPath = $env:SA_TARGET
$s.Arguments = '"' + $env:SA_LAUNCHER + '"'
$s.WorkingDirectory = $env:SA_FOLDER
$s.IconLocation = $env:SA_ICON
$s.Description = 'Sovereign Match Analyser'
$s.Save()
Write-Output $lnk
"""


def main() -> None:
    if sys.platform != "win32":
        sys.exit("This creates a Windows shortcut. On macOS/Linux just run: python3 app.py")
    make_icon(ICON)
    exe = sys.executable
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")  # pythonw = no console window
    target = pythonw if os.path.exists(pythonw) else exe
    env = dict(os.environ, SA_TARGET=target, SA_LAUNCHER=LAUNCHER, SA_FOLDER=HERE, SA_ICON=ICON)
    result = subprocess.run(["powershell", "-NoProfile", "-Command", POWERSHELL],
                            env=env, capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit("Could not create the shortcut:\n" + (result.stderr or result.stdout))
    print("Shortcut created on your desktop:", result.stdout.strip())
    print("Double-click it to start the analyser.")


if __name__ == "__main__":
    main()
