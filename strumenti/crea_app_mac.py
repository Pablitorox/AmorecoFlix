#!/usr/bin/env python3
"""
Crea dist/Prepara-disco-AmorecoFlix-Mac.zip con dentro l'app per Mac
"Prepara disco AmorecoFlix.app": doppio clic e si apre la finestra, senza Terminale.

L'app contiene solo un lanciatore e gli script Python: usa il Python installato
da python.org (o da Homebrew, se ha tkinter). Lo zip conserva i permessi di
esecuzione, quindi va estratto con il doppio clic del Finder.

Uso:  python3 strumenti/crea_app_mac.py
"""
import io, zipfile
from pathlib import Path

QUI = Path(__file__).resolve().parent
PROGETTO = QUI.parent
NOME = 'Prepara disco AmorecoFlix.app'

INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Prepara disco AmorecoFlix</string>
    <key>CFBundleDisplayName</key><string>Prepara disco AmorecoFlix</string>
    <key>CFBundleIdentifier</key><string>local.amorecoflix.it.preparadisco</string>
    <key>CFBundleVersion</key><string>1.0</string>
    <key>CFBundleShortVersionString</key><string>1.0</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleExecutable</key><string>avvia</string>
    <key>CFBundleIconFile</key><string>icona</string>
    <key>LSMinimumSystemVersion</key><string>10.13</string>
    <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
"""

# Cerca un Python 3 con tkinter: prima quello di python.org, poi Homebrew.
# /usr/bin/python3 e' l'ultima scelta: senza gli strumenti Xcode apre solo
# la richiesta di installarli.
AVVIA = """#!/bin/bash
RISORSE="$(cd "$(dirname "$0")/../Resources" && pwd)"
export PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$PATH"
for PY in /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \\
          /Library/Frameworks/Python.framework/Versions/3.*/bin/python3 \\
          /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    if [ -x "$PY" ] && "$PY" -c "import tkinter" >/dev/null 2>&1; then
        exec "$PY" "$RISORSE/amorecoflix_gui.py"
    fi
done
osascript -e 'display alert "Serve Python 3" message "Installa Python da python.org (pulsante Download per macOS), poi riapri questa app." as critical'
open "https://www.python.org/downloads/macos/"
"""


def main():
    dist = PROGETTO / 'dist'
    dist.mkdir(exist_ok=True)
    out = dist / 'Prepara-disco-AmorecoFlix-Mac.zip'
    radice = NOME + '/Contents/'

    icona = None
    try:
        from PIL import Image
        b = io.BytesIO()
        Image.open(PROGETTO / 'icon.png').convert('RGBA').resize((512, 512)).save(b, 'ICNS')
        icona = b.getvalue()
    except Exception as e:      # l'icona e' solo estetica
        print('Icona non creata:', e)

    voci = [
        (radice + 'Info.plist', INFO_PLIST.encode(), 0o644),
        (radice + 'MacOS/avvia', AVVIA.encode(), 0o755),
        (radice + 'Resources/amorecoflix_gui.py', (QUI / 'amorecoflix_gui.py').read_bytes(), 0o644),
        (radice + 'Resources/prepara_disco.py', (QUI / 'prepara_disco.py').read_bytes(), 0o644),
    ]
    if icona:
        voci.append((radice + 'Resources/icona.icns', icona, 0o644))

    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        cartelle = sorted({'/'.join(n.split('/')[:i]) + '/' for n, _, _ in voci for i in range(1, n.count('/') + 1)})
        for c in cartelle:
            zi = zipfile.ZipInfo(c)
            zi.create_system = 3                       # Unix: il Finder rispetta i permessi
            zi.external_attr = (0o40755 << 16) | 0x10
            z.writestr(zi, b'')
        for nome, dati, perm in voci:
            zi = zipfile.ZipInfo(nome)
            zi.create_system = 3
            zi.external_attr = (0o100000 | perm) << 16
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, dati)
    print(f'Creato {out}')


if __name__ == '__main__':
    main()
