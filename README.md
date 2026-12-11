# AmorecoFlix IT

Un "Netflix personale" per le Smart TV Samsung (Tizen): guarda serie, anime e film
da un disco USB collegato alla TV, con locandine, trame, "Continua a guardare",
episodio successivo e scelta di audio e sottotitoli. Niente server, niente cloud,
niente abbonamenti.

Questa è una versione italiana di [AmorecoFlix](https://github.com/Pablitorox/AmorecoFlix)
di Pablitorox (licenza MIT). Rispetto all'originale:

- **interfaccia della TV in italiano**, con l'italiano come lingua preferita per
  sottotitoli e audio doppiato;
- **niente PowerShell**: gli script .ps1 sono sostituiti da un unico strumento in
  Python (`strumenti/prepara_disco.py`) che gira su Windows, macOS e Linux;
- **niente Tizen Studio**: il pacchetto si crea con `strumenti/crea_wgt.py` e si
  installa con [Apps2Samsung](https://github.com/Apps2Samsung/Apps2Samsung);
- cartelle del disco anche con nomi italiani (`Serie`, `Anime`, `Film`) e stagioni
  chiamate "Stagione 2";
- trame e titoli scaricati da TMDB in italiano (in inglese quando manca la traduzione).

Non sono stati portati: l'Importatore con revisione via IA, il calendario delle
uscite, il rilevamento di sigle e titoli di coda (`skip-anime`, `detectar-creditos`)
e l'invio dei file dal PC alla TV via rete (il tasto BLU resta, ma senza un
programma dal lato PC che lo usi).

## 1. Prepara il disco

Nella radice del disco crea una cartella `AmorecoFlix` con questa struttura:

```
AmorecoFlix/
├── Serie/
│   └── Breaking Bad/
│       ├── Breaking Bad - Stagione 1/
│       │   ├── Breaking Bad S01E01.mkv
│       │   └── Breaking Bad S01E02.mkv
│       └── Breaking Bad - Stagione 2/
├── Anime/
│   └── Death Parade/
│       └── Death Parade S01E01.mkv
└── Film/
    ├── Inception (2010).mkv          film singolo
    └── Matrix/                       saga: una cartella con più film
        ├── The Matrix (1999).mkv
        └── Matrix Reloaded (2003).mkv
```

Nomi riconosciuti:

- **stagioni**: `Nome - Stagione 2`, `Stagione 2`, `Season 2`, `S02`
  (meglio con il nome della serie davanti: la copertina della stagione si cerca per
  nome della cartella, quindi due serie con la cartella `Season 01` la
  condividerebbero e lo strumento la salta);
- **episodi**: `S01E02`, `1x02`, `Episodio 2`, `02 Titolo`;
- **film**: titolo e anno tra parentesi, ad esempio `Inception (2010).mkv`.

Il disco può essere in exFAT o NTFS, come lo legge già la TV.

## 2. Scarica locandine, trame e miniature

### Con la finestra (Mac, senza Terminale)

1. Installa **Python** da [python.org](https://www.python.org/downloads/macos/), poi apri
   Applicazioni > Python 3.x e fai doppio clic su **Install Certificates.command**.
2. Crea l'app con `python3 strumenti/crea_app_mac.py` (oppure usa lo zip già pronto
   `Prepara-disco-AmorecoFlix-Mac.zip`), estrai lo zip con doppio clic e sposta
   **Prepara disco AmorecoFlix** in Applicazioni.
3. Al primo avvio macOS la blocca perché non è firmata: Impostazioni di Sistema >
   Privacy e sicurezza > **Apri comunque**. Se dice che l'app "è danneggiata", nel
   Terminale una volta sola: `xattr -cr "/Applications/Prepara disco AmorecoFlix.app"`.
4. Nella finestra: **Scegli…** la cartella AmorecoFlix dell'SSD, incolla la chiave TMDB,
   **Salva**, poi **Prepara tutto**. Il pulsante **Installa** accanto a Pillow lo
   installa da solo; **Correggi un titolo…** sistema un film o una serie riconosciuti
   male incollando il link della pagina TMDB giusta.

La finestra funziona anche su Windows e Linux: `python strumenti/amorecoflix_gui.py`.

### Da riga di comando

Serve:

- **Python 3.8 o superiore** ([python.org](https://www.python.org/downloads/);
  su Windows spunta "Add Python to PATH" durante l'installazione);
- una **chiave TMDB gratuita**: crea un account su
  [themoviedb.org](https://www.themoviedb.org/), poi Impostazioni > API >
  richiedi una chiave per uso personale;
- facoltativi: **ffmpeg** per le miniature degli episodi
  (Windows: `winget install Gyan.FFmpeg`, Mac: `brew install ffmpeg`) e
  **Pillow** (`pip install pillow`) per la fascia "STAGIONE N" sulle copertine e le
  miniature dei film.

Poi fai **doppio clic su `strumenti/prepara_disco.py`** (oppure
`python strumenti/prepara_disco.py`): ti chiede la cartella AmorecoFlix del disco
e la chiave TMDB (la salva in `strumenti/.env`, che non finisce mai su git né nel
pacchetto della TV), poi fa tutto da solo.

Comandi singoli, per chi usa il terminale:

| Comando | Cosa fa |
|---|---|
| `python strumenti/prepara_disco.py tutto E:\AmorecoFlix` | metadati + copertine + miniature |
| `... metadati E:\AmorecoFlix [--solo "Dark"] [--forza]` | titoli, trame, anni, generi, episodi |
| `... copertine E:\AmorecoFlix [--forza]` | locandine di serie, stagioni, saghe e film |
| `... miniature E:\AmorecoFlix [--forza]` | un fotogramma per ogni episodio |
| `... sottotitoli E:\AmorecoFlix [--applica]` | sposta i sottotitoli in `subs/` (senza `--applica` è solo una simulazione) |
| `... controlla E:\AmorecoFlix` | segnala file danneggiati e formati che la TV non legge (DTS, TrueHD, sottotitoli PGS) |
| `... chiave` | cambia la chiave TMDB |

Il lavoro è incrementale: rilanciandolo dopo aver aggiunto episodi, scarica solo
quello che manca. Se TMDB sbaglia un titolo, crea `AmorecoFlix/meta/ids.json` con
l'id giusto preso dall'indirizzo della pagina TMDB:

```json
{ "Serie/Dark": 70523, "Film/Inception (2010).mkv": 27205 }
```

(serie e anime: id di una serie TV; film: id di un film; saghe: id di una collezione)

### Sottotitoli

L'app legge i sottotitoli `.srt`, `.ass` e `.vtt` sia accanto al video sia nella
cartella `subs/`. La lingua si indica prima dell'estensione:
`Breaking Bad S01E01.it.srt`, `... .en.srt`, `... .it.forced.srt`. Quelli in
italiano vengono proposti per primi.

## 3. Installa l'app sulla TV

1. Sul PC crea il pacchetto: `python strumenti/crea_wgt.py` (produce
   `dist/AmorecoFlixIT.wgt`). Se hai scaricato una release, il file è già pronto.
2. Sulla TV attiva la **modalità sviluppatore**: apri App, digita `1 2 3 4 5` col
   telecomando, metti Developer Mode su ON, scrivi l'indirizzo IP del PC e riavvia
   la TV (staccandola dalla presa per qualche secondo).
3. Installa [Apps2Samsung](https://github.com/Apps2Samsung/Apps2Samsung/releases)
   sul PC, aprilo con PC e TV sulla stessa rete, scegli la TV e installa un
   **file .wgt personalizzato** indicando `dist/AmorecoFlixIT.wgt`. Apps2Samsung
   firma il pacchetto per la tua TV (sulle TV del 2022 e successive chiede di
   accedere a un account Samsung per creare il certificato).
4. Collega il disco alla TV e apri **AmorecoFlixIT** dalle app.

Questa versione ha un identificativo diverso dall'originale, quindi le due app
possono stare insieme sulla stessa TV.

## Telecomando

| Tasto | Funzione |
|---|---|
| OK | apri / riproduci (tenuto premuto: opzioni) |
| RETURN | indietro |
| ◀ ▶ durante il video | indietro/avanti di 10 s (tenuto premuto: accelera) |
| ROSSO | cerca di nuovo il disco (dopo aver aggiunto file) |
| VERDE | console di debug |

## Provare l'app senza TV

```
HD=E:/AmorecoFlix node tools/simulador/serve.js
```

e apri `http://localhost:8765/test.html?hd=real` nel browser (serve Node.js). Il
simulatore legge il disco senza scriverci nulla; le istruzioni complete, in
portoghese, sono in `tools/simulador/LEIA.txt`.

## Licenza

MIT, come il progetto originale. Codice originale © Pablitorox; i font in `fonts/`
seguono la loro licenza OFL (Sora e Figtree).
