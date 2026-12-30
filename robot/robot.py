"""Robot des carrousels : prépare, publie sur Instagram, envoie en brouillon sur TikTok, relève les chiffres. Aucun appel à une IA."""
import hashlib, json, os, random, re, shutil, subprocess, sys, time, traceback
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import tiktok, vues

RACINE = Path(__file__).resolve().parent.parent
os.chdir(RACINE)
PARIS = ZoneInfo('Europe/Paris')
DEPOT = os.environ.get('GITHUB_REPOSITORY', 'local/local')
DEPOT_URL = os.environ.get('DEPOT_URL') or f"https://x-access-token:{os.environ.get('GITHUB_TOKEN', '')}@github.com/{DEPOT}.git"
IMAGES_URL = os.environ.get('IMAGES_URL') or f'https://raw.githubusercontent.com/{DEPOT}/publication'
VERSION = 'v26.0'
# COMPTE vide : le compte principal (Instagram + TikTok). « c2 », « c3 » : comptes TikTok en plus, avec leurs propres carrousels.
COMPTE = os.environ.get('COMPTE', '').strip()
SECRET_TK = tiktok.SECRETS[COMPTE or 'carrousels']
DONNEES = f'donnees-{COMPTE}' if COMPTE else 'donnees'
JETON = '' if COMPTE else os.environ.get('INSTAGRAM_TOKEN', '').strip()
# Deux sortes de clés : « IG… » (Instagram login, 60 jours) et « EAA… » (Unified login, nouvelles apps Meta)
ANCIENNE = JETON.startswith('IG')
API = os.environ.get('INSTAGRAM_API') or ('https://graph.instagram.com' if ANCIENNE else 'https://graph.facebook.com')
RENDUS = RACINE / 'rendus'
JALONS = (24, 72, 168)                      # heures après publication
EXT = ('.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif')
JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']
DEFAUT = {'pause': False, 'validation': True, 'par_jour': 3, 'debut': '09:00', 'fin': '22:00', 'heures': [],
          'photos_par_carrousel': 5, 'mise_en_page': 'encadre', 'styles': [], 'themes_coupes': [],
          'legendes': ['{phrase}'], 'hashtags': [], 'frein': True, 'compte': '', 'annotes': []}

def maintenant():
    force = os.environ.get('MAINTENANT')
    return datetime.fromisoformat(force).astimezone(PARIS) if force else datetime.now(PARIS)

def lire(chemin, defaut):
    try: return json.loads(Path(chemin).read_text('utf-8'))
    except FileNotFoundError: return defaut

def ecrire(chemin, valeur):
    Path(chemin).write_text(json.dumps(valeur, ensure_ascii=False, indent=1) + '\n', 'utf-8')

def date(texte): return datetime.fromisoformat(texte)

def git(*args, dossier=RACINE, ok=False):
    r = subprocess.run(['git', *args], cwd=dossier, capture_output=True, text=True)
    if r.returncode and not ok:
        raise RuntimeError(f'git {args[0]} : ' + r.stderr.replace(os.environ.get('GITHUB_TOKEN') or '\0', '***')[-300:])
    return r

# ---------- Dépôt ----------

def enregistrer(message):
    """Envoie donnees/ sur main. La page n'écrit jamais dans ce dossier, donc pas de conflit."""
    Path(DONNEES).mkdir(exist_ok=True)
    ecrire(f'{DONNEES}/posts.json', posts); ecrire(f'{DONNEES}/etat.json', etat)
    git('add', DONNEES)
    if not git('diff', '--cached', '--quiet', ok=True).returncode: return
    git('commit', '-qm', message)
    for essai in range(5):
        git('pull', '-q', '--rebase', 'origin', 'main', ok=True)
        if not git('push', '-q', 'origin', 'HEAD:main', ok=True).returncode: return
        time.sleep(2 + essai * 3)
    raise RuntimeError("Impossible d'enregistrer les données sur GitHub.")

def a_moi(nom):
    """Les comptes partagent la branche publication : chacun ne touche qu'à ses propres carrousels."""
    return nom.startswith(COMPTE + '-') if COMPTE else bool(re.match(r'\d{6}-', nom))

def recuperer_rendus():
    shutil.rmtree(RENDUS, ignore_errors=True); RENDUS.mkdir()
    git('init', '-q', dossier=RENDUS)
    if not git('fetch', '-q', '--depth', '1', DEPOT_URL, 'publication', dossier=RENDUS, ok=True).returncode:
        git('checkout', '-q', 'FETCH_HEAD', dossier=RENDUS)
    shutil.rmtree(RENDUS / '.git')

def envoyer_rendus():
    """Branche publication : un seul commit remplacé à chaque fois, pour que le dépôt ne gonfle pas."""
    git('init', '-q', dossier=RENDUS); git('add', '-A', dossier=RENDUS)
    git('-c', 'user.name=robot', '-c', 'user.email=robot@users.noreply.github.com', 'commit', '-qm', 'Images à publier', '--allow-empty', dossier=RENDUS)
    git('push', '-qf', DEPOT_URL, 'HEAD:publication', dossier=RENDUS)
    shutil.rmtree(RENDUS / '.git')

def copier_signatures():
    """Fichiers de vérification TikTok (dossier tiktok/ de main) posés à la racine de la branche publication,
    pour que TikTok accepte d'y prendre les images. Renvoie vrai si quelque chose a changé."""
    change, voulus = False, {f.name: f.read_bytes() for f in (RACINE / 'tiktok').glob('*.txt')} if (RACINE / 'tiktok').is_dir() else {}
    for f in RENDUS.glob('*.txt'):
        if f.name not in voulus: f.unlink(); change = True
    for nom, octets in voulus.items():
        if not (RENDUS / nom).exists() or (RENDUS / nom).read_bytes() != octets: (RENDUS / nom).write_bytes(octets); change = True
    return change

def lister_images():
    noms = git('-c', 'core.quotepath=off', 'ls-tree', '-r', '-z', '--name-only', 'HEAD', 'images/').stdout.split('\0')
    noms = [n for n in noms if n.lower().endswith(EXT)]
    tigres = [n for n in noms if n.startswith('images/tigres/')]
    photos = {}
    for n in noms:
        if n.startswith('images/photos/'):
            reste = n[len('images/photos/'):]
            photos.setdefault(reste.split('/')[0] if '/' in reste else 'mélange', []).append(n)
    return tigres, photos

def extraire(nom, vers):
    r = subprocess.run(['git', 'cat-file', 'blob', f'HEAD:{nom}'], cwd=RACINE, capture_output=True)
    octets = r.stdout
    if r.returncode:                        # secours : lecture directe du fichier public
        try: octets = urllib.request.urlopen(f'https://raw.githubusercontent.com/{DEPOT}/main/{urllib.parse.quote(nom)}', timeout=60).read()
        except OSError: raise RuntimeError(f'Image impossible à récupérer : {nom}') from None
    Path(vers).write_bytes(octets)
    return vers

def lire_phrases():
    groupe, sortie = 'Sans groupe', []
    for ligne in Path('phrases.txt').read_text('utf-8').splitlines():
        ligne = ligne.strip()
        if ligne.startswith('#'): groupe = ligne.lstrip('# ').strip() or groupe
        elif ligne: sortie.append((ligne, groupe))
    return sortie

# ---------- Préparation ----------

def rythme(): return max(1, reg['par_jour'] // 2) if etat.get('frein') and reg['frein'] else max(0, reg['par_jour'])

def creneaux(jour):
    """Heures du jour, réparties entre début et fin avec un léger décalage, toujours le même pour une date."""
    def a(hm):
        h, m = map(int, hm.split(':')); return jour.replace(hour=h, minute=m, second=0, microsecond=0)
    if reg['heures'] and not (etat.get('frein') and reg['frein']): return sorted(a(h) for h in reg['heures'])
    n, debut, fin = min(20, rythme()), a(reg['debut']), a(reg['fin'])
    if fin <= debut: fin += timedelta(days=1)          # « 00:00 » veut dire minuit le soir même, pas avant le début
    pas = (fin - debut) / max(1, n); hasard = random.Random(jour.strftime('%F'))
    return [(debut + pas * (i + .5 + hasard.uniform(-.25, .25))).replace(second=0, microsecond=0) for i in range(n)]

def moins_vus(liste, compte, n, hasard=random):
    """Les éléments les moins utilisés d'abord, au hasard entre ex aequo."""
    return sorted(liste, key=lambda x: (compte.get(x, 0), hasard.random()))[:n]

def choisir(tigres, photos, phrases):
    compte = {}
    for p in posts + AUTRES:             # les autres comptes comptent aussi : chaque compte a ses propres carrousels
        if p['etat'] in ('attente', 'envoi', 'publie'):
            for x in [p['tigre'], p['phrase'], *p['photos']]: compte[x] = compte.get(x, 0) + 1
    tigre = moins_vus(tigres, compte, 1)[0]
    phrase = moins_vus([p for p, _ in phrases], compte, 1)[0]
    n, retenues = reg['photos_par_carrousel'], []
    themes = {t: moins_vus(l, compte, n) for t, l in photos.items()}
    # Un thème différent par photo tant que c'est possible, en commençant par les images les moins vues
    while len(retenues) < n and any(themes.values()):
        for t in sorted([t for t in themes if themes[t]], key=lambda t: (compte.get(themes[t][0], 0), random.random())):
            if len(retenues) < n: retenues.append((themes[t].pop(0), t))
    random.shuffle(retenues)
    return tigre, phrase, retenues, compte.get(phrase, 0)

def creer(jour, n, quand, tigres, photos, phrases, avant=None):
    """avant : un carrousel déjà fait à retraiter. Mêmes tigre, phrase et photos ; autres couleurs, cadrage et grain."""
    import rendu
    tigre, phrase, retenues, deja = (avant['tigre'], avant['phrase'], list(zip(avant['photos'], avant['themes'])), 0) if avant else choisir(tigres, photos, phrases)
    ident = f"{COMPTE + '-' if COMPTE else ''}{jour:%y%m%d}-{n + 1:02d}-{random.randrange(16**4):04x}"
    tmp = RACINE / 'rendus' / '_tmp'; tmp.mkdir(exist_ok=True)
    try:
        chemins = []
        for i, nom in enumerate([tigre] + [p for p, _ in retenues]):
            chemins.append(str(extraire(nom, tmp / f'{i}{Path(nom).suffix}')))
            try: rendu.Image.open(chemins[-1]).convert('RGB')
            except Exception: ignorees.add(nom); raise RuntimeError(f'Image illisible, à supprimer : {nom}')
        encadre = avant['mise_en_page'] == 'encadre' if avant else {'encadre': True, 'plein': False}.get(reg['mise_en_page'], random.random() < .5)
        styles = [s for s in reg['styles'] if s in rendu.STYLES] or rendu.STYLES
        if avant: styles = [s for s in rendu.STYLES if s not in avant['styles']] or [s for s in rendu.STYLES if s not in avant['styles'][:1]]
        tires, vignette = rendu.creer_carrousel(chemins[0], phrase, chemins[1:], str(RENDUS / ident), encadre, styles, n % 2)
        (RENDUS / 'vignettes').mkdir(exist_ok=True); vignette.save(RENDUS / 'vignettes' / f'{ident}.jpg', quality=78)
        mesures = rendu.mesurer(chemins[0])
    finally: shutil.rmtree(tmp, ignore_errors=True)
    modele = random.choice(reg['legendes'] or ['{phrase}'])
    legende = (modele.replace('{phrase}', phrase) + '\n\n' + ' '.join(reg['hashtags'][:5])).strip()
    posts.append({'id': ident, 'jour': f'{jour:%F}', 'n': n, 'creneau': quand.isoformat(), 'etat': 'attente',
                  'phrase': phrase, 'groupe': avant['groupe'] if avant else dict(phrases)[phrase], **({'refait_de': avant['id']} if avant else {}), 'mots': len(phrase.split()), 'phrase_deja_vue': deja,
                  'tigre': tigre, 'photos': [p for p, _ in retenues], 'themes': [t for _, t in retenues],
                  'styles': tires, 'mise_en_page': 'encadre' if encadre else 'plein', 'mesures': mesures,
                  'modele_legende': modele, 'legende': legende, 'images': len(retenues) + 2})   # couverture + photos + signature

def annote_suivant():
    """Le prochain carrousel « photo annotée » de ce compte (robot/annotes.json) pas encore parti. Un périmé, jamais envoyé, repasse."""
    faits = {p.get('annote') for p in posts if p['etat'] not in ('perime', 'annule')}
    return next((a for a in lire('robot/annotes.json', []) if a['compte'] == COMPTE and a['id'] not in faits), None)

def creer_annote(jour, n, quand, a):
    """Images déjà dessinées, dans annotes/<id>/ : elles sont seulement copiées."""
    ident = f"{COMPTE + '-' if COMPTE else ''}{jour:%y%m%d}-{n + 1:02d}-{random.randrange(16**4):04x}"
    (RENDUS / ident).mkdir(); (RENDUS / 'vignettes').mkdir(exist_ok=True)
    for f in [*range(1, a['images'] + 1), 'bande']: extraire(f"annotes/{a['id']}/{f}.jpg", RENDUS / ident / f'{f}.jpg')
    extraire(f"annotes/{a['id']}/vignette.jpg", RENDUS / 'vignettes' / f'{ident}.jpg')
    posts.append({'id': ident, 'annote': a['id'], 'jour': f'{jour:%F}', 'n': n, 'creneau': quand.isoformat(), 'etat': 'attente',
                  'phrase': a['phrase'], 'groupe': 'Photo annotée', 'mots': len(a['phrase'].split()), 'phrase_deja_vue': 0,
                  'tigre': '', 'photos': a['photos'], 'themes': ['mélange'] * len(a['photos']), 'styles': [], 'mise_en_page': 'annote',
                  'mesures': a['mesures'], 'modele_legende': 'annote', 'legende': a['legende'], 'images': a['images']})

def preparer(t):
    """Garde aujourd'hui et demain remplis. Renvoie vrai si des images ont changé."""
    change = False
    for p in posts:
        if p['etat'] == 'attente' and decisions.get(p['id']) == 'non': p['etat'] = 'refuse'
        if p['etat'] == 'attente' and t - date(p['creneau']) > timedelta(hours=24): p['etat'] = 'perime'
    tigres, photos = lister_images()
    etat['stock'] = {'tigres': len(tigres), 'photos': {k: len(v) for k, v in sorted(photos.items())}}
    photos = {k: v for k, v in photos.items() if k not in reg['themes_coupes']}
    phrases, n = lire_phrases(), reg['photos_par_carrousel']
    vues = {p['phrase'] for p in posts if p['etat'] in ('attente', 'envoi', 'publie')}
    etat['phrases_neuves'] = sum(p not in vues for p, _ in phrases)
    if not tigres: messages.append('Ajoute des tigres dans l’onglet Images.')
    if sum(map(len, photos.values())) < n: messages.append(f'Il faut au moins {n} photos dans l’onglet Images.')
    if not phrases: messages.append('La réserve de phrases est vide.')
    elif etat['phrases_neuves'] < 15: messages.append(f"Plus que {etat['phrases_neuves']} phrases jamais utilisées. Pense à en ajouter.")
    # « Retraiter » demandé depuis la page : une nouvelle version, à poster tout de suite
    faits = etat.setdefault('retraites', [])
    for i in lire('retraiter.json', {}).get('ids', []):
        avant = next((p for p in posts if p['id'] == i), None)
        if i in faits or not avant: continue
        faits.append(i); del faits[:-50]          # noté avant d'essayer : une image illisible ne bloque pas le robot en boucle
        try: creer(t, -1, t, [], {}, phrases, avant); change = True
        except RuntimeError as e: messages.append(f"« {avant['phrase']} » n’a pas pu être retraité : {e}")
    crees = 0
    for decalage in (0, 1):
        jour = (t + timedelta(days=decalage)).replace(hour=12, minute=0, second=0, microsecond=0)
        heures = creneaux(jour)
        for p in posts:
            if p['jour'] != f'{jour:%F}' or p['etat'] != 'attente' or p.get('refait_de'): continue
            if p['n'] >= len(heures): p['etat'] = 'annule'
            elif date(p['creneau']) > t and heures[p['n']] > t: p['creneau'] = heures[p['n']].isoformat()
        pris = {p['n'] for p in posts if p['jour'] == f'{jour:%F}' and p['etat'] in ('attente', 'envoi', 'publie', 'erreur', 'perime')}
        if reg['pause'] or not tigres or not phrases: continue
        for i, quand in enumerate(heures):
            if i in pris or quand < t + timedelta(minutes=5) or crees >= 12: continue
            if i in reg['annotes']:
                a = annote_suivant()
                if a:
                    try: creer_annote(jour, i, quand, a); crees += 1; change = True
                    except RuntimeError as e: messages.append(str(e))
                if a or COMPTE == 'c3': continue          # c3 ne reçoit que des photos annotées
            for _ in range(4):
                dispo = {k: [x for x in v if x not in ignorees] for k, v in photos.items()}
                restants = [x for x in tigres if x not in ignorees]
                if not restants or sum(map(len, dispo.values())) < n: break
                try: creer(jour, i, quand, restants, dispo, phrases); crees += 1; change = True; break
                except RuntimeError as e: messages.append(str(e))
    # une dernière image modifiée passe aussi dans les carrousels déjà prêts
    for p in posts:
        if p['etat'] == 'attente' and not p.get('annote') and (RENDUS / p['id'] / 'bande.jpg').exists():
            import rendu
            if rendu.poser_fin(str(RENDUS / p['id']), p['images'], p['n'] % 2): change = True
    # Ménage : on ne garde les images que tant qu'elles servent encore
    garder = {p['id'] for p in posts if p['etat'] in ('attente', 'envoi', 'erreur') or (p['etat'] == 'publie' and t - date(p['publie_le']) < timedelta(hours=24))}
    for d in RENDUS.iterdir():
        if d.is_dir() and a_moi(d.name) and d.name not in garder: shutil.rmtree(d); change = True
    connus = {p['id'] for p in posts if p['etat'] not in ('annule', 'refuse', 'perime')}
    for v in (RENDUS / 'vignettes').glob('*.jpg') if (RENDUS / 'vignettes').exists() else []:
        if a_moi(v.stem) and v.stem not in connus: v.unlink(); change = True
    return change

# ---------- Instagram ----------

class ErreurInstagram(RuntimeError): pass

def instagram(methode, chemin, **params):
    params['access_token'] = JETON
    corps, url = urllib.parse.urlencode(params), f'{API}/{chemin}'
    req = urllib.request.Request(url if methode == 'POST' else f'{url}?{corps}', data=corps.encode() if methode == 'POST' else None, method=methode)
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        try: d = json.load(e).get('error', {}); texte = d.get('error_user_msg') or d.get('message') or str(e)
        except ValueError: texte = str(e)
        raise ErreurInstagram(texte.replace(JETON, '***')[:300]) from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErreurInstagram(f'Instagram ne répond pas ({type(e).__name__}).') from None

def attendre(conteneur):
    for _ in range(40):
        s = instagram('GET', f'{VERSION}/{conteneur}', fields='status_code').get('status_code')
        if s == 'FINISHED': return
        if s in ('ERROR', 'EXPIRED'): raise ErreurInstagram('Instagram a refusé une image.')
        time.sleep(float(os.environ.get('PAUSE', 3)))
    raise ErreurInstagram('Instagram met trop de temps à traiter les images.')

def publier(t, ig, tk):
    for p in posts:          # une publication interrompue n'est jamais relancée seule, pour ne pas poster deux fois
        if p['etat'] == 'envoi': p.update(etat='erreur', erreur='Publication interrompue. Vérifie sur Instagram si elle est passée.')
    if reg['pause']: return
    # « Poster maintenant » passe avant tout, même hors créneau et même avec la validation activée
    prets = sorted([p for p in posts if p['etat'] == 'attente' and (decisions.get(p['id']) == 'maintenant' or date(p['creneau']) <= t
                    and (not reg['validation'] or decisions.get(p['id']) == 'ok'))], key=lambda p: (decisions.get(p['id']) != 'maintenant', p['creneau']))
    for p in prets[:1]:            # un seul par passage, pour espacer les publications
        if tk and not p.get('tiktok'): envoyer_tiktok(t, p)
        if not ig:                 # TikTok seul : le carrousel est fini une fois parti en brouillon
            tt = p.get('tiktok') or {}
            if tt.get('statut') == 'erreur': p.update(etat='erreur', erreur=f"TikTok : {tt.get('erreur')}")
            elif tt: p.update(etat='publie', publie_le=t.isoformat(), heure=t.hour, jour_semaine=JOURS[t.weekday()], stats={}); p.pop('erreur', None)
            else: continue
            enregistrer(f"Envoyé à TikTok : {p['phrase']}"); continue
        try:
            moi = etat['compte']['id']
            enfants = []
            for i in range(1, p['images'] + 1):
                c = instagram('POST', f'{VERSION}/{moi}/media', image_url=f"{IMAGES_URL}/{p['id']}/{i}.jpg", is_carousel_item='true')['id']
                enfants.append(c)
            for c in enfants: attendre(c)
            c = instagram('POST', f'{VERSION}/{moi}/media', media_type='CAROUSEL', children=','.join(enfants), caption=p['legende'])['id']
            attendre(c)
        except (ErreurInstagram, KeyError) as e:
            p['essais'] = p.get('essais', 0) + 1; p['erreur'] = str(e)
            if p['essais'] >= 3: p['etat'] = 'erreur'
            messages.append(f"« {p['phrase']} » pas encore publié : {e}")
            continue
        p['etat'] = 'envoi'; enregistrer('Publication en cours')
        try: p['instagram'] = instagram('POST', f'{VERSION}/{moi}/media_publish', creation_id=c)['id']
        except ErreurInstagram as e:
            p.update(etat='erreur', erreur=f'{e} Vérifie sur Instagram si elle est passée.'); messages.append(p['erreur']); continue
        p.update(etat='publie', publie_le=t.isoformat(), heure=t.hour, jour_semaine=JOURS[t.weekday()], stats={}); p.pop('erreur', None)
        try: p['lien'] = instagram('GET', f"{VERSION}/{p['instagram']}", fields='permalink').get('permalink')
        except ErreurInstagram: pass
        enregistrer(f"Publié : {p['phrase']}")

def relever(t):
    """Chiffres à 24 h, 3 jours et 7 jours, plus une valeur du moment pendant la première semaine."""
    noms = {'views': 'vues', 'reach': 'portee', 'likes': 'likes', 'comments': 'commentaires', 'saved': 'enregistrements',
            'shares': 'partages', 'follows': 'abonnes', 'profile_visits': 'visites'}
    for p in posts:
        if p['etat'] != 'publie' or not p.get('instagram'): continue
        age = (t - date(p['publie_le'])).total_seconds() / 3600
        du = [str(j) for j in JALONS if age >= j and str(j) not in p['stats'] and age < j + 48]
        vieux = t - date(p['stats']['maj']) > timedelta(hours=6) if p['stats'].get('maj') else age >= 1
        if not du and not (age < 180 and vieux): continue
        valeurs = None
        for metriques in (list(noms), ['views', 'reach', 'likes', 'comments', 'saved', 'shares'], ['reach', 'likes', 'comments', 'saved']):
            try:
                r = instagram('GET', f"{VERSION}/{p['instagram']}/insights", metric=','.join(metriques))
                valeurs = {noms[m['name']]: m['values'][0]['value'] if m.get('values') else m.get('total_value', {}).get('value', 0) for m in r['data'] if m['name'] in noms}
                break
            except ErreurInstagram as e: raison = str(e)
        if valeurs is None: messages.append(f'Chiffres indisponibles : {raison}'); continue
        for j in du: p['stats'][j] = valeurs
        p['stats']['dernier'] = valeurs; p['stats']['maj'] = t.isoformat()

def surveiller():
    """Si les vues s'effondrent, on publie deux fois moins et on prévient."""
    v = [p['stats']['24'].get('vues', 0) for p in sorted(posts, key=lambda p: p.get('publie_le', '')) if p['etat'] == 'publie' and '24' in p.get('stats', {})]
    if len(v) < 28: etat['frein'] = False; return
    recent, avant = sum(v[-8:]) / 8, sum(v[-28:-8]) / 20
    etat['frein'] = recent < avant * (.6 if etat.get('frein') else .35)
    if etat['frein']: messages.append('Les vues ont fortement baissé' + (' : rythme divisé par deux.' if reg['frein'] else '.') + ' Vérifie le statut du compte.')

def connecter(t):
    if not JETON:
        etat['compte'] = None
        if not tiktok.CLE_APP: messages.append('Instagram n’est pas encore connecté : les carrousels sont préparés, mais pas publiés.')
        return False
    empreinte = hashlib.sha256(JETON.encode()).hexdigest()[:10]
    j = etat.get('jeton') or {}
    if j.get('empreinte') != empreinte: j = {'empreinte': empreinte, 'maj': t.isoformat(), 'expire': (t + timedelta(days=59)).isoformat() if ANCIENNE else None}
    etat['jeton'] = j
    try:
        if ANCIENNE: m = instagram('GET', f'{VERSION}/me', fields='user_id,username,followers_count')
        else:                               # ici /me est un utilisateur technique : on lit les comptes qui lui sont confiés
            comptes = instagram('GET', f'{VERSION}/me/assigned_instagram_accounts', fields='id,username').get('data', [])
            voulu = reg['compte'].lstrip('@').lower()
            comptes = [c for c in comptes if not voulu or c.get('username', '').lower() == voulu]
            if not comptes: messages.append('La clé marche, mais aucun compte Instagram n’y est associé. Refais la clé en cochant ton compte Instagram.'); return False
            if len(comptes) > 1: messages.append('La clé donne accès à plusieurs comptes (' + ', '.join('@' + c.get('username', c['id']) for c in comptes) + ') : écris le bon dans « compte », dans reglages.json. Rien n’est publié en attendant.'); return False
            m = {**comptes[0], **instagram('GET', f"{VERSION}/{comptes[0]['id']}", fields='username,followers_count')}
    except ErreurInstagram as e:
        if not tiktok.CLE_APP: messages.append(f'Connexion Instagram refusée : {e}')   # avec TikTok, Instagram est en réserve : pas d'alerte
        return False
    etat['compte'] = {'id': str(m.get('user_id') or m['id']), 'nom': m.get('username')}
    if 'followers_count' in m: etat.setdefault('abonnes', {})[f'{t:%F}'] = m['followers_count']
    if not ANCIENNE: return True            # pas de renouvellement pour ces clés
    if t - date(j['maj']) > timedelta(days=25): renouveler(t)
    reste = (date(etat['jeton']['expire']) - t).days
    if reste < 15: messages.append(f'La clé Instagram expire dans {reste} jours : refais-en une et remplace INSTAGRAM_TOKEN.')
    return True

def renouveler(t):
    try: r = instagram('GET', 'refresh_access_token', grant_type='ig_refresh_token')
    except ErreurInstagram: return
    neuf = r['access_token']; print(f'::add-mask::{neuf}')
    if neuf != JETON:
        if not os.environ.get('JETON_GITHUB'): return
        s = subprocess.run(['gh', 'secret', 'set', 'INSTAGRAM_TOKEN', '-R', DEPOT], input=neuf, text=True, capture_output=True, env={**os.environ, 'GH_TOKEN': os.environ['JETON_GITHUB']})
        if s.returncode: messages.append('La clé Instagram n’a pas pu être renouvelée automatiquement.'); return
    etat['jeton'] = {'empreinte': hashlib.sha256(neuf.encode()).hexdigest()[:10], 'maj': t.isoformat(), 'expire': (t + timedelta(seconds=r.get('expires_in', 5000000))).isoformat()}

# ---------- TikTok ----------

CLES_TIKTOK, ABONNES_TIKTOK = {}, []
SUJET = os.environ.get('NTFY_TOPIC', '').strip()

def connecter_tiktok(t):
    """Vérifie la clé TikTok, la renouvelle si elle expire bientôt, et range la nouvelle. Renvoie vrai si on peut envoyer."""
    if not tiktok.CLE_APP: etat.pop('tiktok', None); return False
    tk = etat.setdefault('tiktok', {})
    tk.update(cle_app=tiktok.CLE_APP, prefixe=IMAGES_URL + '/')
    cles = tiktok.charger(SECRET_TK)
    if not cles.get('renouv'):
        tk.pop('nom', None); messages.append('TikTok n’est pas encore connecté : touche le bouton Connecter dans Comptes.'); return False
    if not tiktok.SECRET_APP: messages.append('Il manque le secret TIKTOK_CLIENT_SECRET dans le dépôt.'); return False
    try:
        if cles.get('acces_fin', 0) < time.time() + 20 * 60:
            cles = tiktok.renouveler(cles)
            # L'ancienne clé de renouvellement ne marche plus : la nouvelle doit être rangée, sinon il faudra se reconnecter.
            if not tiktok.ranger(cles, DEPOT, os.environ.get('JETON_GITHUB'), SECRET_TK):
                messages.append('La clé TikTok n’a pas pu être rangée : donne le droit Secrets (Read and write) à JETON_GITHUB, puis reconnecte TikTok.')
        autres = {r: tiktok.compte_carrousels(s) for r, s in tiktok.SECRETS.items() if s != SECRET_TK}
        if cles.get('open_id') and cles['open_id'] == autres['meditation']: raise tiktok.ErreurTikTok('c’est le compte des méditations, pas celui des carrousels')
        if cles.get('open_id') and cles['open_id'] in autres.values(): raise tiktok.ErreurTikTok('ce compte sert déjà à d’autres carrousels')
        tk['nom'], abonnes = tiktok.profil(cles['acces'], abonnes=True)
        if abonnes is not None: ABONNES_TIKTOK.append(abonnes)
    except tiktok.ErreurTikTok as e:
        if tk.pop('nom', None):     # le compte marchait au passage d'avant : on prévient une seule fois, sur le téléphone
            tiktok.prevenir(SUJET, 'Compte débranché', f'TikTok refuse la clé ({e}). Plus rien ne part sur ce compte : reconnecte-le dans Comptes.', None, COMPTE or 'carrousels')
        messages.append(f'Connexion TikTok refusée : {e}. Reconnecte TikTok dans Comptes.'); return False
    CLES_TIKTOK.update(cles)
    reste = (cles.get('renouv_fin', 0) - time.time()) / 86400
    if reste < 15: messages.append(f'La connexion TikTok expire dans {max(0, int(reste))} jours : reconnecte TikTok dans Comptes.')
    return True

def envoyer_tiktok(t, p):
    images = [f"{IMAGES_URL}/{p['id']}/{i}.jpg" for i in range(1, p['images'] + 1)]
    try: pid = tiktok.envoyer_brouillon(CLES_TIKTOK['acces'], p['phrase'], p['legende'], images)
    except tiktok.ErreurTikTok as e:
        p['tiktok_essais'] = p.get('tiktok_essais', 0) + 1
        if 'url_ownership_unverified' in str(e): e = 'TikTok refuse l’adresse des images : la vérification de l’adresse n’est pas encore faite (voir Réglages).'
        messages.append(f"« {p['phrase']} » pas encore envoyé à TikTok : {e}")
        if p['tiktok_essais'] >= 3: p['tiktok'] = {'statut': 'erreur', 'erreur': str(e), 'le': t.isoformat()}
        return
    p['tiktok'] = {'id': pid, 'statut': 'envoi', 'le': t.isoformat()}; p.pop('tiktok_essais', None)

def suivre_tiktok(t):
    """TikTok télécharge les images puis prévient dans la boîte de réception. On note où en est chaque envoi."""
    noms = {'PROCESSING_DOWNLOAD': 'envoi', 'SEND_TO_USER_INBOX': 'brouillon', 'PUBLISH_COMPLETE': 'publie', 'FAILED': 'erreur'}
    for p in posts:
        tt = p.get('tiktok') or {}
        attente = tt.get('statut') in ('envoi', 'brouillon') or tt.get('statut') == 'publie' and not tt.get('posts')
        if not attente or t - date(tt['le']) > timedelta(days=7): continue
        try: s, raison, ids = tiktok.statut(CLES_TIKTOK['acces'], tt['id'])
        except tiktok.ErreurTikTok as e:
            # parti sur un autre compte (mélange du 19/12) : cette clé ne le verra jamais, on arrête de le suivre sans bloquer les autres
            if 'not_authorized' in str(e): tt.update(statut='erreur', erreur='parti sur un autre compte TikTok, suivi impossible'); continue
            messages.append(f'Suivi TikTok impossible : {e}'); return
        avant, tt['statut'] = tt['statut'], noms.get(s, tt['statut'])
        if ids: tt['posts'] = ids
        if tt['statut'] == 'publie' and avant != 'publie': tt['publie_le'] = t.isoformat()
        if tt['statut'] == 'brouillon' and avant == 'envoi':
            tiktok.prevenir(SUJET, 'Carrousel à poster', f"« {p['phrase']} » t’attend dans la boîte TikTok de {tiktok.MARQUES[COMPTE or 'carrousels'][1]} : choisis un son et publie.", 'https://www.tiktok.com/', COMPTE or 'carrousels')
        if s == 'FAILED':
            tt['erreur'] = raison or 'raison inconnue'; messages.append(f"TikTok n’a pas pu prendre « {p['phrase']} » : {tt['erreur']}")

def relever_tiktok(t):
    """Chiffres TikTok à 24 h, 3 jours et 7 jours, comme pour Instagram, une fois le post publié et passé la modération."""
    dus = {}
    for p in posts:
        tt = p.get('tiktok') or {}
        if not tt.get('posts') or p.get('instagram'): continue      # shortcut: Instagram et TikTok branchés ensemble partageraient p['stats'] ; Instagram passe d'abord
        p.setdefault('stats', {})
        age = (t - date(tt.get('publie_le') or p['publie_le'])).total_seconds() / 3600
        du = [str(j) for j in JALONS if age >= j and str(j) not in p['stats'] and age < j + 48]
        vieux = t - date(p['stats']['maj']) > timedelta(hours=6) if p['stats'].get('maj') else age >= 1
        if du or (age < 180 and vieux): dus[p['id']] = (p, du)
    if not dus: return
    try: v = tiktok.chiffres(CLES_TIKTOK['acces'], [i for p, _ in dus.values() for i in p['tiktok']['posts']])
    except tiktok.ErreurTikTok as e:
        messages.append('Chiffres TikTok indisponibles' + (' : reconnecte TikTok dans Comptes pour donner ce droit.' if 'scope' in str(e) else f' : {e}')); return
    for p, du in dus.values():
        trouves = [v[i] for i in p['tiktok']['posts'] if i in v]
        if not trouves: continue
        valeurs = {k: sum(x[k] for x in trouves) for k in trouves[0]}       # un brouillon peut donner plusieurs posts
        for j in du: p['stats'][j] = valeurs
        p['stats']['dernier'] = valeurs; p['stats']['maj'] = t.isoformat()

def compter_vues(t):
    """Vues du jour des deux comptes, pour le widget iPhone. Un compte en panne n'empêche pas l'autre."""
    f, jour = f'{DONNEES}/vues.json', f'{t:%F}'
    v = lire(f, {})
    try:
        ids = [i for p in posts for i in (p.get('tiktok') or {}).get('posts') or []]
        vues.ajouter(v.setdefault('noirjais', {}), jour, {i: x['vues'] for i, x in tiktok.chiffres(CLES_TIKTOK['acces'], ids).items()}, ABONNES_TIKTOK[-1] if ABONNES_TIKTOK else None)
    except tiktok.ErreurTikTok as e: messages.append(f'Vues de @noirjais indisponibles : {e}')
    s = tiktok.SECRETS['meditation']; cles = tiktok.charger(s)
    if cles.get('renouv') and tiktok.SECRET_APP:
        try:
            if cles.get('acces_fin', 0) < time.time() + 20 * 60:
                cles = tiktok.renouveler(cles)
                if not tiktok.ranger(cles, DEPOT, os.environ.get('JETON_GITHUB'), s): messages.append('La clé de @manifestyourjais n’a pas pu être rangée : reconnecte ce compte.')
            vues.ajouter(v.setdefault('manifestyourjais', {}), jour, tiktok.toutes_les_vues(cles['acces']), tiktok.profil(cles['acces'], abonnes=True)[1])
        except tiktok.ErreurTikTok as e: messages.append(f'Vues de @manifestyourjais indisponibles : {e}. Reconnecte ce compte dans Comptes.')
    v['maj'] = t.isoformat(); ecrire(f, v)

# ---------- Tour complet ----------

t = maintenant()
git('config', 'user.name', 'robot'); git('config', 'user.email', 'robot@users.noreply.github.com')
messages, ignorees = [], set()
posts, etat = lire(f'{DONNEES}/posts.json', []), lire(f'{DONNEES}/etat.json', {})
AUTRES = [p for f in Path().glob('donnees*/posts.json') if f.parent.name != DONNEES for p in lire(f, [])]
# un compte en plus reprend les réglages du principal, sauf ce que son fichier change (le rythme, par exemple)
try: reg = {**DEFAUT, **lire('reglages.json', {}), **(lire(f'reglages-{COMPTE}.json', {}) if COMPTE else {})}; decisions = lire('decisions.json', {})
except ValueError as e: sys.exit(f'Réglages illisibles : {e}')

if COMPTE and not tiktok.charger(SECRET_TK).get('renouv'): sys.exit(f'{COMPTE} : pas encore connecté, rien à faire.')

def tour():
    tk = connecter_tiktok(t)
    ig = connecter(t)
    surveiller()
    recuperer_rendus()
    signatures = copier_signatures()
    if COMPTE and not tk: reg['pause'] = True          # pas connecté : rien à préparer, sinon tout partirait d'un coup à la connexion
    if preparer(t) | signatures: envoyer_rendus(); time.sleep(float(os.environ.get('PAUSE', 5)))
    etat['messages'], etat['tour'] = list(dict.fromkeys(messages)), t.isoformat()
    enregistrer('Carrousels préparés')
    if ig or tk: publier(t, ig, tk)
    if ig: relever(t)
    if tk:
        suivre_tiktok(t); relever_tiktok(t)
        if not ig and ABONNES_TIKTOK: etat.setdefault('abonnes', {})[f'{t:%F}'] = ABONNES_TIKTOK[0]
        if not COMPTE: compter_vues(t)

code = 0
try: tour()
except Exception as e:
    traceback.print_exc(); messages.append(f'Le robot a eu un problème : {e}'); code = 1
etat['messages'], etat['tour'] = list(dict.fromkeys(messages)), t.isoformat()
enregistrer('Données à jour')
print('\n'.join(etat['messages']) or 'Tout va bien.')
sys.exit(code)
