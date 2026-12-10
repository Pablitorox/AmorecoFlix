#!/usr/bin/env python3
"""
AmorecoFlix IT - finestra per preparare il disco, senza Terminale.

Usa lo stesso motore di prepara_disco.py: scegli la cartella AmorecoFlix
sull'SSD, inserisci la chiave TMDB una volta sola e premi "Prepara tutto".
"""
import json, os, queue, re, subprocess, sys, threading, traceback, webbrowser
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
# un'app aperta dal Finder non vede il PATH del Terminale: aggiungo le cartelle
# dove Homebrew e l'installer di python.org mettono ffmpeg e python3
os.environ['PATH'] = os.pathsep.join(['/opt/homebrew/bin', '/usr/local/bin', os.environ.get('PATH', '')])

import prepara_disco as P   # noqa: E402

if sys.platform == 'darwin':
    CONFIG = Path.home() / 'Library' / 'Application Support' / 'AmorecoFlixIT' / 'config.json'
else:
    CONFIG = Path.home() / '.amorecoflix_it.json'


def leggi_config():
    try:
        return json.loads(CONFIG.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def salva_config(c):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding='utf-8')
    try:
        os.chmod(CONFIG, 0o600)       # contiene la chiave TMDB
    except OSError:
        pass


class ScriviInCoda:
    """Manda nella finestra tutto quello che il motore stampa."""
    def __init__(self, q):
        self.q = q

    def write(self, testo):
        if testo:
            self.q.put(testo)

    def flush(self):
        pass

    def isatty(self):
        return False


class App:
    def __init__(self, root):
        self.root = root
        self.cfg = leggi_config()
        self.coda = queue.Queue()
        self.occupato = False
        if self.cfg.get('chiave'):
            os.environ['TMDB_API_KEY'] = self.cfg['chiave']

        root.title('AmorecoFlix IT · Prepara il disco')
        root.geometry('860x680')
        root.minsize(760, 560)
        f = ttk.Frame(root, padding=18)
        f.pack(fill='both', expand=True)
        f.columnconfigure(1, weight=1)

        ttk.Label(f, text='Prepara il disco per la TV', font=('Helvetica', 20, 'bold')).grid(
            row=0, column=0, columnspan=3, sticky='w')
        ttk.Label(f, text='Scarica locandine, trame e miniature per serie, anime e film.',
                  foreground='#666').grid(row=1, column=0, columnspan=3, sticky='w', pady=(0, 14))

        # 1. disco
        ttk.Label(f, text='Cartella sul disco', font=('Helvetica', 13, 'bold')).grid(row=2, column=0, sticky='w')
        self.var_disco = tk.StringVar()
        ttk.Label(f, textvariable=self.var_disco, foreground='#333').grid(row=2, column=1, sticky='w', padx=10)
        ttk.Button(f, text='Scegli…', command=self.scegli_disco).grid(row=2, column=2, sticky='e')

        # 2. chiave
        ttk.Label(f, text='Chiave TMDB', font=('Helvetica', 13, 'bold')).grid(row=3, column=0, sticky='w', pady=(10, 0))
        self.var_chiave = tk.StringVar(value=self.cfg.get('chiave', ''))
        riga = ttk.Frame(f)
        riga.grid(row=3, column=1, sticky='we', padx=10, pady=(10, 0))
        riga.columnconfigure(0, weight=1)
        ttk.Entry(riga, textvariable=self.var_chiave, show='•').grid(row=0, column=0, sticky='we')
        link = ttk.Label(riga, text='Come ottenerla', foreground='#0a64d8', cursor='hand2')
        link.grid(row=0, column=1, padx=(10, 0))
        link.bind('<Button-1>', lambda e: webbrowser.open('https://www.themoviedb.org/settings/api'))
        ttk.Button(f, text='Salva', command=self.salva_chiave).grid(row=3, column=2, sticky='e', pady=(10, 0))

        # 3. componenti facoltativi
        ttk.Label(f, text='Componenti', font=('Helvetica', 13, 'bold')).grid(row=4, column=0, sticky='w', pady=(10, 0))
        comp = ttk.Frame(f)
        comp.grid(row=4, column=1, columnspan=2, sticky='we', padx=10, pady=(10, 0))
        self.var_pillow, self.var_ffmpeg = tk.StringVar(), tk.StringVar()
        ttk.Label(comp, textvariable=self.var_pillow).pack(side='left')
        self.btn_pillow = ttk.Button(comp, text='Installa', command=self.installa_pillow)
        self.btn_pillow.pack(side='left', padx=(6, 18))
        ttk.Label(comp, textvariable=self.var_ffmpeg).pack(side='left')

        ttk.Separator(f).grid(row=5, column=0, columnspan=3, sticky='we', pady=16)

        # 4. azioni
        az = ttk.Frame(f)
        az.grid(row=6, column=0, columnspan=3, sticky='we')
        self.btn_tutto = ttk.Button(az, text='▶  Prepara tutto', command=lambda: self.esegui('tutto'))
        self.btn_tutto.pack(side='left', ipadx=14, ipady=6)
        self.var_forza = tk.BooleanVar()
        ttk.Checkbutton(az, text='Rifai anche quello che c’è già', variable=self.var_forza).pack(side='left', padx=16)
        altre = ttk.Frame(f)
        altre.grid(row=7, column=0, columnspan=3, sticky='w', pady=(10, 0))
        self.pulsanti = [self.btn_tutto]
        for testo, cmd in (('Solo trame e titoli', 'metadati'), ('Copertine', 'copertine'),
                           ('Miniature episodi', 'miniature'), ('Sottotitoli', 'sottotitoli'),
                           ('Controlla i file', 'controlla'), ('Correggi un titolo…', 'correggi')):
            b = ttk.Button(altre, text=testo, command=lambda c=cmd: self.esegui(c))
            b.pack(side='left', padx=(0, 8))
            self.pulsanti.append(b)

        # 5. registro
        self.log = ScrolledText(f, height=14, font=('Menlo', 11), wrap='word', state='disabled',
                                background='#111', foreground='#e8e8e8', insertbackground='#e8e8e8', relief='flat')
        self.log.grid(row=8, column=0, columnspan=3, sticky='nsew', pady=(16, 8))
        for tag, col in (('ok', '#5fd17a'), ('avviso', '#f0c24b'), ('errore', '#ff6b6b'), ('titolo', '#6cc4ff')):
            self.log.tag_config(tag, foreground=col)
        f.rowconfigure(8, weight=1)
        basso = ttk.Frame(f)
        basso.grid(row=9, column=0, columnspan=3, sticky='we')
        self.var_stato = tk.StringVar(value='Pronto.')
        ttk.Label(basso, textvariable=self.var_stato).pack(side='left')
        self.barra = ttk.Progressbar(basso, mode='indeterminate', length=180)
        self.barra.pack(side='right')

        self.aggiorna_disco()
        self.aggiorna_componenti()
        self.root.after(100, self.svuota_coda)
        self.scrivi('Benvenuto! Scegli la cartella AmorecoFlix sull’SSD, inserisci la chiave TMDB '
                    'e premi "Prepara tutto". Il lavoro è incrementale: rilanciandolo scarica solo ciò che manca.\n', 'titolo')

    # ---------- stato ----------

    def aggiorna_disco(self):
        p = self.cfg.get('disco')
        if not p:
            self.var_disco.set('nessuna cartella scelta')
        elif Path(p).is_dir():
            self.var_disco.set(p)
        else:
            self.var_disco.set(f'{p}  (disco non collegato)')

    def aggiorna_componenti(self):
        self.var_pillow.set('Pillow ✓' if P.Image else 'Pillow ✗ (copertine semplici)')
        self.btn_pillow.pack_forget() if P.Image else None
        self.var_ffmpeg.set('ffmpeg ✓' if P.trova_strumento('ffmpeg')
                            else 'ffmpeg ✗ (niente miniature episodi: brew install ffmpeg)')

    def scrivi(self, testo, tag=None):
        self.log.configure(state='normal')
        self.log.insert('end', testo, tag)
        self.log.see('end')
        self.log.configure(state='disabled')

    def svuota_coda(self):
        try:
            while True:
                t = self.coda.get_nowait()
                if isinstance(t, tuple):            # (funzione, argomenti) da eseguire nel thread della finestra
                    t[0](*t[1])
                    continue
                tag = None
                s = t.strip()
                if s.startswith('OK') or 'create' in s or 'spostati' in s:
                    tag = 'ok'
                elif s.startswith('?') or s.startswith('Nessuna corrispondenza') or 'non trovat' in s:
                    tag = 'avviso'
                elif s.startswith('!') or 'ERRORE' in s:
                    tag = 'errore'
                elif s.startswith('=='):
                    tag = 'titolo'
                self.scrivi(t, tag)
        except queue.Empty:
            pass
        self.root.after(100, self.svuota_coda)

    # ---------- impostazioni ----------

    def scegli_disco(self):
        iniziale = '/Volumes' if Path('/Volumes').is_dir() else str(Path.home())
        p = filedialog.askdirectory(title='Scegli la cartella AmorecoFlix sull’SSD (o l’SSD stesso)', initialdir=iniziale)
        if not p:
            return
        q = Path(p)
        if q.name.lower() != 'amorecoflix' and (q / 'AmorecoFlix').is_dir():
            q = q / 'AmorecoFlix'
        if not any((q / c).is_dir() for c, _ in P.CATEGORIE):
            if not messagebox.askyesno('Cartella vuota',
                                       f'In “{q}” non ci sono le cartelle Serie, Anime o Film.\n\n'
                                       'Vuoi crearle adesso? Poi copiaci dentro i video.'):
                return
            for c in ('Serie', 'Anime', 'Film'):
                (q / c).mkdir(parents=True, exist_ok=True)
        self.cfg['disco'] = str(q)
        salva_config(self.cfg)
        self.aggiorna_disco()

    def salva_chiave(self):
        k = self.var_chiave.get().strip()
        if not k:
            return messagebox.showwarning('Chiave TMDB', 'Incolla prima la chiave.')
        self.cfg['chiave'] = k
        os.environ['TMDB_API_KEY'] = k
        salva_config(self.cfg)
        self.var_stato.set('Chiave salvata.')

    def installa_pillow(self):
        def lavoro():
            for extra in ([], ['--user']):
                r = subprocess.run([sys.executable, '-m', 'pip', 'install', *extra, 'pillow'],
                                   capture_output=True, text=True)
                print(r.stdout[-1500:] + r.stderr[-1500:])
                if r.returncode == 0:
                    break
            try:
                import importlib
                importlib.invalidate_caches()
                from PIL import Image, ImageDraw, ImageFilter, ImageFont
                P.Image, P.ImageDraw, P.ImageFilter, P.ImageFont = Image, ImageDraw, ImageFilter, ImageFont
                print('Pillow installato.')
            except ImportError:
                print('! Installazione di Pillow non riuscita.')
            self.coda.put((self.aggiorna_componenti, ()))
        self.avvia(lavoro, 'Installo Pillow…')

    # ---------- esecuzione ----------

    def avvia(self, lavoro, messaggio):
        if self.occupato:
            return
        self.occupato = True
        for b in self.pulsanti + [self.btn_pillow]:
            b.state(['disabled'])
        self.var_stato.set(messaggio)
        self.barra.start(12)

        def corpo():
            vecchio = sys.stdout
            sys.stdout = ScriviInCoda(self.coda)
            esito = 'Fatto.'
            try:
                lavoro()
            except SystemExit as e:
                print(f'\n! {e}')
                esito = 'Interrotto: guarda il messaggio qui sopra.'
            except Exception:
                print('\n! Errore imprevisto:\n' + traceback.format_exc())
                esito = 'Errore: guarda il registro.'
            finally:
                sys.stdout = vecchio
                self.coda.put((self.fine, (esito,)))
        threading.Thread(target=corpo, daemon=True).start()

    def fine(self, esito):
        self.occupato = False
        for b in self.pulsanti + [self.btn_pillow]:
            b.state(['!disabled'])
        self.barra.stop()
        self.var_stato.set(esito)
        self.scrivi('\n')

    def radice(self):
        p = self.cfg.get('disco')
        if not p:
            messagebox.showinfo('Cartella', 'Scegli prima la cartella AmorecoFlix sull’SSD.')
            return None
        if not Path(p).is_dir():
            messagebox.showwarning('Disco', 'Il disco non è collegato. Collegalo e riprova.')
            return None
        return Path(p)

    def tmdb(self):
        k = os.environ.get('TMDB_API_KEY') or self.var_chiave.get().strip()
        if not k:
            messagebox.showinfo('Chiave TMDB', 'Inserisci e salva la chiave TMDB (link “Come ottenerla”).')
            return None
        if not self.cfg.get('chiave'):
            self.salva_chiave()
        return P.Tmdb(k)

    def esegui(self, cmd):
        r = self.radice()
        if not r:
            return
        forza = self.var_forza.get()
        if cmd == 'miniature':
            return self.avvia(lambda: P.cmd_miniature(r, forza), 'Creo le miniature degli episodi…')
        if cmd == 'controlla':
            return self.avvia(lambda: P.cmd_controlla(r), 'Controllo i file…')
        if cmd == 'sottotitoli':
            return self.sottotitoli(r)
        t = self.tmdb()
        if not t:
            return
        if cmd == 'correggi':
            return Correggi(self, r, t)
        if cmd == 'metadati':
            self.avvia(lambda: P.cmd_metadati(r, t, forza=forza), 'Scarico trame e titoli…')
        elif cmd == 'copertine':
            self.avvia(lambda: P.cmd_copertine(r, t, forza), 'Scarico le copertine…')
        else:
            self.avvia(lambda: P.tutto(r, t, forza), 'Preparo il disco… può volerci qualche minuto.')

    def sottotitoli(self, r):
        def lavoro():
            n = P.cmd_sottotitoli(r, False)
            if n:
                self.coda.put((self.conferma_sottotitoli, (r, n)))
        self.avvia(lavoro, 'Cerco i sottotitoli…')

    def conferma_sottotitoli(self, r, n):
        if messagebox.askyesno('Sottotitoli', f'Sposto {n} sottotitoli nella cartella subs/ del disco?\n'
                                              'L’app li trova anche dove sono adesso: è solo per fare ordine.'):
            self.root.after(300, lambda: self.avvia(lambda: P.cmd_sottotitoli(r, True), 'Sposto i sottotitoli…'))


class Correggi:
    """Assegna a mano l'id TMDB di un titolo riconosciuto male e lo riscarica."""
    TIPI = {'serie': 'tv', 'anime': 'tv', 'film': 'movie', 'saga': 'collection'}

    def __init__(self, app, radice, tmdb):
        self.app, self.radice, self.tmdb = app, radice, tmdb
        self.titoli = {c: t for c, t, _ in P.titoli(radice)}
        w = self.w = tk.Toplevel(app.root)
        w.title('Correggi un titolo')
        w.transient(app.root)
        f = ttk.Frame(w, padding=18)
        f.pack(fill='both', expand=True)
        ttk.Label(f, text='1. Quale titolo è sbagliato?').pack(anchor='w')
        self.var_t = tk.StringVar()
        cb = ttk.Combobox(f, textvariable=self.var_t, values=sorted(self.titoli), state='readonly', width=60)
        cb.pack(fill='x', pady=(4, 12))
        ttk.Label(f, text='2. Cercalo su themoviedb.org e incolla qui l’indirizzo della pagina giusta\n'
                          '    (o solo il numero), es. https://www.themoviedb.org/tv/1396-breaking-bad').pack(anchor='w')
        self.var_l = tk.StringVar()
        ttk.Entry(f, textvariable=self.var_l, width=62).pack(fill='x', pady=(4, 12))
        rb = ttk.Frame(f)
        rb.pack(fill='x')
        ttk.Button(rb, text='Apri TMDB', command=lambda: webbrowser.open('https://www.themoviedb.org/search?query='
                   + self.nome_cerca())).pack(side='left')
        ttk.Button(rb, text='Annulla', command=w.destroy).pack(side='right')
        ttk.Button(rb, text='Correggi', command=self.ok).pack(side='right', padx=8)

    def nome_cerca(self):
        import urllib.parse
        k = self.var_t.get()
        nome = k.split('/', 1)[1] if '/' in k else k
        return urllib.parse.quote(P.titolo_anno(nome)[0] if self.titoli.get(k) == 'film' else nome)

    def ok(self):
        chiave, testo = self.var_t.get(), self.var_l.get().strip()
        if not chiave:
            return messagebox.showwarning('Correggi', 'Scegli il titolo.', parent=self.w)
        m = re.search(r'/(tv|movie|collection)/(\d+)', testo) or re.fullmatch(r'\s*(\d+)\s*', testo)
        if not m:
            return messagebox.showwarning('Correggi', 'Non trovo un numero TMDB nel testo incollato.', parent=self.w)
        tipo_link, num = (m.group(1), int(m.group(2))) if m.lastindex == 2 else (None, int(m.group(1)))
        atteso = self.TIPI[self.titoli[chiave]]
        if tipo_link and tipo_link != atteso:
            nomi = {'tv': 'una serie TV', 'movie': 'un film', 'collection': 'una collezione (saga)'}
            return messagebox.showwarning('Correggi', f'Per questo titolo serve la pagina di {nomi[atteso]}, '
                                          f'ma il link è di {nomi[tipo_link]}.', parent=self.w)
        ids_p = self.radice / 'meta' / 'ids.json'
        ids_p.parent.mkdir(exist_ok=True)
        ids = P.leggi_json(ids_p) or {}
        ids[chiave] = num
        P.scrivi_json(ids_p, ids)
        self.w.destroy()
        r, t = self.radice, self.tmdb

        def lavoro():
            print(f'== Correggo {chiave} con l’id TMDB {num} ==')
            P.cmd_metadati(r, t, solo=chiave, forza=True)
            P.cmd_copertine(r, t, forza=True, solo=chiave)
        self.app.avvia(lavoro, f'Correggo {chiave}…')


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use('aqua' if sys.platform == 'darwin' else 'clam')
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
