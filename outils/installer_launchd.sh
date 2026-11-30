#!/bin/zsh
# Installe l'exécution automatique toutes les 10 minutes sur macOS (launchd).
# Usage : outils/installer_launchd.sh      (depuis n'importe où)
RACINE="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.mr-propre.rgpd.plist"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.mr-propre.rgpd</string>
  <key>ProgramArguments</key><array><string>$RACINE/outils/cycle.sh</string></array>
  <key>StartInterval</key><integer>600</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$RACINE/data/launchd.log</string>
  <key>StandardErrorPath</key><string>$RACINE/data/launchd.log</string>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/com.mr-propre.rgpd" 2>/dev/null
launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "Installé. Pour mettre en pause : créer un fichier vide data/PAUSE."
