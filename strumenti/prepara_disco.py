#!/usr/bin/env python3
"""
AmorecoFlix - prepara il disco (versione italiana, senza PowerShell).

Funziona su Windows, macOS e Linux con Python 3.8+.
Sostituisce gli script .ps1 originali e scrive sul disco gli stessi file che
l'app della TV legge:

  AmorecoFlix/
    Serie/  Anime/  Film/            (vanno bene anche Series/ Animes/ Filmes/)
    meta/biblioteca.json             titoli, trame, anni, generi, episodi (TMDB)
    meta/fundos/<nome>.jpg           sfondi 16:9
    meta/posters/<film>.jpg          locandine dei film
    thumbs/<cartella>.jpg            locandina di serie, stagione e saga
    thumbs/<file video>.jpg          miniatura di ogni episodio o film
    subs/<file video>.<lingua>.srt   sottotitoli esterni (comando "sottotitoli")

Uso piu' semplice: doppio clic sul file (oppure "python prepara_disco.py")
e rispondi alle domande. Comandi per chi usa il terminale:

  python prepara_disco.py tutto        E:\\AmorecoFlix   metadati + copertine + miniature
  python prepara_disco.py metadati     E:\\AmorecoFlix   [--solo "Nome"] [--forza]
  python prepara_disco.py copertine    E:\\AmorecoFlix   [--forza]
  python prepara_disco.py miniature    E:\\AmorecoFlix   [--forza]      (serve ffmpeg)
  python prepara_disco.py sottotitoli  E:\\AmorecoFlix   [--applica]
  python prepara_disco.py controlla    E:\\AmorecoFlix                  (serve ffprobe)
  python prepara_disco.py chiave                         salva la chiave TMDB

La chiave TMDB (gratuita: themoviedb.org > Impostazioni > API) viene letta da
TMDB_API_KEY nell'ambiente o dal file .env accanto a questo script.
Pillow (pip install pillow) e' facoltativo: serve solo per la fascia
"STAGIONE N" sulle copertine delle stagioni e per le miniature dei film.

Codice derivato da AmorecoFlix di Pablitorox (licenza MIT).
"""
import argparse, json, os, re, shutil, subprocess, sys, time, unicodedata
import urllib.parse, urllib.request, urllib.error
from datetime import datetime
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
except ImportError:          # facoltativo
    Image = None

QUI = Path(__file__).resolve().parent
LINGUA = 'it-IT'
VIDEO_EXT = {'.mp4', '.mkv', '.avi', '.mov', '.m4v', '.ts', '.webm', '.wmv', '.mpg', '.mpeg', '.m2ts'}
SUB_EXT = {'.srt', '.ass', '.ssa', '.vtt'}
MIN_VIDEO = 8 * 1024 * 1024      # sotto 8 MB: campione o pubblicita', come nell'app
CATEGORIE = [('Serie', 'serie'), ('Series', 'serie'), ('Anime', 'anime'), ('Animes', 'anime'),
             ('Film', 'film'), ('Filmes', 'film')]
NASCOSTE = {'thumbs', 'subs', 'meta'}

# pubblicita' dei siti di torrent: stessa regola dell'app (isJunkVideo)
JUNK = re.compile(r'(^|[^a-z0-9\u00c0-\u00ff])(promo|1xbet|comando\.to|comandotorrents?|torrentdosfilmes|bludv|'
                  r'lapumia|hipnos|douglasvip|thepiratefilmes|amostras?|samples?|trailer|propaganda)(?![a-z0-9\u00c0-\u00ff])', re.I)
HA_EPISODIO = re.compile(r'[sS]\d{1,2}[\s._-]*[eE]\d{1,3}|\b\d{1,2}x\d{1,3}\b|epis[oó]dio\s*\d', re.I)


# ============================== utilita' ==============================

def stampa(msg='', colore=None):
    codici = {'verde': '32', 'giallo': '33', 'rosso': '31', 'ciano': '36'}
    if colore and sys.stdout.isatty() and os.name != 'nt':
        msg = f'\033[{codici[colore]}m{msg}\033[0m'
    print(msg, flush=True)


def e_video(p: Path):
    if p.suffix.lower() not in VIDEO_EXT:
        return False
    try:
        if p.stat().st_size < MIN_VIDEO:
            return False
    except OSError:
        return False
    if JUNK.search(p.stem) and not HA_EPISODIO.search(p.stem):
        return False
    return True


def nome_sicuro(s):
    return re.sub(r'[\\/:*?"<>|]', '_', s)


def leggi_json(p: Path):
    try:
        return json.loads(p.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return None


def scrivi_json(p: Path, dati):
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(dati, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, p)


def valore_env(nome):
    v = os.environ.get(nome)
    if v:
        return v.strip()
    f = QUI / '.env'
    if f.exists():
        for riga in f.read_text(encoding='utf-8-sig').splitlines():
            m = re.match(r'\s*' + nome + r'\s*=(.*)$', riga)
            if m:
                return m.group(1).strip().strip('"') or None
    return None


def trova_strumento(nome):
    p = shutil.which(nome)
    if p:
        return p
    accanto = QUI / (nome + ('.exe' if os.name == 'nt' else ''))
    return str(accanto) if accanto.exists() else None


def numero_stagione(nome):
    """Numero di stagione dal nome della cartella (0 = non e' una stagione)."""
    for rx in (r'(\d{1,2})\s*[ªºa°]?\s*(?:temporada|stagione)', r'(?:temporada|stagione)\s*(\d{1,2})',
               r'season\s*(\d{1,2})', r'\bS(\d{1,2})\b'):
        m = re.search(rx, nome, re.I)
        if m:
            return int(m.group(1))
    return 0


def stagione_episodio(nome_file, stagione_cartella=0):
    n = Path(nome_file).stem
    m = re.search(r'[sS](\d{1,2})[\s._-]*[eE](\d{1,3})', n)
    if m:
        return int(m.group(1)), int(m.group(2))
    m = re.search(r'\b(\d{1,2})\s*x\s*(\d{1,3})\b', n)
    if m:
        return int(m.group(1)), int(m.group(2))
    s = stagione_cartella or 1
    for rx in (r'epis[oó]dio\s*(\d{1,3})', r'\bep\.?\s*(\d{1,3})\b', r'^\s*(\d{1,3})(?:\s|[._-])'):
        m = re.search(rx, n, re.I)
        if m:
            return s, int(m.group(1))
    return None


def normalizza(s):
    s = unicodedata.normalize('NFKD', str(s).lower())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r'(\d)\s*[ºª°]', r'\1', s)
    s = re.sub(r'\b\d+\s*a?\s*(temporada|stagione)\b|\b(season|stagione)\s*\d+\b', '', s)
    s = re.sub(r'[:\-\u2013\u2014_.,]', ' ', s)
    s = re.sub(r'[^\w ]', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def sovrapposizione(q, n):
    qw = {w for w in q.split() if len(w) >= 2}
    nw = [w for w in n.split() if len(w) >= 2]
    if not nw:
        return 0.0
    return sum(1 for w in nw if w in qw) / len(nw)


def titolo_anno(nome_file):
    n = Path(nome_file).stem if Path(nome_file).suffix.lower() in VIDEO_EXT else nome_file
    m = re.search(r'\(((?:19|20)\d{2})\)', n)
    anno = int(m.group(1)) if m else None
    t = re.sub(r'\((19|20)\d{2}\).*$', '', n)
    t = re.sub(r'\[[^\]]*\].*$', '', t)
    t = re.sub(r'[._]+', ' ', t)
    return re.sub(r'\s{2,}', ' ', re.sub(r'\s*[-\u2013:]\s*$', '', t)).strip(), anno


# ============================== TMDB ==============================

class Tmdb:
    def __init__(self, chiave):
        self.chiave = chiave
        self.bearer = chiave.startswith('eyJ')      # token di lettura v4

    def get(self, percorso, lingua=LINGUA, **extra):
        q = dict(extra)
        if lingua:
            q['language'] = lingua
        if not self.bearer:
            q['api_key'] = self.chiave
        url = 'https://api.themoviedb.org/3' + percorso + '?' + urllib.parse.urlencode(q)
        req = urllib.request.Request(url, headers={'Accept': 'application/json'})
        if self.bearer:
            req.add_header('Authorization', 'Bearer ' + self.chiave)
        for n in range(1, 4):
            try:
                with urllib.request.urlopen(req, timeout=25) as r:
                    return json.loads(r.read().decode('utf-8'))
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code == 401:
                    sys.exit('Chiave TMDB non valida (errore 401). Controlla il file .env.')
                time.sleep(0.7 * n)
            except (urllib.error.URLError, TimeoutError, ValueError):
                time.sleep(0.7 * n)
        return None

    def immagine(self, path, misura, dest: Path):
        if not path:
            return False
        url = f'https://image.tmdb.org/t/p/{misura}{path}'
        for _ in range(3):
            try:
                with urllib.request.urlopen(url, timeout=60) as r:
                    dati = r.read()
                tmp = dest.with_name(dest.name + '.part')
                tmp.write_bytes(dati)
                os.replace(tmp, dest)
                return True
            except (urllib.error.URLError, TimeoutError, OSError):
                time.sleep(2)
        return False

    def cerca_serie(self, nome_cartella, serve_poster=False):
        base = re.sub(r'\s*[-\u2013]?\s*\d+\s*[aª]?\s*(temporada|stagione)\s*$', '', nome_cartella, flags=re.I).strip()
        query = list(dict.fromkeys(q for q in (base, re.sub(r'\s+\d+\s*$', '', base)) if len(q.strip()) >= 2))
        migliore, punti_m, ov_m = None, -1e9, 0
        for q in query:
            qn = normalizza(q)
            r = self.get('/search/tv', query=q) or {}
            for h in (r.get('results') or [])[:6]:
                if serve_poster and not h.get('poster_path'):
                    continue
                hn, ho = normalizza(h.get('name', '')), normalizza(h.get('original_name', ''))
                ov = max(sovrapposizione(qn, hn), sovrapposizione(qn, ho))
                p = ov * 4000 + float(h.get('popularity') or 0) + (3000 if qn in (hn, ho) else 0)
                if p > punti_m:
                    migliore, punti_m, ov_m = h, p, ov
            if migliore and ov_m >= 0.8:
                break
            time.sleep(0.15)
        return migliore if migliore and ov_m >= 0.34 else None

    def cerca_film(self, nome_file, serve_poster=False):
        titolo, anno = titolo_anno(nome_file)
        query = [titolo, re.sub(r'\s+(\d+)\s*[-\u2013:]\s*', r'\1 ', titolo),
                 re.sub(r'\s+\d+\s*[-\u2013:]\s*', ' ', titolo), re.sub(r'\s*[-\u2013:].*$', '', titolo)]
        query = list(dict.fromkeys(q.strip() for q in query if len(q.strip()) >= 2))
        migliore, punti_m = None, -1e9
        for q in query:
            qn = normalizza(q)
            r = self.get('/search/movie', query=q, include_adult='false') or {}
            for h in (r.get('results') or [])[:6]:
                if serve_poster and not h.get('poster_path'):
                    continue
                p = float(h.get('popularity') or 0)
                tn, on = normalizza(h.get('title', '')), normalizza(h.get('original_title', ''))
                if qn in (tn, on):
                    p += 5000
                elif tn and (tn.startswith(qn) or qn.startswith(tn)):
                    p += 800
                m = re.match(r'(\d{4})', h.get('release_date') or '')
                if anno and m:
                    d = abs(int(m.group(1)) - anno)
                    p += 2000 if d == 0 else 600 if d <= 1 else 100 if d <= 2 else -800
                if p > punti_m:
                    migliore, punti_m = h, p
            if migliore and normalizza(migliore.get('title', '')) == normalizza(titolo) and \
                    (not anno or (migliore.get('release_date') or '').startswith(str(anno))):
                break
            time.sleep(0.15)
        return migliore if migliore and punti_m > 0 else None

    def cerca_saga(self, nome_cartella, serve_poster=False):
        qn = normalizza(nome_cartella)
        r = self.get('/search/collection', query=nome_cartella) or {}
        via = r'\b(collezione|colecao|collection|saga|trilogia|filmes|film|the movies?)\b'
        migliore, ov_m = None, 0
        for h in (r.get('results') or [])[:8]:
            if serve_poster and not h.get('poster_path'):
                continue
            a = re.sub(via, '', normalizza(h.get('name', ''))).strip()
            b = re.sub(via, '', normalizza(h.get('original_name', ''))).strip()
            ov = max(sovrapposizione(qn, a), sovrapposizione(qn, b))
            if ov > ov_m:
                migliore, ov_m = h, ov
        return migliore if migliore and ov_m >= 0.5 else None


# ============================== libreria sul disco ==============================

def trova_radice(percorso):
    p = Path(percorso).expanduser()
    if not p.is_dir():
        sys.exit(f'Cartella non trovata: {p}')
    if p.name.lower() != 'amorecoflix' and (p / 'AmorecoFlix').is_dir():
        p = p / 'AmorecoFlix'
    if not any((p / c).is_dir() for c, _ in CATEGORIE):
        sys.exit(f'In {p} non trovo nessuna delle cartelle Serie, Anime o Film.\n'
                 'Indica la cartella AmorecoFlix del disco (o il disco stesso).')
    return p


def titoli(radice: Path):
    """[(chiave, tipo, percorso)] come li vede l'app. tipo: serie | anime | film | saga"""
    out = []
    for cat, tipo in CATEGORIE:
        d = radice / cat
        if not d.is_dir():
            continue
        for e in sorted(d.iterdir(), key=lambda x: x.name.lower()):
            if e.name.startswith('.'):
                continue
            chiave = f'{cat}/{e.name}'
            if tipo == 'film':
                if e.is_dir():
                    out.append((chiave, 'saga', e))
                elif e_video(e):
                    out.append((chiave, 'film', e))
            elif e.is_dir():
                out.append((chiave, tipo, e))
    return out


def video_sotto(cartella: Path):
    return [p for p in cartella.rglob('*') if p.is_file() and e_video(p)
            and not any(x.lower() in NASCOSTE for x in p.relative_to(cartella).parts[:-1])]


def stagioni_di(cartella: Path):
    return [(numero_stagione(d.name), d) for d in sorted(cartella.iterdir())
            if d.is_dir() and numero_stagione(d.name)]


def anno_da(data):
    m = re.match(r'(\d{4})', data or '')
    return int(m.group(1)) if m else None


# ============================== metadati ==============================

def cmd_metadati(radice: Path, tmdb: Tmdb, solo=None, forza=False):
    meta = radice / 'meta'
    fondi, posters = meta / 'fundos', meta / 'posters'
    fondi.mkdir(parents=True, exist_ok=True)
    posters.mkdir(parents=True, exist_ok=True)
    jp = meta / 'biblioteca.json'
    vecchio = leggi_json(jp) or {}
    tit = dict(vecchio.get('titulos') or {}) if (not forza or solo) else {}
    ids = leggi_json(meta / 'ids.json') or {}
    elenco = titoli(radice)
    mancanti, senza_titolo = [], 0

    def salva():
        scrivi_json(jp, {'versao': 1, 'gerado': datetime.now().strftime('%Y-%m-%dT%H:%M:%S'), 'titulos': tit})

    def scarica(path, misura, cartella, nome):
        if not path:
            return None
        f = nome_sicuro(nome) + '.jpg'
        dest = cartella / f
        if dest.exists() and not forza:
            return f
        return f if tmdb.immagine(path, misura, dest) else None

    if not solo:
        chiavi = {c for c, _, _ in elenco}
        for k in [k for k in tit if k not in chiavi]:
            del tit[k]
            stampa(f'  - rimosso: {k}')

    def voluto(chiave, p):
        return not solo or solo.lower() in chiave.lower() or solo.lower() in p.name.lower()

    def film_da_tmdb(fid, nome_file, con_immagini):
        m = tmdb.get(f'/movie/{fid}')
        if not m:
            return None
        trama = m.get('overview') or ((tmdb.get(f'/movie/{fid}', 'en-US') or {}).get('overview') or '')
        e = {'tipo': 'filme', 'tmdb': int(fid), 'titulo': m.get('title') or '', 'original': m.get('original_title') or '',
             'ano': anno_da(m.get('release_date')), 'min': m.get('runtime'),
             'generos': [g['name'] for g in m.get('genres') or []], 'sinopse': trama,
             'nota': round(float(m.get('vote_average') or 0), 1), 'idioma': m.get('original_language') or ''}
        if con_immagini:
            e['fundo'] = scarica(m.get('backdrop_path'), 'w1280', fondi, nome_file)
            e['poster'] = scarica(m.get('poster_path'), 'w342', posters, nome_file)
        return e

    n = 0
    for chiave, tipo, p in elenco:
        if not voluto(chiave, p):
            continue
        n += 1
        prec = tit.get(chiave) or {}

        if tipo in ('serie', 'anime'):
            e = {} if forza else dict(prec)
            e['tipo'] = tipo
            # file -> [stagione, episodio]: sempre rifatto, cosi' entrano gli episodi nuovi
            arch = {}
            for num, cart in [(0, p)] + stagioni_di(p):
                for f in sorted(cart.iterdir()):
                    if f.is_file() and e_video(f):
                        se = stagione_episodio(f.name, num)
                        if se:
                            arch[f.name] = list(se)
            e['arquivos'] = arch
            sid = ids.get(chiave) or e.get('tmdb')
            if not sid:
                h = tmdb.cerca_serie(p.name)
                sid = h and h['id']
            if not sid:
                stampa(f'  ? {chiave}', 'giallo')
                mancanti.append(chiave)
                tit[chiave] = e
                salva()
                continue
            if forza or not e.get('titulo') or not e.get('fundo') or e.get('tmdb') != sid:
                tv = tmdb.get(f'/tv/{sid}')
                if not tv:
                    stampa(f'  ! errore leggendo /tv/{sid}', 'rosso')
                    tit[chiave] = e
                    continue
                trama = tv.get('overview') or ((tmdb.get(f'/tv/{sid}', 'en-US') or {}).get('overview') or '')
                e.update({'tmdb': int(sid), 'titulo': tv.get('name') or '', 'original': tv.get('original_name') or '',
                          'ano': anno_da(tv.get('first_air_date')), 'generos': [g['name'] for g in tv.get('genres') or []],
                          'sinopse': trama, 'nota': round(float(tv.get('vote_average') or 0), 1),
                          'idioma': tv.get('original_language') or '', 'temporadasTmdb': tv.get('number_of_seasons') or 0,
                          'fundo': scarica(tv.get('backdrop_path'), 'w1280', fondi, p.name), 'temporadas': {}})
            temps = dict(e.get('temporadas') or {})
            for s in sorted({v[0] for v in arch.values()}):
                if str(s) in temps:
                    continue
                sea = tmdb.get(f'/tv/{sid}/season/{s}')
                if not sea:
                    stampa(f'    stagione {s}: non trovata su TMDB', 'giallo')
                    continue
                generico = re.compile(r'^(Episodio|Episódio|Episode)\s*\d+$', re.I)
                eps = {str(x['episode_number']): {'titulo': x.get('name') or '', 'sinopse': x.get('overview') or '',
                                                  'min': x.get('runtime')} for x in sea.get('episodes') or []}
                if any(not v['titulo'] or generico.match(v['titulo']) for v in eps.values()):
                    en = tmdb.get(f'/tv/{sid}/season/{s}', 'en-US') or {}
                    for x in en.get('episodes') or []:
                        k = str(x['episode_number'])
                        if k in eps and (not eps[k]['titulo'] or generico.match(eps[k]['titulo'])) \
                                and x.get('name') and not generico.match(x['name']):
                            eps[k]['titulo'] = x['name']
                            eps[k]['sinopse'] = eps[k]['sinopse'] or x.get('overview') or ''
                temps[str(s)] = {'nome': sea.get('name') or '', 'episodios': eps}
                stampa(f'    stagione {s}: {len(eps)} episodi')
                time.sleep(0.12)
            e['temporadas'] = temps
            senza_titolo += sum(1 for s, ep in arch.values() if str(ep) not in (temps.get(str(s)) or {}).get('episodios', {}))
            stampa(f'  OK {chiave}  ->  {e.get("titulo")} ({e.get("ano")})', 'verde')
            tit[chiave] = e

        elif tipo == 'film':
            if prec.get('titulo') and prec.get('fundo') and not forza and not solo:
                continue
            fid = ids.get(chiave) or prec.get('tmdb')
            if not fid:
                h = tmdb.cerca_film(p.name)
                fid = h and h['id']
            e = film_da_tmdb(fid, p.name, True) if fid else None
            if not e:
                stampa(f'  ? {chiave}', 'giallo')
                mancanti.append(chiave)
                e = {'tipo': 'filme'}
            else:
                stampa(f'  OK {chiave}  ->  {e["titulo"]} ({e["ano"]})', 'verde')
            tit[chiave] = e

        else:   # saga: cartella dentro Film
            e = {} if forza else dict(prec)
            e['tipo'] = 'colecao'
            cid = ids.get(chiave) or e.get('tmdb')
            if not cid:
                h = tmdb.cerca_saga(p.name)
                cid = h and h['id']
            if cid and (forza or not e.get('titulo') or not e.get('fundo')):
                c = tmdb.get(f'/collection/{cid}')
                if c:
                    nome = re.sub(r'\s*[-:\u2013]?\s*(Collezione|Coleção|Collection|Saga)\s*$', '', c.get('name') or '', flags=re.I)
                    nome = re.sub(r'^\s*(Collezione|Coleção|Collection|Saga)\s*[-:\u2013]?\s*', '', nome, flags=re.I).strip()
                    e.update({'tmdb': int(cid), 'titulo': nome, 'sinopse': c.get('overview') or '',
                              'fundo': scarica(c.get('backdrop_path'), 'w1280', fondi, p.name)})
            e.setdefault('titulo', p.name)
            films = dict(e.get('filmes') or {})
            vids = video_sotto(p)
            nomi = {v.name for v in vids}
            films = {k: v for k, v in films.items() if k in nomi}
            for v in vids:
                if v.name in films and not forza:
                    continue
                h = tmdb.cerca_film(v.name)
                if not h:
                    stampa(f'    ? {v.name}', 'giallo')
                    continue
                m = film_da_tmdb(h['id'], v.name, False)
                if m:
                    m.pop('tipo', None)
                    films[v.name] = m
                time.sleep(0.12)
            e['filmes'] = films
            anni = sorted(f['ano'] for f in films.values() if f.get('ano'))
            if not e.get('ano') and anni:
                e['ano'] = anni[0]
            if not e.get('sinopse'):
                e['sinopse'] = next((f['sinopse'] for f in films.values() if f.get('sinopse')), '')
            stampa(f'  OK {chiave}  ->  {e["titulo"]} ({len(films)} film)', 'verde')
            tit[chiave] = e

        salva()      # salvataggio parziale: un'interruzione non perde il lavoro fatto
        time.sleep(0.15)

    salva()
    stampa(f'\nbiblioteca.json: {len(tit)} titoli ({n} elaborati ora)', 'verde')
    if mancanti:
        stampa(f'Nessuna corrispondenza su TMDB per {len(mancanti)} titoli. Correggi a mano in meta/ids.json,', 'giallo')
        stampa('ad esempio { "Serie/Nome cartella": 1396 } con l\'id preso dall\'indirizzo della pagina TMDB:')
        for k in mancanti:
            stampa(f'  {k}')
    if senza_titolo:
        stampa(f'Episodi senza titolo su TMDB: {senza_titolo}', 'giallo')


# ============================== copertine ==============================

def font(dim):
    if not Image:
        return None
    for nome in ('DejaVuSans-Bold.ttf', 'arialbd.ttf', 'Arial Bold.ttf', 'georgiab.ttf',
                 '/System/Library/Fonts/Supplemental/Arial Bold.ttf', 'C:/Windows/Fonts/arialbd.ttf',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'):
        try:
            return ImageFont.truetype(nome, dim)
        except OSError:
            continue
    return ImageFont.load_default()


def fascia_stagione(src: Path, dest: Path, testo):
    """Locandina nel suo formato + fascia scura in alto con 'STAGIONE N'."""
    img = Image.open(src).convert('RGB')
    img = img.resize((500, round(img.height * 500 / img.width)))
    ov = Image.new('RGBA', img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rectangle([0, 0, 500, 54], fill=(0, 0, 0, 158))
    img = Image.alpha_composite(img.convert('RGBA'), ov).convert('RGB')
    d, f = ImageDraw.Draw(img), font(24)
    w = d.textlength(testo, font=f)
    d.text(((500 - w) / 2 + 1, 15 + 2), testo, font=f, fill=(0, 0, 0))
    d.text(((500 - w) / 2, 15), testo, font=f, fill=(255, 255, 255))
    img.save(dest, 'JPEG', quality=88)


def miniatura_film(src: Path, dest: Path, e_sfondo):
    """16:9 854x480: sfondo con titolo cosi' com'e', oppure locandina su fondo sfocato."""
    img = Image.open(src).convert('RGB')
    W, H = 854, 480
    if e_sfondo:
        r = max(W / img.width, H / img.height)
        img = img.resize((round(img.width * r), round(img.height * r)))
        x, y = (img.width - W) // 2, (img.height - H) // 2
        img.crop((x, y, x + W, y + H)).save(dest, 'JPEG', quality=88)
        return
    r = max(W / img.width, H / img.height)
    bg = img.resize((round(img.width * r), round(img.height * r)))
    x, y = (bg.width - W) // 2, (bg.height - H) // 2
    bg = bg.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(24))
    bg = Image.eval(bg, lambda v: int(v * 0.85))
    fg = img.resize((round(img.width * H / img.height), H))
    bg.paste(fg, ((W - fg.width) // 2, 0))
    bg.save(dest, 'JPEG', quality=88)


def cmd_copertine(radice: Path, tmdb: Tmdb, forza=False, solo=None):
    thumbs = radice / 'thumbs'
    thumbs.mkdir(exist_ok=True)
    tmp = radice / 'meta' / '_tmp'
    tmp.mkdir(parents=True, exist_ok=True)
    if not Image:
        stampa('Pillow non installato: copertine senza fascia "STAGIONE" e senza miniature dei film.', 'giallo')
        stampa('Per averle: pip install pillow', 'giallo')
    ok = salt = 0
    elenco = titoli(radice)
    # stessi id dei metadati: una correzione in ids.json vale anche per le copertine
    tit = (leggi_json(radice / 'meta' / 'biblioteca.json') or {}).get('titulos') or {}
    ids = leggi_json(radice / 'meta' / 'ids.json') or {}

    def id_noto(chiave):
        return ids.get(chiave) or (tit.get(chiave) or {}).get('tmdb')

    def con_id(percorso, chiave, cerca):
        i = id_noto(chiave)
        if i:
            d = tmdb.get(percorso + str(i)) or {}
            if d.get('poster_path'):
                return {'id': int(i), 'poster_path': d['poster_path'], 'title': d.get('title') or d.get('name')}
        return cerca()

    # nomi di cartelle di stagione usati da piu' serie (es. "Season 01"): la copertina
    # e' cercata per nome, quindi in quel caso non si puo' assegnare a una sola serie
    conteggio = {}
    for _, tipo, p in elenco:
        if tipo in ('serie', 'anime'):
            for _, d in stagioni_di(p):
                conteggio[d.name.lower()] = conteggio.get(d.name.lower(), 0) + 1

    for chiave, tipo, p in elenco:
        if solo and solo.lower() not in chiave.lower():
            continue
        if tipo in ('serie', 'anime'):
            h = con_id('/tv/', chiave, lambda: tmdb.cerca_serie(p.name, serve_poster=True))
            if not h:
                stampa(f'  ? nessuna locandina: {chiave}', 'giallo')
                continue
            dest = thumbs / (p.name + '.jpg')
            if forza or not dest.exists():
                if tmdb.immagine(h['poster_path'], 'w500', dest):
                    ok += 1
                    stampa(f'  OK {p.name}', 'verde')
            for num, d in stagioni_di(p):
                dest = thumbs / (d.name + '.jpg')
                if conteggio.get(d.name.lower(), 0) > 1:
                    salt += 1
                    continue
                if dest.exists() and not forza:
                    continue
                pp = None
                for lingua in ('en-US', '', LINGUA):
                    s = tmdb.get(f'/tv/{h["id"]}/season/{num}', lingua) or {}
                    if s.get('poster_path'):
                        pp = s['poster_path']
                        break
                pp = pp or h['poster_path']
                src = tmp / 'stagione.jpg'
                if not tmdb.immagine(pp, 'w500', src):
                    continue
                if Image:
                    fascia_stagione(src, dest, f'STAGIONE {num}')
                else:
                    shutil.copyfile(src, dest)
                ok += 1
                stampa(f'    OK {d.name}  ->  STAGIONE {num}', 'verde')
        elif tipo == 'saga':
            h = con_id('/collection/', chiave, lambda: tmdb.cerca_saga(p.name, serve_poster=True))
            dest = thumbs / (p.name + '.jpg')
            if h and (forza or not dest.exists()) and tmdb.immagine(h['poster_path'], 'w500', dest):
                ok += 1
                stampa(f'  OK {p.name}', 'verde')
            filmes = (tit.get(chiave) or {}).get('filmes') or {}
            for v in video_sotto(p):
                ok += copertina_film(tmdb, v, thumbs, tmp, True, forza, (filmes.get(v.name) or {}).get('tmdb'))
        else:
            ok += copertina_film(tmdb, p, thumbs, tmp, False, forza, id_noto(chiave))
    shutil.rmtree(tmp, ignore_errors=True)
    stampa(f'\ncopertine: {ok} create', 'verde')
    if salt:
        stampa(f'{salt} cartelle di stagione hanno un nome uguale in piu\' serie (es. "Season 01"): niente copertina.', 'giallo')
        stampa('Rinominale come "Nome serie - Stagione 1" per averla.', 'giallo')


def copertina_film(tmdb, video: Path, thumbs: Path, tmp: Path, in_saga, forza, fid=None):
    """Miniatura 16:9 del film (sostituisce il fotogramma del video)."""
    dest = thumbs / (video.name + '.jpg')
    if dest.exists() and not forza:
        return 0
    h = (tmdb.get(f'/movie/{fid}') if fid else None) or tmdb.cerca_film(video.name, serve_poster=True)
    if h and not h.get('poster_path'):
        h = None
    if not h:
        stampa(f'  ? nessuna corrispondenza: {video.name}', 'giallo')
        return 0
    src = tmp / 'film.jpg'
    sfondo = None
    if in_saga:     # nei film di una saga: sfondo 16:9 con il titolo scritto (it, poi en)
        r = tmdb.get(f'/movie/{h["id"]}/images', None, include_image_language='it,en') or {}
        cand = [b for b in r.get('backdrops') or [] if b.get('iso_639_1') in ('it', 'en')
                and 1.6 < float(b.get('aspect_ratio') or 0) < 1.9]
        cand.sort(key=lambda b: (b['iso_639_1'] != 'it', -float(b.get('vote_average') or 0), -int(b.get('vote_count') or 0)))
        sfondo = cand[0]['file_path'] if cand else None
    if sfondo and tmdb.immagine(sfondo, 'w780', src):
        if Image:
            miniatura_film(src, dest, True)
        else:
            shutil.copyfile(src, dest)
    elif tmdb.immagine(h['poster_path'], 'w500', src):
        if Image:
            miniatura_film(src, dest, False)
        else:
            shutil.copyfile(src, dest)
    else:
        return 0
    stampa(f'  OK {video.name}  ->  {h.get("title")}', 'verde')
    time.sleep(0.2)
    return 1


# ============================== miniature degli episodi ==============================

def cmd_miniature(radice: Path, forza=False):
    ffmpeg, ffprobe = trova_strumento('ffmpeg'), trova_strumento('ffprobe')
    if not ffmpeg:
        stampa('ffmpeg non trovato: salto le miniature degli episodi.', 'giallo')
        stampa('Installalo (Windows: winget install Gyan.FFmpeg, Mac: brew install ffmpeg) o mettilo accanto allo script.')
        return
    thumbs = radice / 'thumbs'
    thumbs.mkdir(exist_ok=True)
    vids = []
    for _, tipo, p in titoli(radice):
        vids += [p] if p.is_file() else video_sotto(p)
    fatte = salt = fall = 0
    for i, v in enumerate(vids, 1):
        dest = thumbs / (v.name + '.jpg')
        if dest.exists() and not forza:
            salt += 1
            continue
        durata = 600.0
        if ffprobe:
            try:
                o = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(v)],
                                   capture_output=True, text=True, timeout=60).stdout.strip()
                durata = float(o) if o else durata
            except (ValueError, subprocess.SubprocessError):
                pass
        for ss in (max(30, min(durata * 0.15, 420)), 5):
            subprocess.run([ffmpeg, '-y', '-loglevel', 'error', '-ss', str(int(ss)), '-i', str(v), '-frames:v', '1',
                            '-vf', 'scale=480:-2', '-q:v', '3', str(dest)], capture_output=True, timeout=180)
            if dest.exists():
                break
        if dest.exists():
            fatte += 1
            stampa(f'  [{i}/{len(vids)}] {v.name}')
        else:
            fall += 1
            stampa(f'  ERRORE (file danneggiato?): {v.name}', 'giallo')
    stampa(f'\nminiature: {fatte} create, {salt} gia\' presenti, {fall} errori', 'verde')


# ============================== sottotitoli ==============================

LINGUE_SUB = {'it': 'it', 'ita': 'it', 'italiano': 'it', 'italian': 'it', 'en': 'en', 'eng': 'en', 'english': 'en',
              'pt': 'pt', 'por': 'pt', 'pt-br': 'pt', 'es': 'es', 'spa': 'es', 'fr': 'fr', 'fre': 'fr', 'de': 'de', 'ger': 'de'}


def cmd_sottotitoli(radice: Path, applica=False):
    """Sposta i sottotitoli accanto ai video nella cartella centrale subs/."""
    subs = radice / 'subs'
    piano = []
    for _, tipo, p in titoli(radice):
        if p.is_file():
            continue
        for s in p.rglob('*'):
            if not s.is_file() or s.suffix.lower() not in SUB_EXT:
                continue
            # cerca il video: stessa cartella o cartella superiore (per le cartelle "Subs")
            stem = s.stem.lower()
            lingua, forzati = '', False
            for _ in range(3):
                m = re.search(r'\.([a-z\-]{2,8})$', stem)
                if not m:
                    break
                tok = m.group(1)
                if tok == 'forced':
                    forzati = True
                elif tok in LINGUE_SUB:
                    lingua = lingua or LINGUE_SUB[tok]
                elif tok not in ('sdh', 'hi', 'cc'):
                    break
                stem = stem[:m.start()]
            video = None
            for cart in (s.parent, s.parent.parent):
                for v in cart.iterdir() if cart.is_dir() else []:
                    if v.is_file() and v.suffix.lower() in VIDEO_EXT and v.stem.lower() == stem:
                        video = v
                        break
                if video:
                    break
            if not video:
                stampa(f'  ? non trovo il video di: {s.relative_to(radice)}', 'giallo')
                continue
            nome = video.name + ('.' + lingua if lingua else '') + ('.forced' if forzati else '') + s.suffix.lower()
            piano.append((s, subs / nome))
    if not piano:
        stampa('Nessun sottotitolo da sistemare.')
        return 0
    for src, dest in piano:
        stampa(f'  {src.relative_to(radice)}  ->  subs/{dest.name}')
    if not applica:
        stampa(f'\nSimulazione: {len(piano)} sottotitoli. Aggiungi --applica per spostarli davvero.', 'giallo')
        return len(piano)
    subs.mkdir(exist_ok=True)
    for src, dest in piano:
        shutil.move(str(src), str(dest))
    stampa(f'\n{len(piano)} sottotitoli spostati in subs/', 'verde')
    return len(piano)


# ============================== controllo compatibilita' ==============================

def cmd_controlla(radice: Path):
    ffprobe = trova_strumento('ffprobe')
    if not ffprobe:
        sys.exit('ffprobe non trovato (fa parte di ffmpeg).')
    vids = []
    for _, tipo, p in titoli(radice):
        vids += [p] if p.is_file() else video_sotto(p)
    problemi = 0
    for v in vids:
        r = None
        try:
            r = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'stream=codec_type,codec_name:format=duration',
                                '-of', 'json', str(v)], capture_output=True, text=True, timeout=120)
            info = json.loads(r.stdout or '{}')
        except (subprocess.SubprocessError, ValueError):
            info = {}
        note = []
        if r is None or r.returncode != 0 or not info.get('streams'):
            note.append('non leggibile o danneggiato')
        dur = float((info.get('format') or {}).get('duration') or 0)
        if info.get('streams') and dur <= 0:
            note.append('durata mancante (file troncato?)')
        for s in info.get('streams') or []:
            c, t = (s.get('codec_name') or '').lower(), s.get('codec_type')
            if t == 'video' and c not in ('h264', 'hevc', 'mpeg4', 'vp9', 'av1', 'mjpeg', 'png'):
                note.append(f'video {c}: la TV potrebbe non leggerlo')
            if t == 'audio' and c in ('dts', 'truehd', 'mlp'):
                note.append(f'audio {c}: le TV Samsung recenti non lo decodificano')
            if t == 'subtitle' and c in ('hdmv_pgs_subtitle', 'dvd_subtitle', 'dvb_subtitle'):
                note.append(f'sottotitoli {c} (immagine): la TV potrebbe ignorarli')
        if note:
            problemi += 1
            stampa(f'  {v.relative_to(radice)}', 'giallo')
            for n in dict.fromkeys(note):
                stampa(f'      - {n}')
    stampa(f'\n{len(vids)} video controllati, {problemi} con possibili problemi.', 'verde' if not problemi else 'giallo')


# ============================== avvio ==============================

def chiedi_chiave(obbligatoria=True):
    k = valore_env('TMDB_API_KEY')
    if k:
        return k
    stampa('Serve una chiave TMDB gratuita: crea un account su themoviedb.org,')
    stampa('poi Impostazioni > API > Richiedi una chiave (uso personale).')
    k = input('Incolla qui la chiave API (o il token di lettura): ').strip()
    if not k:
        if obbligatoria:
            sys.exit('Senza chiave TMDB non posso scaricare locandine e trame.')
        return None
    env = QUI / '.env'
    righe = [r for r in (env.read_text(encoding='utf-8').splitlines() if env.exists() else [])
             if not r.startswith('TMDB_API_KEY')]
    env.write_text('\n'.join(righe + [f'TMDB_API_KEY={k}']) + '\n', encoding='utf-8')
    stampa(f'Chiave salvata in {env}', 'verde')
    return k


def interattivo():
    stampa('AmorecoFlix - preparazione del disco', 'ciano')
    stampa('Indica la cartella AmorecoFlix sul disco (puoi trascinarla qui), es. E:\\AmorecoFlix')
    p = input('Cartella: ').strip().strip('"').strip("'")
    radice = trova_radice(p)
    tmdb = Tmdb(chiedi_chiave())
    tutto(radice, tmdb, False)
    input('\nFinito. Premi Invio per chiudere.')


def tutto(radice, tmdb, forza):
    stampa('\n== Metadati (titoli, trame, episodi) ==', 'ciano')
    cmd_metadati(radice, tmdb, forza=forza)
    stampa('\n== Copertine ==', 'ciano')
    cmd_copertine(radice, tmdb, forza)
    stampa('\n== Miniature degli episodi ==', 'ciano')
    cmd_miniature(radice, forza)


def main():
    if len(sys.argv) == 1:
        try:
            return interattivo()
        except KeyboardInterrupt:
            return
    ap = argparse.ArgumentParser(description='Prepara il disco per AmorecoFlix (versione italiana).')
    sub = ap.add_subparsers(dest='cmd', required=True)
    for nome, aiuto in (('tutto', 'metadati + copertine + miniature'), ('metadati', 'titoli, trame ed episodi da TMDB'),
                        ('copertine', 'locandine di serie, stagioni, saghe e film'), ('miniature', 'un fotogramma per episodio (ffmpeg)'),
                        ('sottotitoli', 'sposta i sottotitoli nella cartella subs/'), ('controlla', 'cerca file danneggiati o non compatibili')):
        s = sub.add_parser(nome, help=aiuto)
        s.add_argument('cartella', help='cartella AmorecoFlix sul disco, o il disco stesso')
        if nome in ('tutto', 'metadati', 'copertine', 'miniature'):
            s.add_argument('--forza', action='store_true', help='rifai anche quello che esiste gia\'')
        if nome == 'metadati':
            s.add_argument('--solo', help='elabora solo i titoli che contengono questo testo')
        if nome == 'sottotitoli':
            s.add_argument('--applica', action='store_true', help='sposta davvero (senza: solo simulazione)')
    sub.add_parser('chiave', help='salva la chiave TMDB nel file .env')
    a = ap.parse_args()
    if a.cmd == 'chiave':
        os.environ.pop('TMDB_API_KEY', None)
        env = QUI / '.env'
        if env.exists():
            env.write_text(''.join(r for r in env.read_text(encoding='utf-8').splitlines(True)
                                   if not r.startswith('TMDB_API_KEY')), encoding='utf-8')
        chiedi_chiave()
        return
    radice = trova_radice(a.cartella)
    if a.cmd == 'miniature':
        return cmd_miniature(radice, a.forza)
    if a.cmd == 'sottotitoli':
        return cmd_sottotitoli(radice, a.applica)
    if a.cmd == 'controlla':
        return cmd_controlla(radice)
    tmdb = Tmdb(chiedi_chiave())
    if a.cmd == 'metadati':
        cmd_metadati(radice, tmdb, a.solo, a.forza)
    elif a.cmd == 'copertine':
        cmd_copertine(radice, tmdb, a.forza)
    else:
        tutto(radice, tmdb, a.forza)


if __name__ == '__main__':
    main()
