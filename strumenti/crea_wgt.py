#!/usr/bin/env python3
"""
Crea il pacchetto dell'app per la TV (dist/AmorecoFlixIT.wgt), senza Tizen Studio.

Il pacchetto NON e' firmato: lo firma Apps2Samsung al momento dell'installazione
(scegli "file .wgt personalizzato"). Ci entrano solo i file dell'app, mai .env,
.git o gli strumenti del PC.

Uso:  python strumenti/crea_wgt.py
"""
import re, sys, zipfile
from pathlib import Path

PROGETTO = Path(__file__).resolve().parent.parent
FILE_APP = ['config.xml', 'index.html', 'app.js', 'style.css', 'icon.png', 'js', 'fonts']


def main():
    file = []
    for voce in FILE_APP:
        p = PROGETTO / voce
        if not p.exists():
            sys.exit(f'File dell\'app mancante: {voce}')
        file += [x for x in ([p] if p.is_file() else sorted(p.rglob('*'))) if x.is_file()]

    # ogni file locale citato da index.html e style.css deve essere nel pacchetto,
    # altrimenti la TV apre l'app senza, e senza nessun errore visibile
    rif = re.findall(r'(?:src|href)="([^"]+)"', (PROGETTO / 'index.html').read_text(encoding='utf-8'))
    rif += re.findall(r'url\(\s*[\'"]?([^\'")]+)', (PROGETTO / 'style.css').read_text(encoding='utf-8'))
    dentro = {f.relative_to(PROGETTO).as_posix() for f in file}
    mancano = sorted({r.split('?')[0].split('#')[0] for r in rif
                      if not re.match(r'(\$WEBAPIS|https?:|data:|#)', r)} - dentro)
    if mancano:
        sys.exit('index.html o style.css citano file fuori dal pacchetto: ' + ', '.join(mancano))

    nome = re.search(r'<name>([^<]+)</name>', (PROGETTO / 'config.xml').read_text(encoding='utf-8')).group(1)
    if ' ' in nome:
        sys.exit('Il <name> in config.xml non deve avere spazi: la TV rifiuta l\'installazione.')

    dist = PROGETTO / 'dist'
    dist.mkdir(exist_ok=True)
    out = dist / f'{nome}.wgt'
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in file:
            z.write(f, f.relative_to(PROGETTO).as_posix())
    print(f'Creato {out} ({out.stat().st_size // 1024} KB, {len(file)} file)')
    print('Installalo con Apps2Samsung: "file .wgt personalizzato", poi scegli questo file.')


if __name__ == '__main__':
    main()
