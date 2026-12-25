"""Vidéos YouTube longues (20 min à 1 h), en anglais : des affirmations dites par la voix anglaise du site, une phrase au centre, des photos de tous les formats qui se posent en pile.

La page de contrôle (onglet YouTube) écrit youtube/demande.json ; youtube.yml lance ce fichier, puis range le MP4 dans les « Releases » du dépôt.
Aucun service payant : le texte est collé par Etienne (youtube/PROMPT.md), la voix et le film sont faits sur le serveur gratuit de GitHub.

python youtube/robot.py                : la vidéo de youtube/demande.json dans /tmp/youtube.mp4
python youtube/robot.py --verifier     : le calendrier et les règles, sans rien fabriquer
"""
import base64, difflib, json, os, random, re, shutil, subprocess, sys, threading
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / 'robot'))
import manifestation as mf

SORTIE = Path('/tmp/youtube.mp4')
FIN = "It's decided."      # ajoutée à la fin de chaque vidéo
SITE = 'https://noirdejais.com'
PRISES = 8              # essais au plus par phrase : on s'arrête dès que chaque mot est bien entendu
SILENCE = (3.5, 9)      # le silence moyen après une phrase, en s : il remplit la durée voulue et s'allonge doucement vers la fin
FONDS = {'pluie', 'vagues'}   # youtube/nature : vrais enregistrements de radio aporee, domaine public. Pluie : archive.org/details/aporee_50814_57968, vagues : aporee_35567_40838
IMAGE = 3                # une photo toutes les 3 s (version B, choix d'Etienne du 25/12)
SR = 48000               # la sortie de finition() : le moteur calcule à 24 kHz, mais finition() double (la voix sortait deux fois trop lente, 25/12)
FPS = 30


def defauts(v, minutes):
    """Les problèmes d'un texte (liste vide = bon). Mêmes règles que l'onglet YouTube de la page."""
    d, L = [], v.get('lignes') or []
    if not v.get('titre'): d.append('titre manquant')
    if not 1 <= len(v.get('miniature') or '') <= 40: d.append('miniature : 1 à 40 caractères')
    if not v.get('description'): d.append('description manquante')
    if not 5 * minutes <= len(L) <= 8 * minutes: d.append(f'{5 * minutes:g} à {8 * minutes:g} lignes pour {minutes:g} min')
    if len({re.sub(r'[^a-z]', '', str(l).lower()) for l in L}) < len(L): d.append('une phrase est écrite deux fois')
    if any(not isinstance(l, str) or not l.strip() or len(l.split()) > 16 for l in L): d.append('chaque ligne : 1 à 16 mots')
    return d

def voix(textes):
    """Chaque phrase dite par la voix anglaise du site (Pocket TTS dans Chromium, le moteur en ligne, rien n'est copié ici).
    Whisper réécoute chaque prise : on recommence tant qu'un mot n'est pas bien dit, et on garde la meilleure. Renvoie [(chemin wav, durée)]."""
    import soundfile as sf
    from faster_whisper import WhisperModel
    from playwright.sync_api import sync_playwright
    oreille, out = WhisperModel('small', device='cpu', compute_type='int8'), []
    lettres = lambda t: re.sub(r'[^a-z]', '', t.lower())
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=os.environ.get('CHROME') or None)
        page = nav.new_page(); page.set_default_timeout(600_000)
        page.goto(SITE + '/essai-voix/index.html')
        page.evaluate("""async () => {
            const { Souffle } = await import('/essai-voix/souffle.js'), T = await import('/essai-voix/texte.js');
            const s = new Souffle('en'); await s.prepare(); await s.voixPrete(await (await fetch('/essai-voix/en/voix.bin')).arrayBuffer());
            window.dis = async (t, g) => { const x = await s.calcule(t, g); let o = ''; const u = new Uint8Array(Float32Array.from(T.finition(x.pcm)).buffer);
                for (let i = 0; i < u.length; i += 32768) o += String.fromCharCode(...u.subarray(i, i + 32768)); return [btoa(o), x.suspect]; } }""")
        for k, t in enumerate(textes):
            prises = []
            for g in range(1, PRISES + 1):
                o, suspect = page.evaluate('([t, g]) => dis(t, g)', [t, g]); y = np.frombuffer(base64.b64decode(o), dtype=np.float32)
                ondes = y[:len(y) // 3 * 3].reshape(-1, 3).mean(1)                                                  # 48 → 16 kHz
                dit = ' '.join(s.text for s in oreille.transcribe(ondes, language='en', beam_size=5)[0])
                traine = len(y) / SR > 2 + len(t) / 9                                                              # une voix qui traîne ou un blanc au milieu
                prises.append((difflib.SequenceMatcher(None, lettres(t), lettres(dit)).ratio() - suspect - .3 * traine, y, dit))
                if prises[-1][0] > .995: break
            note, y, dit = max(prises, key=lambda x: x[0])
            if note < .995: print(f'À réécouter ({note:.2f}, {len(y) / SR:.1f} s) : « {t} » entendu « {dit.strip()} »', flush=True)
            f = mf.TMP / f'voix{k:03d}.wav'; sf.write(f, y, SR); out.append((f, len(y) / SR))
        nav.close()
    return out

def calendrier(durees, cible):
    """Quand chaque phrase est dite, une seule fois, dans l'ordre écrit. durees : la voix de chaque ligne, puis celle de la phrase de fin."""
    n = len(durees) - 1; moyen = min(SILENCE[1], max(SILENCE[0], (cible - 5.2 - sum(durees)) / n)); t, dites = 1.2, []
    for i, d in enumerate(durees):
        dites.append((i, t)); t += d + moyen * (.7 + .6 * i / n)
    total = dites[-1][1] + durees[-1] + 4
    return dites, [-.6, -.4, -.2, *[float(p) for p in np.arange(0, total - 3, IMAGE)]], total                       # trois photos déjà posées : jamais d'écran vide au début

def triees():
    """Les photos sans texte (liste de l'onglet Hypnose), sans les courses ni la foule, et les plus belles pour la miniature d'abord."""
    fs = [f for f in mf.lire(RACINE / 'docs/hypnose.json', {})['photos'] if f not in mf.A_TEXTE and (mf.PHOTOS / f).exists()]
    tok, ts, vs = mf.clip(); noms, E, _ = mf.empreintes(vs); E = E[[noms.index(f) for f in fs]]
    T = mf.textes(tok, ts, ['an elegant woman seen from behind, calm evening light', 'a woman resting by the sea', 'a beautiful calm bedroom or house',
                            'a racing car on a track', 'a crowd at a sport event', 'a man alone', 'an aggressive or dark scary photo', 'a car or a sport competition', 'a nightclub with red neon light', 'a photo with words written on it', 'a very revealing swimsuit photo'])
    S = E @ T.T
    return [fs[i] for i in np.argsort(-S[:, :2].max(1)) if S[i, :3].max() > S[i, 3:].max() + .01]

def photos(fs, n, dossier, hasard):
    """n photos dans leur format d'origine ; quand toutes sont passées, elles reviennent dans un autre ordre."""
    from PIL import Image
    fs = hasard.sample(fs, len(fs))
    shutil.rmtree(dossier, ignore_errors=True); dossier.mkdir(parents=True); out = []
    for k, f in enumerate(fs[:n]):
        im = mf.ouvrir(mf.PHOTOS / f); im.thumbnail((1300, 1300), Image.LANCZOS)
        im.save(dossier / f'{k:03d}.jpg', quality=88); out.append([f'{dossier.name}/{k:03d}.jpg', im.width / im.height])
    while len(out) < n: out += hasard.sample(out[:len(fs)], len(fs))
    return out[:n]

def miniatures(phrase, fs, hasard):
    """Trois miniatures au choix : la phrase à gauche sur le papier, une photo posée à droite (choix 1 d'Etienne, 25/12)."""
    from playwright.sync_api import sync_playwright
    choix = hasard.sample(fs[:24], 6); out = []
    with sync_playwright() as p:
        nav = p.chromium.launch(executable_path=os.environ.get('CHROME') or None); page = nav.new_page(viewport={'width': 1280, 'height': 720})
        for k in range(3):
            page.goto((RACINE / 'youtube/miniature.html').as_uri())
            page.evaluate('([t, a, b]) => pose(t, a, b)', [phrase, *[(mf.PHOTOS / f).as_uri() for f in choix[2 * k:2 * k + 2]]])
            out.append(SORTIE.with_name(f'miniature-{k + 1}.jpg')); page.screenshot(path=str(out[-1]), type='jpeg', quality=90)
        nav.close()
    return out

def son(sons, dites, total, sortie):
    """Toutes les voix sur une seule piste, chacune à la même force."""
    import soundfile as sf
    x, ondes = np.zeros(int(total * SR), dtype=np.float32), []
    for f, _ in sons:
        y, sr = sf.read(f, dtype='float32'); assert sr == SR, sr
        fort = y[np.abs(y) > np.abs(y).max() * .05]; ondes.append(y * (.12 / np.sqrt((fort ** 2).mean())))
    for i, t in dites:
        a = int(t * SR); y = ondes[i][:len(x) - a]; x[a:a + len(y)] += y
    sf.write(sortie, x, SR)

def morceau(cfg, a, b, sortie):
    """Les images a à b du film, sans le son. L'image précédente resert quand rien ne bouge."""
    from playwright.sync_api import sync_playwright
    class Muet(SimpleHTTPRequestHandler):
        def log_message(self, *_): pass
    pages = ThreadingHTTPServer(('127.0.0.1', 0), partial(Muet, directory=str(RACINE)))
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'image2pipe', '-c:v', 'mjpeg', '-framerate', str(FPS), '-i', '-',
        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p', str(sortie)], stdin=subprocess.PIPE)
    try:
        with sync_playwright() as p:
            nav = p.chromium.launch(executable_path=os.environ.get('CHROME') or None)
            page = nav.new_page(viewport={'width': 1280, 'height': 720}, device_scale_factor=1.5)
            page.add_init_script('window.CFG=' + json.dumps(cfg, ensure_ascii=False))
            page.goto(f'http://127.0.0.1:{pages.server_port}/youtube/film.html'); page.evaluate('document.fonts.load("42px \\"Main levee\\"")')
            fixe, image = False, None
            for f in range(a, b):
                avant, fixe = fixe, page.evaluate(f'frame({f / FPS})')
                if not (avant and fixe): image = page.screenshot(type='jpeg', quality=92)
                ff.stdin.write(image)
                if (f - a) % 9000 == 0: print(f'{(f - a) * 100 // (b - a)} % du morceau {sortie.stem}', flush=True)
            nav.close()
        ff.stdin.close()
        if ff.wait(): raise RuntimeError('ffmpeg a échoué')
    finally:
        pages.shutdown(); ff.poll() is None and ff.kill()

def filmer(cfg, total, voix, musique, fond, sortie):
    n, P = int(total * FPS), os.cpu_count() or 1; bords = [n * k // P for k in range(P + 1)]
    ms = [mf.TMP / f'm{k}.mp4' for k in range(P)]
    with ProcessPoolExecutor(P) as ex: list(ex.map(morceau, [cfg] * P, bords, bords[1:], ms))
    (mf.TMP / 'morceaux.txt').write_text(''.join(f"file '{m}'\n" for m in ms))
    moyen = float(re.search(r'mean_volume: (-?[\d.]+)', subprocess.run(['ffmpeg', '-i', str(musique), '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True).stderr)[1])
    nature = mf.TMP / 'nature.wav'; subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(RACINE / f'youtube/nature/{fond}.opus'), str(nature)], check=True)   # en wav : la boucle est sans coupure
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(mf.TMP / 'morceaux.txt'), '-i', str(voix), '-stream_loop', '-1', '-i', str(musique), '-stream_loop', '-1', '-i', str(nature),
        '-filter_complex', f'[1:a]aresample=48000,aformat=channel_layouts=stereo[v];[2:a]aresample=48000,aformat=channel_layouts=stereo,volume={-40 - moyen:.1f}dB,atrim=0:{total:.2f},afade=t=in:d=3,afade=t=out:st={total - 4:.2f}:d=4[m];[3:a]volume=-8dB,atrim=0:{total:.2f},afade=t=in:d=2,afade=t=out:st={total - 6:.2f}:d=6[n];[v][m][n]amix=inputs=3:normalize=0,alimiter=limit=0.84:level=0[a]',
        '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', f'{total:.2f}', '-movflags', '+faststart', str(sortie)], check=True)

def fabriquer(v, minutes, fond='pluie', sortie=SORTIE, sons=None):
    hasard, tmp = random.Random(v['titre']), mf.TMP; tmp.mkdir(parents=True, exist_ok=True)
    textes = [*v['lignes'], FIN]
    sons = sons or voix(textes)
    dites, poses, total = calendrier([d for _, d in sons], minutes * 60)
    son(sons, dites, total, tmp / 'voix-longue.wav')
    fs = triees(); miniatures(v['miniature'], fs, hasard)
    cfg = {'photos': photos(fs, len(poses), RACINE / 'youtube/_photos', hasard), 'poses': poses,
           'phrases': [[t - .3, (dites[k + 1][1] - .3 if k + 1 < len(dites) else total), textes[i]] for k, (i, t) in enumerate(dites)]}
    dossier = mf.STUDIO / 'musiques'
    filmer(cfg, total, tmp / 'voix-longue.wav', dossier / mf.choisir_musique(dossier, None, hasard), fond, sortie)
    return total


if __name__ == '__main__':
    d = mf.lire(RACINE / 'youtube/demande.json', {}); v, minutes, fond = d.get('texte') or {}, d.get('minutes'), d.get('fond', 'pluie')
    pb = defauts(v, minutes) if isinstance(minutes, (int, float)) and 1 <= minutes <= 60 else ['minutes : 1 à 60']
    if fond not in FONDS: pb.append('fond inconnu')
    if pb: sys.exit('Texte refusé : ' + ', '.join(pb))
    if '--verifier' in sys.argv:
        n = len(v['lignes']); dites, poses, total = calendrier([3.2] * (n + 1), minutes * 60)
        assert abs(total - minutes * 60) < 60 and [i for i, _ in dites] == list(range(n + 1)) and poses == sorted(poses)
        assert all(b - a > 3.2 + SILENCE[0] * .69 for (_, a), (_, b) in zip(dites, dites[1:]))
        print(f'Texte bon : {n} phrases, {total / 60:.1f} min, fond {fond}')
    else: print(f'{fabriquer(v, minutes, fond) / 60:.1f} min')
