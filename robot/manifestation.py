"""Robot des vidéos « hypnose » en français (@manifestyourjais), qui remplacent les manifestations à intro (choix d'Etienne, 26/12/2026).

À chaque créneau de meditations/reglages.json, il prend le texte suivant de manifestation/hypnoses.json et fabrique une vidéo d'une dizaine de secondes
qui tourne en boucle, sans intro : une photo toutes les 0,133 s en bande sur le papier du site, la phrase dessous, noirdejais.com au-dessus,
la voix clonée (Qwen3-TTS, extrait chiffré meditations/voix.enc) et la musique dès la première image.
Etienne poste à la main : la vidéo va sur la branche « videos », et une notification ouvre docs/poster.html pour l'enregistrer et copier la légende.

python robot/manifestation.py --verifier   : dit seulement s'il y a un créneau à faire
python robot/manifestation.py --essai N     : fabrique la vidéo du texte N dans /tmp/manifestation.mp4, sans rien envoyer
"""
import json, os, random, re, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

sys.path.insert(0, str(Path(__file__).parent))

RACINE = Path(__file__).resolve().parent.parent
M, MF = RACINE / 'meditations', RACINE / 'manifestation'
PHOTOS = RACINE / 'images/photos'
STUDIO = Path(os.environ.get('STUDIO', RACINE / 'studio'))          # seulement pour ses musiques
VOIX = os.environ.get('VOIX', '/tmp/voix.wav')
CACHE = Path(os.environ.get('CACHE_MANIF', Path.home() / '.cache/manifestation'))
TMP = Path('/tmp/manif')
PARIS = ZoneInfo('Europe/Paris')
FENETRE = timedelta(hours=3)
SUJET = os.environ.get('NTFY_TOPIC', '').strip()
SONS = ('.mp3', '.m4a', '.aac', '.wav', '.ogg', '.oga', '.opus', '.flac')
# photos à texte, à magazine, à marque, à célébrité ou en montage que CLIP laisse passer (vues le 25 et le 26/12)
A_ECARTER = {'14bd86a91b57.jpg', '240badbb47f4.jpg', '2413cc8d7597.jpg', '288bd1b24b4d.jpg', '32cf195d0ead.jpg',
             '4522a006f12e.jpg', '5b1642b98f90.jpg', '69e86389ab7e.jpg', '6d427c2a77e5.jpg', '7a78ece4d2e8.jpg',
             '8dcc9eb9b9f8.jpg', 'IMG_2159.jpeg', 'IMG_2164.jpeg', 'IMG_2202.jpeg', 'b4f732ba0af1.jpg',
             'ba4fc5ff8de2.jpg', 'd1b6e843ebe4.jpg', 'd3fd272f240c.jpg', 'ed6dd6e2f3f0.jpg', 'f0b837aebab5.jpg'}
RECENTES = 2            # les photos des 2 dernières vidéos sont mises de côté (alternance)
PAGE = 'https://r655rkz7bt-stack.github.io/carrousels/poster.html?v='

lire = lambda f, defaut: json.loads(f.read_text(encoding='utf-8')) if f.exists() else defaut
reg, etat = lire(M / 'reglages.json', {}), lire(M / 'etat.json', {})
etat.setdefault('suivant', 0); etat.setdefault('faites', []); etat.setdefault('essais', {})
etat.setdefault('hypnose_suivant', 0); etat.setdefault('photos_recentes', [])
ecrire_etat = lambda: (M / 'etat.json').write_text(json.dumps(etat, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


# ---------- la banque de textes ----------
FUTUR = re.compile(r"\b(\w+(erai|eras|era|erons|erez|eront))\b|\bje ne\b|\bn['’]|\bne\b.*\bpas\b|\bimagine", re.I)

def defauts(v):
    """Les problèmes d'un texte de la banque (liste vide = bon). Même règles que l'onglet Banque de la page."""
    d, L = [], v.get('phrases') or []
    if not v.get('titre'): d.append('titre manquant')
    if not 2 <= len(L) <= 12: d.append('2 à 12 phrases')
    if any(not 1 <= len(l) <= 48 for l in L): d.append('une phrase a plus de 48 caractères')
    if len(v.get('photos') or []) != len(L): d.append('photos : une description par phrase')
    if not v.get('legende'): d.append('legende manquante')
    return d

def signer(v):
    """La légende porte le tigre (plan des Irréalistes, 23/12)."""
    return {**v, 'legende': v['legende'].replace(' #', " C'est décidé 🐅 #", 1)}

def du_jour(t, compte):
    """Le texte écrit pour ce créneau précis (manifestation/dates.json), s'il est bon. La banque reprend ensuite où elle en était."""
    v = lire(MF / 'dates.json', {}).get(f'{t:%F %H:%M}') if compte == 'meditation' else None
    return v if v and not defauts(v) else None

def banque(): return lire(MF / 'hypnoses.json', {'videos': []})['videos']


# ---------- CLIP : le sens des photos ----------
CLIP = 'https://huggingface.co/Xenova/clip-vit-base-patch32/resolve/main/'

def clip():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    CACHE.mkdir(parents=True, exist_ok=True)
    for f in ('onnx/text_model_quantized.onnx', 'onnx/vision_model_quantized.onnx', 'tokenizer.json'):
        p = CACHE / Path(f).name
        if not p.exists(): urllib.request.urlretrieve(CLIP + f, p)
    return Tokenizer.from_file(str(CACHE / 'tokenizer.json')), ort.InferenceSession(str(CACHE / 'text_model_quantized.onnx')), ort.InferenceSession(str(CACHE / 'vision_model_quantized.onnx'))

MOY, ECA = np.array([.48145466, .4578275, .40821073]), np.array([.26862954, .26130258, .27577711])

def ouvrir(f):
    return ImageOps.exif_transpose(Image.open(f)).convert('RGB')

def empreintes(vs):
    """CLIP + couleur Lab de chaque photo, gardées en cache (seules les nouvelles photos sont calculées)."""
    fs = sorted(f.name for f in PHOTOS.iterdir() if f.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'))
    c = CACHE / 'photos.npz'
    vieux = dict(np.load(c, allow_pickle=True)['d'].item()) if c.exists() else {}
    neufs = [f for f in fs if f not in vieux]
    for i in range(0, len(neufs), 16):
        ims = [ouvrir(PHOTOS / f) for f in neufs[i:i + 16]]
        X = []
        for im in ims:
            w, h = im.size; r = 224 / min(w, h); im2 = im.resize((round(w * r), round(h * r)), Image.BICUBIC); w, h = im2.size
            a = (np.asarray(im2.crop(((w - 224) // 2, (h - 224) // 2, (w - 224) // 2 + 224, (h - 224) // 2 + 224)), dtype=np.float32) / 255 - MOY) / ECA
            X.append(a.transpose(2, 0, 1).astype(np.float32))
        E = vs.run(['image_embeds'], {'pixel_values': np.stack(X)})[0]
        for f, e, im in zip(neufs[i:i + 16], E, ims):
            vieux[f] = (e / np.linalg.norm(e), np.asarray(im.resize((32, 32)).convert('LAB'), dtype=np.float32).reshape(-1, 3).mean(0))
    if neufs: np.savez(c, d=np.array(vieux, dtype=object))
    return fs, np.stack([vieux[f][0] for f in fs]), np.stack([vieux[f][1] for f in fs])

def textes(tok, ts, phrases):
    ids = [e.ids[:77] for e in tok.encode_batch(phrases)]
    feed = {'input_ids': np.array([i + [49407] * (77 - len(i)) for i in ids], dtype=np.int64)}
    if 'attention_mask' in [x.name for x in ts.get_inputs()]:
        feed['attention_mask'] = np.array([[1] * len(i) + [0] * (77 - len(i)) for i in ids], dtype=np.int64)
    t = ts.run(['text_embeds'], feed)[0]
    return t / np.linalg.norm(t, axis=1, keepdims=True)

PAS, TOUR = 4, 24         # une photo toutes les 4 images (0,133 s, mesuré sur la vidéo modèle), 24 photos par tour

def choisir_photos(v, hasard=random):
    """24 photos par phrase, proches de son sens, une femme en priorité. Rangées sombre → clair → sombre contre les flashs ; le tour s'ouvre sur une femme."""
    tok, ts, vs = clip()
    fs, E, LAB = empreintes(vs)
    F = textes(tok, ts, ['a photo of a stylish woman, her face visible', 'a photo of an object, a place or a building', 'a photo with words and captions written on it', 'a screenshot with text'])
    femme = E @ (F[0] - F[1])
    interdit = set(np.argsort(-(E @ F[2:].T).max(1))[:len(fs) // 6].tolist()) | {i for i, f in enumerate(fs) if f in A_ECARTER or f in set(etat['photos_recentes'])}
    tours, vus = [], set()
    for mot, sens in zip(v['photos'], textes(tok, ts, v['photos'])):
        s = E @ sens; s = (s - s.mean()) / s.std() + (.7 if 'woman' in mot else .15) * (femme - femme.mean()) / femme.std() + np.array([hasard.random() * .4 for _ in fs])
        pris = []
        for i in map(int, np.argsort(-s)):
            if len(pris) == TOUR: break
            if i not in interdit and i not in vus and all(E[i] @ E[j] < .9 for j in pris): pris.append(i)
        vus |= set(pris)
        ouvre = max([i for i in pris if 100 < LAB[i][0] < 200] or pris, key=lambda i: femme[i])
        o = sorted(pris, key=lambda i: LAB[i][0]); o = o[::2] + o[1::2][::-1]; k = o.index(ouvre)
        tours.append([fs[i] for i in o[k:] + o[:k]])
    return tours


# ---------- la voix ----------
def voix(phrases):
    """Les phrases dites par la voix clonée (Qwen3-TTS 0.6B, timbre seul). Renvoie [(chemin wav, durée)]."""
    import soundfile as sf, torch
    from qwen_tts import Qwen3TTSModel
    m = Qwen3TTSModel.from_pretrained('Qwen/Qwen3-TTS-12Hz-0.6B-Base', device_map='cpu', dtype=torch.float32)
    x, sr = sf.read(VOIX, dtype='float32')
    p = m.create_voice_clone_prompt(ref_audio=(x, sr), x_vector_only_mode=True)
    out = []
    for k, t in enumerate(phrases):
        prises = []
        for graine in GRAINES:
            torch.manual_seed(graine)
            w, s = m.generate_voice_clone(text=t, language='French', voice_clone_prompt=p)
            prises.append((w[0], s, chute(w[0], s)))
        md = np.median([len(y) / s for y, s, _ in prises])
        y, s, _ = min([x for x in prises if .8 * md <= len(x[0]) / x[1] <= 1.25 * md] or prises, key=lambda x: x[2])
        f = TMP / f'voix{k:02d}.wav'; sf.write(f, y, s); out.append((f, len(y) / s))
    return out

GRAINES = (7, 1, 2, 3, 4, 5)     # 6 prises par phrase, on garde celle qui finit le plus bas (choix B du 22/12)

def chute(y, sr):
    """Note des 0,35 dernières secondes parlées / note moyenne de la phrase : plus c'est bas, plus la phrase descend à la fin."""
    import librosa
    f0, voise, _ = librosa.pyin(y, fmin=60, fmax=300, sr=sr, frame_length=1024, hop_length=256)
    i = np.nonzero(voise)[0]
    if len(i) < 4: return 9
    return float(np.median(f0[i[-max(1, int(.35 * sr / 256)):]]) / np.median(f0[i]))

def serrer(f):
    """La phrase du début sans blanc avant ni après, et ses pauses ramenées à 0,4 s : elle doit aller vite. Renvoie sa durée."""
    import soundfile as sf
    x, sr = sf.read(f); h = int(.02 * sr)
    e = np.array([np.sqrt((x[i:i + h] ** 2).mean()) for i in range(0, len(x) - h, h)])
    p = np.flatnonzero(e > e.max() * .04); garde = [k for k in (p[0] - 2, p[0] - 1) if k >= 0]
    for a, b in zip(p, p[1:]): garde += range(a, b) if b - a <= 20 else [*range(a, a + 11), *range(b - 10, b)]
    garde += range(p[-1], min(p[-1] + 8, len(e)))
    y = np.concatenate([x[k * h:k * h + h] for k in garde]); n = int(.05 * sr); y[-n:] *= np.linspace(1, 0, n)
    sf.write(f, y, sr); return len(y) / sr


def choisir_musique(dossier, derniere, hasard=random):
    """Une musique du dossier musiques/ du studio, jamais la même que la dernière (s'il y en a au moins deux)."""
    noms = sorted(f.name for f in dossier.glob('*') if f.suffix.lower() in SONS) if dossier.is_dir() else []
    if not noms: raise RuntimeError('aucune musique dans le dossier musiques/ du studio')
    return hasard.choice([n for n in noms if n != derniere] or noms)


# ---------- le film ----------
L, H, BANDE = 1080, 1920, 810          # la bande de photos (4:3) est au milieu, le papier autour

def eclairs(lum):
    """Le pire nombre d'éclairs en une seconde : paires de changements opposés de luminance relative d'au moins 0,1 (WCAG 2.3.1, 3 au plus)."""
    s = [(i, d > 0) for i, d in enumerate(np.diff(lum)) if abs(d) >= .1]
    opposes = [b[0] for a, b in zip(s, s[1:]) if a[1] != b[1]]
    return max([sum(u <= o < u + 30 / PAS for o in opposes) for u in opposes] or [0]) / 2

def recadrer(nom):
    a = ouvrir(PHOTOS / nom); r = max(L / a.width, BANDE / a.height); a = a.resize((round(a.width * r) + 1, round(a.height * r) + 1), Image.LANCZOS)
    x, y = (a.width - L) // 2, int((a.height - BANDE) * .32)              # un peu au-dessus du milieu : les visages
    return a.crop((x, y, x + L, y + BANDE))

def fonds(phrases):
    """Le papier avec l'adresse du site (choix du 26/12 : légère, du début à la fin) et la phrase sous les photos."""
    police = lambda t: ImageFont.truetype(str(RACINE / 'robot/police.ttf'), t)
    papier = ImageOps.fit(ouvrir(RACINE / 'robot/fond.jpg'), (L, H), Image.LANCZOS)
    d = ImageDraw.Draw(papier); d.text((L / 2, 490), 'noirdejais.com', fill='#1d1a16', font=police(36), anchor='mm', stroke_width=.7)
    out = []
    for p in phrases:
        f, mots, coupes = police(69), p.split(), [p]
        if f.getlength(p) > 700: coupes = min(([' '.join(mots[:k]), ' '.join(mots[k:])] for k in range(1, len(mots))), key=lambda c: max(map(f.getlength, c)))   # deux lignes égales
        im = papier.copy(); ImageDraw.Draw(im).multiline_text((L / 2, (H + BANDE) / 2 + 138), '\n'.join(coupes), fill='#1d1a16', font=f, anchor='mm', align='center', spacing=18, stroke_width=1.2)
        out.append(im)
    return out

def fabriquer(v, sortie, musique):
    TMP.mkdir(parents=True, exist_ok=True)
    sons = [(f, serrer(f)) for f, _ in voix(v['phrases'])]
    pas = [round((d + .55) * 30 / PAS) for _, d in sons]                   # photos par phrase : la voix, puis un souffle
    for _ in range(8):
        tours = choisir_photos(v); suite = [(j, t[q % len(t)]) for j, t in enumerate(tours) for q in range(pas[j])]
        images = {n: recadrer(n) for n in {n for _, n in suite}}
        lum = {n: (np.asarray(im.resize((40, 30)).convert('L')).mean() / 255) ** 2.2 for n, im in images.items()}
        pire = eclairs([lum[n] for _, n in suite * 2])                     # deux tours : la boucle compte aussi
        if pire <= 3: break
    else: raise RuntimeError(f'photos trop contrastées : {pire} éclairs par seconde')
    fond, fin = fonds(v['phrases']), len(suite) * PAS / 30
    args = ['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{L}x{H}', '-r', '30', '-i', '-']
    filtres, t = [], .05
    for k, (f, _) in enumerate(sons):
        args += ['-i', str(f)]; ms = int(t * 1000); t += pas[k] * PAS / 30
        filtres.append(f'[{k + 1}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={ms}|{ms}[a{k}]')
    n = len(sons); args += ['-i', str(musique)]
    filtres.append(f'[{n + 1}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=20:{20 + fin:.3f},asetpts=PTS-STARTPTS,volume=.16[a{n}]')     # sans fondu : la vidéo tourne en boucle
    filtres.append(''.join(f'[a{k}]' for k in range(n + 1)) + f'amix=inputs={n + 1}:normalize=0,apad,atrim=0:{fin:.3f},volume=1.6,alimiter=limit=.85[son]')
    args += ['-filter_complex', ';'.join(filtres), '-map', '0:v', '-map', '[son]', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20',
             '-c:a', 'aac', '-b:a', '192k', '-ar', '48000', '-movflags', '+faststart', str(sortie)]
    ff = subprocess.Popen(args, stdin=subprocess.PIPE)
    for j, nom in suite:
        im = fond[j].copy(); im.paste(images[nom], (0, (H - BANDE) // 2)); ff.stdin.write(im.tobytes() * PAS)
    ff.stdin.close()
    if ff.wait(): raise RuntimeError('ffmpeg a échoué')
    return sortie, sorted(images), fin

def deposer(mp4, nom, v):
    """La vidéo et sa légende sur la branche « videos », qui n'a qu'un seul commit et garde les 10 dernières : le dépôt ne grossit pas."""
    env = {**os.environ, 'GIT_INDEX_FILE': str(TMP / 'index')}; (TMP / 'index').unlink(missing_ok=True)
    git = lambda *a, **k: subprocess.run(['git', *a], cwd=RACINE, env=env, check=True, capture_output=True, text=True, **k).stdout.strip()
    if git('ls-remote', 'origin', 'refs/heads/videos'): git('fetch', '-q', '--depth=1', 'origin', 'videos'); git('read-tree', 'FETCH_HEAD')
    fiche = TMP / 'fiche.json'; fiche.write_text(json.dumps({'titre': v['titre'], 'legende': v['legende']}, ensure_ascii=False), encoding='utf-8')
    for f, ext in ((mp4, 'mp4'), (fiche, 'json')): git('update-index', '--add', '--cacheinfo', f'100644,{git("hash-object", "-w", str(f))},{nom}.{ext}')
    for f in sorted(git('ls-files').split('\n'))[:-20]: git('update-index', '--force-remove', f)
    git('push', '-q', '-f', 'origin', git('commit-tree', git('write-tree'), '-m', 'Vidéos à poster') + ':refs/heads/videos')


# ---------- le créneau et l'envoi ----------
def demande(maintenant):
    """« Générer maintenant » (onglet Banque) : le moment de la demande et le n° du texte, si elle n'est pas encore faite."""
    d = lire(M / 'maintenant.json', {})
    if not d.get('le'): return None, None
    t = datetime.fromisoformat(d['le'].replace('Z', '+00:00')).astimezone(PARIS)
    if not (t - timedelta(minutes=5) <= maintenant < t + FENETRE) or t.isoformat() in {f['creneau'] for f in etat['faites']}: return None, None
    return t, d.get('texte')

def creneau(maintenant):
    """(moment, compte, clé) de la vidéo à faire maintenant, ou None. Les comptes des carrousels ont aussi la leur chaque jour (22/12)."""
    d = demande(maintenant)[0]
    if d: return d, 'meditation', d.isoformat()
    if reg.get('pause'): return None
    faits = {f['creneau'] for f in etat['faites']}
    for hm, compte in sorted([(h, 'meditation') for h in reg.get('heures', [])] + [(h, c) for c, h in reg.get('carrousels', {}).items()]):
        h, m = map(int, hm.split(':'))
        t = maintenant.replace(hour=h, minute=m, second=0, microsecond=0)
        cle = t.isoformat() + ('' if compte == 'meditation' else '|' + compte)
        if t - timedelta(minutes=60) <= maintenant < t + FENETRE and cle not in faits: return t, compte, cle   # commencée 1 h avant : la vidéo met ~35 min (6 prises de voix)
    return None

NOMS = {'meditation': 'compte des méditations', 'carrousels': 'compte @noirjais', 'c2': 'compte Carrousels 2', 'c3': 'compte Carrousels 3'}

def prochain():
    """Le prochain texte bon de la banque (les textes qui ne respectent pas les règles sont sautés)."""
    vs = banque()
    faits = {f['hypnose'] - 1 for f in etat['faites'] if f.get('hypnose') and f.get('statut') != 'erreur'}   # un texte déjà fait avec « Générer maintenant » ne repasse pas
    while etat['hypnose_suivant'] < len(vs) and (defauts(vs[etat['hypnose_suivant']]) or etat['hypnose_suivant'] in faits): etat['hypnose_suivant'] += 1
    return (etat['hypnose_suivant'], vs[etat['hypnose_suivant']]) if etat['hypnose_suivant'] < len(vs) else (None, None)

def tour():
    import tiktok
    c = creneau(datetime.now(PARIS))
    if not c: print('Pas de vidéo à faire maintenant.'); return
    t, compte, k = c
    d, n = demande(datetime.now(PARIS))
    vs = banque()
    if d and isinstance(n, int) and 0 <= n < len(vs) and not defauts(vs[n]): v = vs[n]
    elif not d and du_jour(t, compte): n, v = -1, du_jour(t, compte)          # n = -1 : pas un texte de la banque
    else: n, v = prochain()
    if v is None:
        etat['faites'].append({'creneau': k, 'compte': compte, 'statut': 'reserve_vide'}); ecrire_etat()
        tiktok.prevenir(SUJET, 'Manifestation : banque vide', 'Tous les textes de la banque sont faits. Colle de nouveaux textes dans l’onglet Banque.', compte=compte); return
    v = signer(v)
    try:
        derniere = next((f['musique'] for f in reversed(etat['faites']) if f.get('musique')), None)
        musique = choisir_musique(STUDIO / 'musiques', derniere)
        mp4, photos, _ = fabriquer(v, Path('/tmp/manifestation.mp4'), STUDIO / 'musiques' / musique)
        nom = f'{t:%Y-%m-%d-%Hh%M}'; deposer(mp4, nom, v)
    except Exception as e:
        etat['essais'][k] = etat['essais'].get(k, 0) + 1
        if etat['essais'][k] >= 3:
            etat['faites'].append({'creneau': k, 'compte': compte, 'titre': v['titre'], 'statut': 'erreur', 'erreur': str(e)[:300]})
            tiktok.prevenir(SUJET, 'Manifestation ratée', f'« {v["titre"]} » : {e}'[:500], compte=compte)
        ecrire_etat(); raise
    etat['faites'].append({'creneau': k, 'compte': compte, 'hypnose': n + 1, 'titre': v['titre'], 'legende': v['legende'], 'musique': musique, 'fichier': nom, 'statut': 'pret'})
    if n == etat['hypnose_suivant']: etat['hypnose_suivant'] += 1
    etat['essais'].pop(k, None)
    etat['photos_recentes'] = (etat['photos_recentes'] + photos)[-RECENTES * 4 * TOUR:]
    ecrire_etat()
    if t > datetime.now(PARIS): time.sleep((t - datetime.now(PARIS)).total_seconds())      # prête en avance : la notification attend l'heure du créneau
    tiktok.prevenir(SUJET, 'Manifestation à poster', f'« {v["titre"]} » est prête. Touche pour enregistrer la vidéo et copier la légende. Dans TikTok, coche « contenu généré par IA ».', PAGE + nom, compte=compte)


if __name__ == '__main__':
    if '--verifier' in sys.argv:
        a_faire = bool(creneau(datetime.now(PARIS)))
        print('À faire.' if a_faire else 'Rien à faire.'); sys.exit(0 if a_faire else 1)
    elif '--essai' in sys.argv:
        v = banque()[int(sys.argv[sys.argv.index('--essai') + 1])]
        print(defauts(v) or 'texte bon')
        v = signer(v)
        mus = STUDIO / 'musiques' / choisir_musique(STUDIO / 'musiques', None)
        print(fabriquer(v, Path('/tmp/manifestation.mp4'), mus)[1:], mus.name)
    else: tour()
