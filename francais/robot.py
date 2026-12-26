"""Le son anglais d'une vidéo TikTok, redit en français sur le même fond et au même rythme, dans une vidéo hypnose sous-titrée (demande d'Etienne, 26/12/2026).

La page docs/francais.html dépose le son sur la branche « francais » (un seul commit, réécrit à chaque fois), puis écrit francais/demande.json, qui lance francais.yml :
  --paroles : sépare la voix et le fond (Demucs), écoute les paroles (Whisper), les traduit (Gemma), et range le tout sur la branche. Etienne relit et corrige sur la page.
  --video   : redit ses paroles avec la voix française des hypnoses, sur le fond d'origine, et fait la vidéo. Une notification ouvre docs/poster.html.
  --verifier : les règles, sans rien fabriquer.
Tout tourne sur le serveur gratuit de GitHub, sans service payant ni appel à Claude. La voix du son d'origine n'est jamais imitée.
"""
import json, os, random, re, subprocess, sys
from datetime import datetime
from pathlib import Path

import numpy as np

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / 'robot'))
import manifestation as m
import tiktok

SR, CYCLE = 48000, 15                 # 15 photos par cycle, comme les hypnoses muettes
TMP = Path('/tmp/francais'); B = TMP / 'branche'      # B : ce qui est sur la branche « francais »
PAGE = m.PAGE.split('poster')[0] + 'francais.html'
LEGENDE = "{} C'est décidé 🐅 #manifestation #manifestationfemme #affirmations #visualisation #irréalistes"
LETTRES = 15                          # lettres dites par seconde : la longueur conseillée pour tenir dans le temps de l'original
SACCADE = 1.25                        # au-delà, une phrase accélérée s'entend : elle déborde un peu à la place

CONSIGNE = """Tu es une autrice française. Tu adaptes en français les paroles d'une vidéo d'affirmations, dites à voix haute par une femme, pour des femmes.

Règles :
- Du français qu'une Française dirait vraiment. Jamais de mot à mot ni de calque de l'anglais. Change la tournure si besoin, garde l'idée.
- « Je », au présent, au féminin, phrases positives.
- Une phrase courte et simple par ligne, qui sonne bien à l'oreille. Pas deux lignes qui se ressemblent.
- Respecte la longueur maximale indiquée entre crochets, en nombre de lettres, espaces compris : la voix doit tenir dans le même temps.

Exemples :
"Everything is working out for me." -> "Tout s'arrange toujours pour moi."
"I attract abundance." -> "L'abondance vient à moi."
"I am that girl." -> "C'est moi, cette fille-là."
"I am at peace with my past." -> "J'ai fait la paix avec mon passé."

Calques à éviter : « Le succès me vient », « l'argent coule vers moi », « à l'intérieur comme à l'extérieur », « bénédictions », « 2027 est mon année » (dis plutôt « 2027, c'est mon année »).

Réponds seulement avec les phrases françaises numérotées, une par ligne, dans le même ordre."""
RELIS = """Relis tes phrases comme une correctrice exigeante. Pour chacune : corrige toute faute ou mot collé, remplace ce qui sonne traduit ou banal par ce qu'une Française dirait vraiment, évite que plusieurs phrases commencent pareil, garde le sens et la longueur maximale. Donne la liste finale numérotée, sans rien d'autre."""

git = lambda *a, **k: subprocess.run(['git', *a], cwd=RACINE, check=True, capture_output=True, text=True, **k).stdout.strip()

def prendre():
    B.mkdir(parents=True, exist_ok=True); git('fetch', '-q', '--depth=1', 'origin', 'francais')
    for f in git('ls-tree', '--name-only', 'FETCH_HEAD').split('\n'):
        (B / f).write_bytes(subprocess.run(['git', 'cat-file', 'blob', f'FETCH_HEAD:{f}'], cwd=RACINE, check=True, capture_output=True).stdout)

def ranger(*fichiers):
    """La branche ne garde qu'un commit : les sons ne s'accumulent pas dans le dépôt."""
    lignes = '\n'.join(f'100644 blob {git("hash-object", "-w", str(f))}\t{f.name}' for f in fichiers)
    git('push', '-q', '-f', 'origin', git('commit-tree', git('mktree', input=lignes + '\n'), '-m', 'Son à passer en français') + ':refs/heads/francais')


# ---------- les paroles ----------
def separer(son):
    """(voix, fond) : deux fichiers stéréo à 44,1 kHz."""
    import librosa, soundfile as sf, torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model
    d = get_model('htdemucs'); x, _ = librosa.load(son, sr=44100, mono=False); x = np.stack([x, x]) if x.ndim == 1 else x[:2]
    w = torch.tensor(x); r = w.mean(0); s = apply_model(d, ((w - r.mean()) / r.std())[None], shifts=1, overlap=.25)[0] * r.std() + r.mean()
    k = d.sources.index('vocals'); voix, fond = TMP / 'voix.wav', TMP / 'fond.wav'
    sf.write(voix, s[k].T.numpy(), 44100); sf.write(fond, (s.sum(0) - s[k]).T.numpy(), 44100)
    return voix, fond

def ecouter(voix):
    """Tous les mots, avec leurs moments : [(début, fin, mot)]."""
    import librosa
    from faster_whisper import WhisperModel
    o, x = WhisperModel('small', device='cpu', compute_type='int8'), librosa.load(voix, sr=16000)[0]
    ecoutes = []
    for reglage in ({}, {'initial_prompt': 'I am calm. I am loved. Good things happen to me.'}, {'condition_on_previous_text': False}):      # Whisper oublie parfois les points : sans eux, plusieurs phrases tombent sur une ligne
        ecoutes.append([(round(float(w.start), 2), round(float(w.end), 2), w.word.strip()) for s in o.transcribe(x, beam_size=5, word_timestamps=True, **reglage)[0] for w in s.words])
        if ponctue(ecoutes[-1]) > .08: break
    return max(ecoutes, key=ponctue)

def ponctue(mots): return sum(w[2][-1:] in tuple('.!?') for w in mots) / max(1, len(mots))

def lignes(mots, duree):
    """Une ligne par phrase. Une phrase longue se coupe à la virgule ou à un silence, pour rester lisible à l'écran. max : les lettres qui tiennent dans son temps."""
    out, l = [], []
    for k, w in enumerate(mots):
        l.append(w); suite = mots[k + 1][0] - w[1] if k + 1 < len(mots) else 9
        long = len(' '.join(x[2] for x in l))
        if w[2][-1] in '.!?' or suite > 1.2 or (long > 30 and (w[2][-1] in ',;:' or suite > .5)) or long > 80:
            out.append({'a': l[0][0], 'b': l[-1][1], 'en': ' '.join(x[2] for x in l)}); l = []
    for x, y in zip(out, [*out[1:], {'a': duree}]): x['max'] = max(14, int((min(y['a'], x['b'] + 1.5) - x['a'] - .2) * LETTRES))
    return out

# shortcut: ne sépare que « jesouhaite », pas « jetiens » (jeton, jeter) ; Etienne relit
def numerotees(t): return [re.sub(r'\b([Jj]e)(?![aurt])([a-zéèê]{4,})', r'\1 \2', re.sub(r'^\[\d+\]\s*', '', x)).strip(' "*') for x in re.findall(r'^\s*\d+[.)]\s*(.+)$', t, re.M)]

def traduire(L):
    """Le français de chaque ligne : une première version, puis le modèle relit ses propres phrases."""
    from huggingface_hub import hf_hub_download
    from llama_cpp import Llama
    g = Llama(hf_hub_download('google/gemma-4-12B-it-qat-q4_0-gguf', 'gemma-4-12b-it-qat-q4_0.gguf'), n_ctx=8192, n_threads=os.cpu_count(), verbose=False)
    dis = lambda h, graine: g.create_chat_completion(h, temperature=.4, seed=graine, max_tokens=3000)['choices'][0]['message']['content']
    for graine in (1, 2, 3):
        h = [{'role': 'user', 'content': CONSIGNE + '\n\n' + '\n'.join(f'{k + 1}. [{l["max"]}] {l["en"]}' for k, l in enumerate(L))}]
        un = dis(h, graine)
        if len(numerotees(un)) != len(L): continue
        deux = numerotees(dis([*h, {'role': 'assistant', 'content': un}, {'role': 'user', 'content': RELIS}], graine))
        return deux if len(deux) == len(L) else numerotees(un)
    raise RuntimeError('la traduction n’a pas une phrase par ligne')

def paroles(d):
    import soundfile as sf
    prendre(); voix, fond = separer(B / 'son.wav'); duree = sf.info(fond).duration
    L = lignes(ecouter(voix), duree)
    if not L: raise RuntimeError('aucune parole entendue dans ce son')
    for l, fr in zip(L, traduire(L)): l['fr'] = fr
    for f in (voix, fond): subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(f), '-b:a', '160k', str(B / f.with_suffix('.opus').name)], check=True)
    (B / 'paroles.json').write_text(json.dumps({'id': d['id'], 'duree': duree, 'lignes': L}, ensure_ascii=False, indent=1), encoding='utf-8')
    ranger(B / 'paroles.json', B / 'voix.opus', B / 'fond.opus')
    tiktok.prevenir(m.SUJET, 'Paroles en français prêtes', 'Touche pour les relire, les corriger et lancer la vidéo.', PAGE, compte='meditation')


# ---------- la vidéo ----------
def fort(x):
    """Le niveau de la voix quand elle parle."""
    e = np.sqrt(np.convolve(x ** 2, np.ones(SR // 50) / (SR // 50), 'same')); return np.sqrt((x[e > e.max() * .1] ** 2).mean())

def melanger(L, sons, voix, fond, duree, sortie):
    """Chaque phrase part au même moment que l'originale, aussi fort, sur le fond intact. Trop longue, elle est un peu accélérée sans changer de note. Renvoie les départs."""
    import librosa, soundfile as sf
    n = int(duree * SR); f = librosa.load(fond, sr=SR, mono=False)[0]; f = np.pad(np.atleast_2d(f), ((0, 0), (0, max(0, n - f.shape[-1]))))[:, :n]
    piste, departs, libre = np.zeros(n), [], 0
    for k, (x, _) in enumerate(sons):
        y, a = librosa.load(x, sr=SR)[0], max(L[k]['a'], libre); r = min(SACCADE, len(y) / SR / max(.5, (L[k + 1]['a'] if k + 1 < len(L) else duree) - a - .12))
        if r > 1:
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(x), '-af', f'atempo={r:.3f}', str(TMP / 'vite.wav')], check=True); y = librosa.load(TMP / 'vite.wav', sr=SR)[0]
        i = int(a * SR); y = (y / fort(y))[:max(0, n - i)]; piste[i:i + len(y)] += y; departs.append(a); libre = a + len(y) / SR + .1
    mix = f + piste * fort(librosa.load(voix, sr=SR)[0]); sf.write(sortie, (mix * min(1, .9 / np.abs(mix).max())).T, SR)
    return departs

def cycle(hasard):
    """15 photos rangées sombre → clair → sombre : au plus 3 éclairs par seconde (épilepsie)."""
    fs = [p for p in m.lire(RACINE / 'docs/hypnose.json', {})['photos'] if p not in m.A_ECARTER and (m.PHOTOS / p).exists()]
    for _ in range(40):
        ims = {p: m.recadrer(p) for p in hasard.sample(fs, CYCLE)}; lum = {p: (np.asarray(i.resize((40, 30)).convert('L')).mean() / 255) ** 2.2 for p, i in ims.items()}
        o = sorted(ims, key=lum.get); o = o[::2] + o[1::2][::-1]
        if m.eclairs([lum[p] for p in o * 4]) <= 3: return [ims[p] for p in o]
    raise RuntimeError('photos trop contrastées')

def filmer(textes, departs, duree, son, sortie, hasard=random):
    from PIL import Image, ImageDraw, ImageFont, ImageOps
    photos, mots = cycle(hasard), m.textes_centres(textes); papier = ImageOps.fit(m.ouvrir(RACINE / 'robot/fond.jpg'), (m.L, m.H), Image.LANCZOS)
    ImageDraw.Draw(papier).text((m.L / 2, 490), 'noirdejais.com', fill='#1d1a16', font=ImageFont.truetype(str(RACINE / 'robot/police.ttf'), 36), anchor='mm', stroke_width=.7)
    ff = subprocess.Popen(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{m.L}x{m.H}', '-r', '30', '-i', '-', '-i', str(son), '-map', '0:v', '-map', '1:a',
        '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '23', '-c:a', 'aac', '-b:a', '192k', '-t', f'{duree:.3f}', '-movflags', '+faststart', str(sortie)], stdin=subprocess.PIPE)
    for q in range(int(np.ceil(duree * 30 / m.PAS))):
        j = max(0, sum(a <= (q + .5) * m.PAS / 30 for a in departs) - 1)                       # le sous-titre change avec la voix ; le premier est là dès la première image
        ph = photos[q % CYCLE].copy(); ph.paste(mots[j], (0, 0), mots[j]); im = papier.copy(); im.paste(ph, (0, (m.H - m.BANDE) // 2)); ff.stdin.write(im.tobytes() * m.PAS)
    ff.stdin.close()
    if ff.wait(): raise RuntimeError('ffmpeg a échoué')

def video(d):
    prendre(); p = m.lire(B / 'paroles.json', {})
    if p.get('id') != d['id']: raise RuntimeError('ces paroles ne sont plus celles du dernier son déposé')
    L = [{**l, 'fr': fr.strip()} for l, fr in zip(p['lignes'], d['lignes'], strict=True) if fr.strip()]      # une ligne vidée ne se dit pas
    if not L: raise RuntimeError('toutes les lignes sont vides')
    m.TMP.mkdir(parents=True, exist_ok=True); textes = [l['fr'] for l in L]; sons = [(f, m.serrer(f)) for f, _ in m.voix(textes)]
    departs = melanger(L, sons, B / 'voix.opus', B / 'fond.opus', p['duree'], TMP / 'mix.wav'); mp4 = TMP / 'video.mp4'; filmer(textes, departs, p['duree'], TMP / 'mix.wav', mp4)
    t = datetime.now(m.PARIS).replace(microsecond=0); nom = f'{t:%Y-%m-%d-%Hh%M}'; titre = textes[0].rstrip('.'); legende = LEGENDE.format(textes[0]); m.deposer(mp4, nom, {'titre': titre, 'legende': legende})
    for essai in range(5):                                                                         # meditations/etat.json : la liste « à poster » de la page et du widget ; le robot des hypnoses l'écrit aussi
        git('fetch', '-q', 'origin', 'main'); git('reset', '-q', '--hard', 'origin/main'); f = m.M / 'etat.json'; e = m.lire(f, {})
        e.setdefault('faites', []).append({'creneau': t.isoformat(), 'compte': 'meditation', 'titre': titre, 'legende': legende, 'fichier': nom, 'statut': 'pret'})
        f.write_text(json.dumps(e, ensure_ascii=False, indent=1) + '\n', encoding='utf-8'); git('commit', '-qam', 'Vidéo en français : prête')
        try: git('push', '-q', 'origin', 'HEAD:main'); break
        except subprocess.CalledProcessError:
            if essai == 4: raise
    tiktok.prevenir(m.SUJET, 'Vidéo en français à poster', f'« {titre} » est prête. Touche pour enregistrer la vidéo et copier la légende. Dans TikTok, coche « contenu généré par IA ».', m.PAGE + nom, compte='meditation')


if __name__ == '__main__':
    if '--verifier' in sys.argv:
        L = lignes([(0, .5, 'I'), (.5, 1, 'win.'), (1.5, 2, 'Good'), (2, 3, 'news')], 10)
        assert [(l['a'], l['en']) for l in L] == [(0, 'I win.'), (1.5, 'Good news')] and all(l['max'] >= 14 for l in L), L
        assert numerotees('Voici :\n1. [20] Je gagne.\n2) "Oui."\n') == ['Je gagne.', 'Oui.'] and numerotees('1. Ce que jesouhaite, jeune et jetée.') == ['Ce que je souhaite, jeune et jetée.'] and ponctue([(0, 1, 'I'), (1, 2, 'win.')]) == .5 and len(cycle(random.Random(1))) == CYCLE
        print('Règles bonnes'); sys.exit()
    d = m.lire(RACINE / 'francais/demande.json', {})
    try: (paroles if '--paroles' in sys.argv else video)(d)
    except Exception as e:
        tiktok.prevenir(m.SUJET, 'Son en français : raté', str(e)[:300], PAGE, compte='meditation'); raise
