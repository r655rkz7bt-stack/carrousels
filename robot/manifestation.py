"""Robot des vidéos « manifestation » (@manifestyourjais), qui remplace les méditations du studio micro (choix d'Etienne, 22/12/2026).

À chaque créneau de meditations/reglages.json, il prend le texte suivant de manifestation/banque.json et fabrique le film validé :
« Paris ? Sois réaliste. » barré au-dessus de la pile de photos, puis « Arrête d'être réaliste. » → mur de 24 photos et champ « souhait » → rebond → une photo par phrase, qui se pose en pile. Claquement de doigts
quand le mur s'ouvre, la voix clonée (Qwen3-TTS, extrait chiffré meditations/voix.enc), puis la musique en fondu au cœur de la méditation.
La première photo de la méditation porte le souhait ; elle monte pendant que le mur s'efface. À la fin, après « C'est décidé. », la carte revient et la voix dit « À demain soir. ».
Les photos sont choisies par leur sens (CLIP), rangées par couleur, et celles des dernières vidéos sont écartées pour alterner.

python robot/manifestation.py --verifier   : dit seulement s'il y a un créneau à faire
python robot/manifestation.py --essai N     : fabrique la vidéo du texte N dans /tmp/manifestation.mp4, sans rien envoyer
"""
import json, os, random, re, subprocess, sys, threading, time, urllib.request
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).parent))

RACINE = Path(__file__).resolve().parent.parent
M, MF = RACINE / 'meditations', RACINE / 'manifestation'
PHOTOS = RACINE / 'images/photos'
STUDIO = Path(os.environ.get('STUDIO', RACINE / 'studio'))          # seulement pour ses musiques
VOIX = os.environ.get('VOIX', '/tmp/voix.wav')
DEBUT = os.environ.get('DEBUT', '/tmp/debut.wav')          # « Arrête d'être réaliste. », la même à chaque vidéo (meditations/debut.enc)
CACHE = Path(os.environ.get('CACHE_MANIF', Path.home() / '.cache/manifestation'))
TMP = Path('/tmp/manif')
PARIS = ZoneInfo('Europe/Paris')
FENETRE = timedelta(hours=3)
SUJET = os.environ.get('NTFY_TOPIC', '').strip()
SONS = ('.mp3', '.m4a', '.aac', '.wav', '.ogg', '.oga', '.opus', '.flac')
# photos à texte ou à magazines que CLIP laisse passer (vues le 25/12)
A_TEXTE = {'2413cc8d7597.jpg', '69e86389ab7e.jpg', 'b4f732ba0af1.jpg', 'IMG_2164.jpeg', '7a78ece4d2e8.jpg'}
RECENTES = 8            # les photos des 8 dernières vidéos sont mises de côté (alternance)

lire = lambda f, defaut: json.loads(f.read_text(encoding='utf-8')) if f.exists() else defaut
reg, etat = lire(M / 'reglages.json', {}), lire(M / 'etat.json', {})
etat.setdefault('suivant', 0); etat.setdefault('faites', []); etat.setdefault('essais', {})
etat.setdefault('banque_suivant', 0); etat.setdefault('photos_recentes', [])
ecrire_etat = lambda: (M / 'etat.json').write_text(json.dumps(etat, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


# ---------- la banque de textes ----------
FUTUR = re.compile(r"\b(\w+(erai|eras|era|erons|erez|eront))\b|\bje ne\b|\bn['’]|\bne\b.*\bpas\b|\bimagine", re.I)

def defauts(v):
    """Les problèmes d'un texte de la banque (liste vide = bon). Même règles que l'onglet Banque de la page."""
    d = []
    if not 1 <= len(v.get('souhait', '')) <= 34: d.append('souhait : 1 à 34 caractères')
    if not v.get('manifester'): d.append('manifester manquant')
    L = v.get('lignes') or []
    if not 6 <= len(L) <= 14: d.append('6 à 14 lignes')
    if any(len(l.split()) > 16 for l in L): d.append('une ligne a plus de 16 mots')
    im = v.get('images') or {}
    if len(im.get('lignes') or []) != len(L): d.append('images.lignes : une description par ligne')
    if not im.get('souhait'): d.append('images.souhait manquant')
    if not v.get('legende'): d.append('legende manquante')
    return d

def signer(v):
    """Chaque vidéo finit par « C'est décidé. » et sa légende porte le tigre (plan des Irréalistes, 23/12)."""
    im = v['images']
    return {**v, 'lignes': v['lignes'] + ["C'est décidé."], 'images': {**im, 'lignes': im['lignes'] + im['souhait'][:1]},
            'legende': v['legende'].replace(' #', " C'est décidé 🐅 #", 1)}

def du_jour(t, compte):
    """Le texte écrit pour ce créneau précis (manifestation/dates.json), s'il est bon. La banque reprend ensuite où elle en était."""
    v = lire(MF / 'dates.json', {}).get(f'{t:%F %H:%M}') if compte == 'meditation' else None
    return v if v and not defauts(v) else None

def banque(): return lire(MF / 'banque.json', {'videos': []})['videos']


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

def choisir_photos(v, hasard=random):
    """7 photos pour la pile, 17 pour le mur, une pour le souhait puis une par phrase. Par le sens du texte, autour d'une couleur, sans les photos récentes."""
    tok, ts, vs = clip()
    fs, E, LAB = empreintes(vs)
    ecrit = set(np.argsort(-(E @ textes(tok, ts, ['a photo with words and captions written on it', 'a screenshot with text']).T).max(1))[:len(fs) // 8].tolist())
    Z = E @ textes(tok, ts, ['a photo with big text, words or a caption written on it', 'a photo of a person or a place']).T * 100
    ecrit |= set(np.nonzero(np.exp(Z[:, 0]) / np.exp(Z).sum(1) > .9)[0].tolist())       # « woke up sexy… » passait au travers (22/12)
    ecrit |= {fs.index(f) for f in A_TEXTE if f in fs}
    recentes = {fs.index(f) for f in etat['photos_recentes'] if f in fs}
    interdit = ecrit | recentes
    rel = (E @ textes(tok, ts, v['images']['souhait']).T).max(1)
    # la couleur du souhait : celle des 12 photos qui lui ressemblent le plus (comme la « boussole » du site)
    cible = LAB[[i for i in np.argsort(-rel) if i not in ecrit][:12]].mean(0)
    dist = np.linalg.norm((LAB - cible) * [.6, 1, 1], axis=1)
    sc = (rel - rel.mean()) / rel.std() - .8 * (dist - dist.mean()) / dist.std()
    pris = []
    def libre(i, avec): return all(E[i] @ E[j] < .93 for j in avec)       # pas deux fois la même photo (doublons)
    cand = [int(i) for i in np.argsort(-sc) if int(i) not in interdit][:60]
    hasard.shuffle(cand[:40]); cand = sorted(cand[:40], key=lambda i: -sc[i] + hasard.random() * .6) + cand[40:]   # un peu de hasard parmi les meilleures
    for i in cand:
        if len(pris) == 31: break                                              # 17 pour le mur, même si la pile en prend 7
        if libre(i, pris): pris.append(i)
    teinte = lambda i: (np.arctan2(LAB[i][2] - 128, LAB[i][1] - 128) + np.pi * .25) % (2 * np.pi)
    # le début : des photos claires du souhait, une femme en priorité (choix 3B du 25/12) ; la meilleure est la toute première image
    F = textes(tok, ts, ['a photo of a stylish woman, her face visible', 'an elegant confident woman', 'a photo of a woman', 'a photo of an object, a place or a building'])
    femme, Y = (E @ F[:2].T).max(1), E @ F[2:].T * 100
    sp, pile = (rel - rel.mean()) / rel.std() + (femme - femme.mean()) / femme.std(), []
    # une vraie femme (pas un verre ou un magazine), et presque sûrement pas de texte sur la photo
    sp -= 9 * (Y[:, 0] < Y[:, 1]) + 9 * (Z[:, 0] > Z[:, 1] + 1)
    for i in map(int, np.argsort(-sp)):
        if len(pile) == 7: break
        if i not in interdit and LAB[i][0] > 95 and all(E[i] @ E[j] < .88 for j in pile): pile.append(i)
    mur = sorted([i for i in pris if i not in pile and libre(i, pile)][:17], key=teinte)      # le mur fait le tour du champ en dégradé
    cartes = [pile[0]]                                                                 # la photo du souhait
    T = textes(tok, ts, v['images']['lignes'])
    for k in range(len(v['lignes'])):
        s = E @ T[k]
        # toujours la photo la plus proche de la phrase, même si la pile ou le mur l'ont montrée (choix B du 22/12)
        cartes.append(next(int(i) for i in np.argsort(-s) if int(i) not in interdit and int(i) not in cartes and libre(int(i), cartes)))
    choix = v['images'].get('choix', [])                        # photos choisies à la main, si elles existent encore
    return [fs[i] for i in pile], [fs[i] for i in mur], [fs[cartes[0]]] + [choix[k] if k < len(choix) and choix[k] in fs else fs[i] for k, i in enumerate(cartes[1:])]

def recadrer(noms, dossier):
    dossier.mkdir(parents=True, exist_ok=True); [f.unlink() for f in dossier.glob('*.jpg')]; out = []
    for k, n in enumerate(noms):
        im = ouvrir(PHOTOS / n); w, h = im.size; r = 5 / 6
        im = im.crop(((w - int(h * r)) // 2, 0, (w - int(h * r)) // 2 + int(h * r), h)) if w / h > r else im.crop((0, (h - int(w / r)) // 2, w, (h - int(w / r)) // 2 + int(w / r)))
        p = dossier / f'{k:02d}.jpg'; im.resize((800, 960), Image.LANCZOS).save(p, quality=88); out.append(p)
    return out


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
def ouverture(d1, d2):
    """Le début : la voix dit « Paris ? Sois réaliste. » (d1 s), puis « Arrête d'être réaliste. » (d2 s), et le mur s'ouvre."""
    reponse = .15 + d1 + .25
    return {'trait': reponse - .45, 'reponse': reponse, 'mur': round((reponse + d2 + .45) * 30) / 30}

def calendrier(durees_voix, A1):
    """Quand chaque son commence. durees_voix = [« Pose-toi. », « Tu le manifestes… », ligne 1, ligne 2…] ; le mur s'ouvre à A1."""
    i1, i2, *L = durees_voix
    t = {'claquement': A1 - .15 - .178, 'i1': A1 + .25}                         # claquement avancé de 0,15 s (choix du 22/12) ; pic du son à 0,178 s
    t['i2'] = max(A1 + 1.7, t['i1'] + i1 + .15)
    d0 = A1 + 92 / 30 + .75                                                    # la photo du souhait monte 0,75 s après la fin du mur (92 images, comme dans film.html)
    c = max(d0 + 2, t['i2'] + i2 - .2)                                         # le souhait se lit 2 s au moins, et la voix finit sa phrase
    lignes, durees = [], [c - d0]
    for d in L:
        dl = max(4.2, d + .5 + 1.1)                                            # chaque phrase reste au moins 4,2 s (vitesse « calme »)
        lignes.append(c + .5); durees.append(dl); c += dl
    return t, lignes, durees, d0 + 8 / 30, d0 + .5, lignes[-1] + L[-1] + .5     # … musique, carte de la fin

def filmer(cfg, fin, dossier):
    from playwright.sync_api import sync_playwright
    dossier.mkdir(parents=True, exist_ok=True)
    pages = ThreadingHTTPServer(('127.0.0.1', 0), partial(SimpleHTTPRequestHandler, directory=str(RACINE)))
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            nav = p.chromium.launch(executable_path=os.environ.get('CHROME') or None)
            page = nav.new_page(viewport={'width': 390, 'height': 693}, device_scale_factor=1080 / 390)
            page.add_init_script('window.CFG=' + json.dumps(cfg, ensure_ascii=False))
            page.goto(f'http://127.0.0.1:{pages.server_port}/manifestation/film.html'); page.wait_for_load_state('networkidle')
            page.evaluate('document.fonts.ready')
            # toutes les photos décodées avant la 1re image (sinon les premières images sortent avec des trous blancs)
            page.evaluate("Promise.all([...document.querySelectorAll('.ph')].map(d=>{const i=new Image();i.src=getComputedStyle(d).backgroundImage.slice(5,-2);return i.decode().catch(()=>0)}))")
            page.evaluate('frame(0)'); page.wait_for_timeout(500)
            for f in range(int(fin * 30)):
                page.evaluate(f'frame({f / 30})')
                page.screenshot(path=str(dossier / f'{f:05d}.jpg'), type='jpeg', quality=90)
            nav.close()
    finally:
        pages.shutdown()

def fabriquer(v, sortie, musique):
    TMP.mkdir(parents=True, exist_ok=True)
    pile, mur, cartes = choisir_photos(v)
    chemins = recadrer(pile + mur + cartes, MF / '_photos')       # servies avec la page (dossier ignoré par git)
    accroche = lire(MF / 'accroches.json', {}).get(v['souhait'], '')       # sans accroche, le début dit seulement « Sois réaliste. »
    sons = voix(['Pose-toi.', "Tu le manifestes. Pendant une minute, c'est ta vie."] + v['lignes'] + ['À demain soir.', f'{accroche} Sois réaliste.'.strip()])
    import soundfile as sf
    dit, _ = sons.pop(); demain, _ = sons.pop(); debut = ouverture(serrer(dit), sf.info(DEBUT).duration)
    sons[1] = sons[1][0], serrer(sons[1][0])
    t, debuts, durees, debut4, t_musique, t_fin = calendrier([d for _, d in sons], debut['mur'])
    fin = t_fin + 3.6                                              # « À demain soir. », puis un silence
    cfg = {'debut': {'accroche': accroche, **debut}, 'souhait': v['souhait'], 'lignes': [v['souhait']] + v['lignes'], 'durees': durees, 'debut4': debut4, 't_fin': t_fin,
           'photos': {k: ['_photos/' + c.name for c in cs] for k, cs in (('pile', chemins[:7]), ('mur', chemins[7:24]), ('cartes', chemins[24:]))}}
    filmer(cfg, fin, TMP / 'f')
    # le son : voix du début, claquement, voix, musique en fondu
    entrees = [MF / 'claquement.mp3', sons[0][0], sons[1][0]] + [f for f, _ in sons[2:]] + [dit, DEBUT, demain]
    quand = [t['claquement'], t['i1'], t['i2']] + debuts + [.15, debut['reponse'], t_fin + .35]
    args = ['ffmpeg', '-v', 'error', '-y', '-framerate', '30', '-i', str(TMP / 'f/%05d.jpg')]
    filtres, noms = [], []
    for k, (e, q) in enumerate(zip(entrees, quand)):
        args += ['-i', str(e)]; ms = int(q * 1000)
        coupe = ',atrim=0:4,afade=t=out:st=1.8:d=2.2' if k == 0 else ''           # l'écho du claquement s'éteint sous la voix
        filtres.append(f'[{k + 1}:a]aresample=48000,aformat=channel_layouts=stereo{coupe},adelay={ms}|{ms}[a{k}]'); noms.append(f'[a{k}]')
    n = len(entrees); dm = fin - t_musique
    args += ['-i', str(musique)]
    filtres.append(f'[{n + 1}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=0:{dm:.2f},volume=0.14,afade=t=in:st=0:d=3,afade=t=out:st={max(0, dm - 2.5):.2f}:d=2.5,adelay={int(t_musique * 1000)}|{int(t_musique * 1000)}[mu]')
    noms.append('[mu]')
    filtres.append(''.join(noms) + f'amix=inputs={len(noms)}:normalize=0,apad,atrim=0:{fin:.2f},loudnorm=I=-16:TP=-1.5[son]')
    args += ['-filter_complex', ';'.join(filtres), '-map', '0:v', '-map', '[son]', '-vf', 'scale=1080:1920:flags=lanczos', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20',
             '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(sortie)]
    subprocess.run(args, check=True)
    return sortie, pile + mur + cartes, fin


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

def cles_tiktok(compte='meditation'):
    import tiktok
    secret = tiktok.SECRETS[compte]
    cles = tiktok.charger(secret)
    if not cles.get('renouv'): raise tiktok.ErreurTikTok(f'le {NOMS[compte]} n’est pas connecté à TikTok (Comptes)')
    if cles.get('acces_fin', 0) < time.time() + 20 * 60:
        cles = tiktok.renouveler(cles)
        if not tiktok.ranger(cles, os.environ['GITHUB_REPOSITORY'], os.environ.get('JETON_GITHUB'), secret):
            tiktok.prevenir(SUJET, 'Manifestation : clé TikTok non rangée', f'Donne le droit Secrets (Read and write) à JETON_GITHUB, puis reconnecte le {NOMS[compte]}.', compte=compte)
    # chaque secret doit garder son propre compte TikTok
    if cles.get('open_id') and cles['open_id'] in {tiktok.compte_carrousels(s) for r, s in tiktok.SECRETS.items() if r != compte}:
        raise tiktok.ErreurTikTok(f'le {NOMS[compte]} connecté est celui d’un autre secret : reconnecte-le (Comptes)')
    return cles

def prochain():
    """Le prochain texte bon de la banque (les textes qui ne respectent pas les règles sont sautés)."""
    vs = banque()
    faits = {f['banque'] - 1 for f in etat['faites'] if f.get('banque') and f.get('statut') != 'erreur'}   # un texte déjà fait avec « Générer maintenant » ne repasse pas
    while etat['banque_suivant'] < len(vs) and (defauts(vs[etat['banque_suivant']]) or etat['banque_suivant'] in faits): etat['banque_suivant'] += 1
    return (etat['banque_suivant'], vs[etat['banque_suivant']]) if etat['banque_suivant'] < len(vs) else (None, None)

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
        cles = cles_tiktok(compte)
        derniere = next((f['musique'] for f in reversed(etat['faites']) if f.get('musique')), None)
        musique = choisir_musique(STUDIO / 'musiques', derniere)
        mp4, photos, _ = fabriquer(v, Path('/tmp/manifestation.mp4'), STUDIO / 'musiques' / musique)
        pid = tiktok.envoyer_video(cles['acces'], mp4)
    except Exception as e:
        etat['essais'][k] = etat['essais'].get(k, 0) + 1
        if etat['essais'][k] >= 3:
            etat['faites'].append({'creneau': k, 'compte': compte, 'statut': 'erreur', 'erreur': str(e)[:300]})
            tiktok.prevenir(SUJET, 'Manifestation ratée', f'« {v["titre"]} » : {e}'[:500], compte=compte)
        ecrire_etat(); raise
    fait = {'creneau': k, 'compte': compte, 'banque': n + 1, 'titre': v['titre'], 'musique': musique, 'id': pid, 'statut': 'envoi'}
    etat['faites'].append(fait); etat['banque_suivant'] = max(etat['banque_suivant'], n + 1) if n == etat['banque_suivant'] else etat['banque_suivant']; etat['essais'].pop(k, None)
    etat['photos_recentes'] = (etat['photos_recentes'] + photos)[-RECENTES * 30:]
    ecrire_etat()
    for _ in range(60):
        s, raison, _ = tiktok.statut(cles['acces'], pid)
        if s in ('SEND_TO_USER_INBOX', 'FAILED', 'PUBLISH_COMPLETE'): break
        time.sleep(10)
    fait['statut'] = {'SEND_TO_USER_INBOX': 'brouillon', 'FAILED': 'erreur', 'PUBLISH_COMPLETE': 'publie'}.get(s, 'envoi')
    if s == 'FAILED': fait['erreur'] = raison or 'raison inconnue'
    ecrire_etat()
    if s == 'FAILED': tiktok.prevenir(SUJET, 'Manifestation refusée par TikTok', f'« {v["titre"]} » : {fait["erreur"]}', compte=compte)
    else: tiktok.prevenir(SUJET, 'Manifestation à poster', f'« {v["titre"]} » t’attend dans la boîte TikTok du {NOMS[compte]}. Ajoute un son tendance si tu veux (baisse le son original pour garder la voix). Coche « contenu généré par IA ». Légende à coller :\n\n{v["legende"]}', 'https://www.tiktok.com/', compte=compte)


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
