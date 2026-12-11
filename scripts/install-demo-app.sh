#!/usr/bin/env bash
# Build the Windows "JD Scorer Demo" app (windows/DemoLauncher.cs) with the C# compiler that ships
# with Windows, install it to %LOCALAPPDATA%\JDScorerDemo, put a copy on the Desktop
# ("JD Scorer Demo.exe") and add a Start menu shortcut.
# Run from Ubuntu (WSL):  make demo-app
set -euo pipefail
cd "$(dirname "$0")/.."

red() { printf '\033[31m%s\033[0m\n' "$*"; }
command -v powershell.exe >/dev/null || { red "Run this inside WSL on Windows (powershell.exe not found)."; exit 1; }

CSC=/mnt/c/Windows/Microsoft.NET/Framework64/v4.0.30319/csc.exe
[ -x "$CSC" ] || { red "C# compiler not found at $CSC (.NET Framework 4.x is part of Windows 10/11)."; exit 1; }

LOCALAPPDATA_WIN=$(cd /mnt/c && cmd.exe /c 'echo %LOCALAPPDATA%' 2>/dev/null | tr -d '\r')
DEST_WIN="$LOCALAPPDATA_WIN\\JDScorerDemo"
DEST=$(wslpath -u "$DEST_WIN")
mkdir -p "$DEST"

# Build on the Windows side: copy the source there so csc never reads from a \\wsl$ path.
cp windows/DemoLauncher.cs "$DEST/DemoLauncher.cs"
echo "Building $DEST_WIN\\JDScorerDemo.exe"
(cd "$DEST" && "$CSC" -nologo -target:winexe -optimize+ -out:JDScorerDemo.exe \
  -r:System.Windows.Forms.dll -r:System.Drawing.dll DemoLauncher.cs) | tr -d '\r'
rm -f "$DEST/DemoLauncher.cs"

PROJECT=$(pwd)
[[ "$PROJECT" == "$HOME"/* ]] && PROJECT="~/${PROJECT#"$HOME"/}"
cat >"$DEST/JDScorerDemo.ini" <<EOF
# JD Scorer Demo settings (written by make demo-app)
distro=${WSL_DISTRO_NAME:-Ubuntu-24.04}
project=$PROJECT
app_url=http://localhost:5173
EOF
sed -i 's/$/\r/' "$DEST/JDScorerDemo.ini"

echo "Copying the app to the Desktop and adding a Start menu shortcut"
DESKTOP_WIN=$( (cd /mnt/c && powershell.exe -NoProfile -Command "[Environment]::GetFolderPath('Desktop')") | tr -d '\r')
cp "$DEST/JDScorerDemo.exe" "$(wslpath -u "$DESKTOP_WIN")/JD Scorer Demo.exe" 2>/dev/null \
  || { red "Can't replace the Desktop copy: JD Scorer Demo is open. Close it, then run make demo-app again."; exit 1; }
(cd /mnt/c && powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "
  \$shell = New-Object -ComObject WScript.Shell
  \$lnk = \$shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Programs')) 'JD Scorer Demo.lnk'))
  \$lnk.TargetPath = '$DEST_WIN\\JDScorerDemo.exe'
  \$lnk.WorkingDirectory = '$DEST_WIN'
  \$lnk.Description = 'Get the JD Scorer demo ready'
  \$lnk.Save()
  # An old Desktop shortcut (the .exe is there now). Only if present: a failed Remove-Item,
  # even silenced, makes powershell exit 1 and stops this script before 'Installed'.
  \$old = Join-Path ([Environment]::GetFolderPath('Desktop')) 'JD Scorer Demo.lnk'
  if (Test-Path \$old) { Remove-Item \$old }
") | tr -d '\r'

printf '\033[32mInstalled: %s\\JD Scorer Demo.exe  (also in the Start menu)\033[0m\n' "$DESKTOP_WIN"
