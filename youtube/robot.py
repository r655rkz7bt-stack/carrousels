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
GRAINES = (1, 2, 3)     # prises par phrase
SOUFFLE = 2.6            # le silence après chaque phrase : le temps de se la redire
SR = 24000
FPS = 30


def defauts(v):
    """Les problèmes d'un texte (liste vide = bon). Mêmes règles que l'onglet YouTube de la page."""
    d, L = [], v.get('lignes') or []
    if not v.get('titre'): d.append('titre manquant')
    if not v.get('description'): d.append('description manquante')
    if not 40 <= len(L) <= 200: d.append('40 à 200 lignes')
    if any(not isinstance(l, str) or not l.strip() or len(l.split()) > 16 for l in L): d.append('chaque ligne : 1 à 16 mots')
    return d

def voix(textes):
    """Chaque phrase dite par la voix anglaise du site (Pocket TTS dans Chromium, le moteur en ligne, rien n'est copié ici).
    Trois prises : on garde celle dont Whisper retrouve le mieux les mots. Renvoie [(chemin wav, durée)]."""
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
            for g in GRAINES:
                o, suspect = page.evaluate('([t, g]) => dis(t, g)', [t, g]); y = np.frombuffer(base64.b64decode(o), dtype=np.float32)
                ondes = np.interp(np.arange(0, len(y), 1.5), np.arange(len(y)), y).astype(np.float32)              # 24 → 16 kHz
                dit = ' '.join(s.text for s in oreille.transcribe(ondes, language='en', beam_size=1)[0])
                prises.append((difflib.SequenceMatcher(None, lettres(t), lettres(dit)).ratio() - suspect, y, dit))
            note, y, dit = max(prises, key=lambda x: x[0])
            if note < .8: print(f'À réécouter : « {t} » entendu « {dit.strip()} »', flush=True)
            f = mf.TMP / f'voix{k:03d}.wav'; sf.write(f, y, SR); out.append((f, len(y) / SR))
        nav.close()
    return out

def calendrier(durees, cible, hasard, image=0):
    """Quand chaque phrase est dite. durees : la voix de chaque ligne, puis celle de la phrase de fin.
    1er tour dans l'ordre écrit, puis les mêmes phrases mélangées jusqu'à la durée voulue. image = secondes entre deux photos (0 : une par phrase)."""
    *lignes, fin = range(len(durees))
    t, dites, tour = 1.2, [], list(lignes)
    while True:
        for i in tour:
            if t >= cible - durees[fin] - 5: break
            dites.append((i, t)); t += durees[i] + SOUFFLE
        else:
            tour = hasard.sample(lignes, len(lignes))
            if len(lignes) > 1 and tour[0] == dites[-1][0]: tour.append(tour.pop(0))      # jamais deux fois la même phrase de suite
            continue
        break
    dites.append((fin, t)); total = t + durees[fin] + 4
    poses = [q - .9 for _, q in dites] if not image else list(np.arange(0, total - 3, image))
    return dites, [-.6, -.4, -.2, *[float(p) for p in poses]], total                       # trois photos déjà posées : jamais d'écran vide au début

def photos(n, dossier, hasard):
    """n photos sans texte (la liste de l'onglet Hypnose), dans leur format d'origine, mélangées ; la liste recommence quand elle est finie."""
    from PIL import Image
    fs = [f for f in mf.lire(RACINE / 'docs/hypnose.json', {})['photos'] if f not in mf.A_TEXTE and (mf.PHOTOS / f).exists()]
    hasard.shuffle(fs)
    shutil.rmtree(dossier, ignore_errors=True); dossier.mkdir(parents=True); out = []
    for k, f in enumerate(fs[:n]):
        im = mf.ouvrir(mf.PHOTOS / f); im.thumbnail((1300, 1300), Image.LANCZOS)
        im.save(dossier / f'{k:03d}.jpg', quality=88); out.append([f'{dossier.name}/{k:03d}.jpg', im.width / im.height])
    return [out[k % len(out)] for k in range(n)]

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

def filmer(cfg, total, voix, musique, sortie):
    n, P = int(total * FPS), os.cpu_count() or 1; bords = [n * k // P for k in range(P + 1)]
    ms = [mf.TMP / f'm{k}.mp4' for k in range(P)]
    with ProcessPoolExecutor(P) as ex: list(ex.map(morceau, [cfg] * P, bords, bords[1:], ms))
    (mf.TMP / 'morceaux.txt').write_text(''.join(f"file '{m}'\n" for m in ms))
    moyen = float(re.search(r'mean_volume: (-?[\d.]+)', subprocess.run(['ffmpeg', '-i', str(musique), '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True).stderr)[1])
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(mf.TMP / 'morceaux.txt'), '-i', str(voix), '-stream_loop', '-1', '-i', str(musique),
        '-filter_complex', f'[1:a]aresample=48000,aformat=channel_layouts=stereo[v];[2:a]aresample=48000,aformat=channel_layouts=stereo,volume={-34 - moyen:.1f}dB,atrim=0:{total:.2f},afade=t=in:d=3,afade=t=out:st={total - 4:.2f}:d=4[m];[v][m]amix=inputs=2:normalize=0,alimiter=limit=0.84:level=0[a]',
        '-map', '0:v', '-map', '[a]', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-t', f'{total:.2f}', '-movflags', '+faststart', str(sortie)], check=True)

def fabriquer(v, minutes, sortie=SORTIE, image=0, table=False, sons=None):
    hasard, tmp = random.Random(v['titre']), mf.TMP; tmp.mkdir(parents=True, exist_ok=True)
    textes = [*v['lignes'], FIN]
    sons = sons or voix(textes)
    dites, poses, total = calendrier([d for _, d in sons], minutes * 60, hasard, image)
    son(sons, dites, total, tmp / 'voix-longue.wav')
    cfg = {'photos': photos(len(poses), RACINE / 'youtube/_photos', hasard), 'poses': poses, 'table': table,
           'phrases': [[t - .3, (dites[k + 1][1] - .3 if k + 1 < len(dites) else total), textes[i]] for k, (i, t) in enumerate(dites)]}
    dossier = mf.STUDIO / 'musiques'
    filmer(cfg, total, tmp / 'voix-longue.wav', dossier / mf.choisir_musique(dossier, None, hasard), sortie)
    return total


if __name__ == '__main__':
    d = mf.lire(RACINE / 'youtube/demande.json', {}); v, minutes = d.get('texte') or {}, d.get('minutes')
    pb = defauts(v) + ([] if isinstance(minutes, (int, float)) and 1 <= minutes <= 60 else ['minutes : 1 à 60'])
    if pb: sys.exit('Texte refusé : ' + ', '.join(pb))
    if '--verifier' in sys.argv:
        dites, poses, total = calendrier([2.5] * (len(v['lignes']) + 1), minutes * 60, random.Random(1))
        assert abs(total - minutes * 60) < 12 and all(a[0] != b[0] for a, b in zip(dites, dites[1:])) and poses == sorted(poses) and dites[-1][0] == len(v['lignes'])
        print(f'Texte bon : {len(v["lignes"])} phrases, {len(dites)} dites, {total / 60:.1f} min')
    else: print(f'{fabriquer(v, minutes) / 60:.1f} min')
