"""ARCHIVÉ le 22/12/2026 : remplacé par robot/manifestation.py (vidéos manifestation). Gardé pour mémoire.

Robot des méditations d'une minute (studio micro, panthère, en français).

À chaque créneau de meditations/reglages.json, il prend le texte suivant de meditations/reserve.json, fait la voix clonée
(Qwen3-TTS sur CPU, serveur colab/serveur_qwen.py du studio) et la vidéo (le studio micro dans Chromium sans écran),
l'envoie en brouillon sur le compte TikTok des méditations (secret TIKTOK_MEDITATION) et prévient sur le téléphone.

python robot/meditation.py --verifier : dit seulement s'il y a un créneau à faire (pour sauter l'installation sinon).
"""
import base64, json, os, random, re, subprocess, sys, threading, time, urllib.request
from datetime import datetime, timedelta
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).parent))
import tiktok

RACINE = Path(__file__).resolve().parent.parent
M = RACINE / 'meditations'
STUDIO = Path(os.environ.get('STUDIO', RACINE / 'studio'))
VOIX = os.environ.get('VOIX', '/tmp/voix.wav')
PARIS = ZoneInfo('Europe/Paris')
FENETRE = timedelta(hours=3)   # un créneau raté de plus de 3 h est laissé : pas de rattrapage en rafale
SUJET = os.environ.get('NTFY_TOPIC', '').strip()

lire = lambda nom, defaut: json.loads((M / nom).read_text(encoding='utf-8')) if (M / nom).exists() else defaut
reg, etat = lire('reglages.json', {}), lire('etat.json', {})
etat.setdefault('suivant', 0); etat.setdefault('faites', []); etat.setdefault('essais', {})
ecrire_etat = lambda: (M / 'etat.json').write_text(json.dumps(etat, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


def creneau(maintenant):
    """Le créneau du jour à faire maintenant, ou None."""
    if reg.get('pause'): return None
    faits = {f['creneau'] for f in etat['faites']}
    for hm in sorted(reg.get('heures', [])):
        h, m = map(int, hm.split(':'))
        t = maintenant.replace(hour=h, minute=m, second=0, microsecond=0)
        # commencée 15 min avant l'heure : la vidéo met une dizaine de minutes à se faire
        if t - timedelta(minutes=15) <= maintenant < t + FENETRE and t.isoformat() not in faits: return t
    return None


def attendre(url, secondes):
    for _ in range(secondes // 2):
        try: urllib.request.urlopen(url, timeout=3).close(); return
        except OSError: time.sleep(2)
    raise RuntimeError(f'{url} ne répond pas')


SONS = ('.mp3', '.m4a', '.aac', '.wav', '.ogg', '.oga', '.opus', '.flac')

def choisir_musique(dossier, derniere, hasard=random):
    """Une musique du dossier musiques/ du studio, jamais la même que la dernière (s'il y en a au moins deux)."""
    noms = sorted(f.name for f in dossier.glob('*') if f.suffix.lower() in SONS) if dossier.is_dir() else []
    if not noms: raise RuntimeError('aucune musique dans le dossier musiques/ du studio : le robot ne met plus le piano d’essai')
    return hasard.choice([n for n in noms if n != derniere] or noms)


def fabriquer(video, sortie):
    """La vidéo par le studio : mêmes réglages, même montage qu'à la main. Renvoie le chemin du MP4 (son AAC pour TikTok)."""
    from playwright.sync_api import sync_playwright
    serveur = subprocess.Popen([sys.executable, str(STUDIO / 'colab/serveur_qwen.py'), '1919'])
    pages = ThreadingHTTPServer(('127.0.0.1', 8000), partial(SimpleHTTPRequestHandler, directory=str(STUDIO)))
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    try:
        attendre('http://127.0.0.1:1919/v2/capabilities', 900)
        with sync_playwright() as p:
            nav = p.chromium.launch(executable_path=os.environ.get('CHROME') or None); page = nav.new_page()
            page.goto('http://127.0.0.1:8000/?robot=1&zonos=http://127.0.0.1:1919')   # robot : vidéo fabriquée hors temps réel (son Opus, repassé en AAC ci-dessous); page.wait_for_timeout(3000)
            page.set_input_files('#fVoix', VOIX); page.wait_for_timeout(2000)
            page.fill('#rep', json.dumps({'videos': [video]}, ensure_ascii=False)); page.dispatch_event('#rep', 'input'); page.wait_for_timeout(1500)
            page.click('#exp')
            fin = time.time() + 40 * 60
            while page.get_attribute('#res', 'hidden') is not None:
                etat_page = (page.text_content('#xst') or '') + ' ' + (page.text_content('#vst') or '')
                if 'erreur' in etat_page.lower() or time.time() > fin: raise RuntimeError('le studio bloque : ' + etat_page.strip()[:200])
                page.wait_for_timeout(5000)
            octets = page.evaluate("""async u => { const a = new Uint8Array(await (await fetch(u)).arrayBuffer()); let s = '';
                for (let i = 0; i < a.length; i += 32768) s += String.fromCharCode.apply(null, a.subarray(i, i + 32768)); return btoa(s) }""",
                                   page.get_attribute('#dlBtn', 'href'))
            nav.close()
    finally:
        serveur.terminate(); pages.shutdown()
    brut = Path('/tmp/studio.mp4'); brut.write_bytes(base64.b64decode(octets))
    # le studio sort du son Opus ; TikTok veut de l'AAC
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(brut), '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', str(sortie)], check=True)
    # la musique ne s'arrête jamais : un long silence veut dire une vidéo cassée (le 21/12 : 30 s figées et muettes à la fin)
    trous = re.findall(r'silence_duration: ([\d.]+)', subprocess.run(['ffmpeg', '-i', str(sortie), '-af', 'silencedetect=n=-50dB:d=6', '-f', 'null', '-'], capture_output=True, text=True).stderr)
    if trous: raise RuntimeError(f'vidéo cassée : {float(max(trous, key=float)):.0f} s de silence')
    return sortie


def cles_tiktok():
    cles = tiktok.charger('TIKTOK_MEDITATION')
    if not cles.get('renouv'): raise tiktok.ErreurTikTok('le compte des méditations n’est pas connecté (Réglages, « Connecter le compte des méditations »)')
    if cles.get('acces_fin', 0) < time.time() + 20 * 60:
        cles = tiktok.renouveler(cles)
        # l'ancienne clé de renouvellement ne marche plus : sans ce rangement, il faudrait se reconnecter
        if not tiktok.ranger(cles, os.environ['GITHUB_REPOSITORY'], os.environ.get('JETON_GITHUB'), 'TIKTOK_MEDITATION'):
            tiktok.prevenir(SUJET, 'Méditations : clé TikTok non rangée', 'Donne le droit Secrets (Read and write) à JETON_GITHUB, puis reconnecte le compte des méditations.', compte='meditation')
    if cles.get('open_id') and cles['open_id'] in {tiktok.compte_carrousels(s) for r, s in tiktok.SECRETS.items() if r != 'meditation'}:   # jamais de méditation sur un compte des carrousels
        raise tiktok.ErreurTikTok('le compte des méditations connecté est celui des carrousels : reconnecte-le (Comptes)')
    return cles


def tour():
    t = creneau(datetime.now(PARIS))
    if not t: print('Pas de méditation à faire maintenant.'); return
    videos = json.loads((M / 'reserve.json').read_text(encoding='utf-8'))['videos']
    if etat['suivant'] >= len(videos):
        etat['faites'].append({'creneau': t.isoformat(), 'statut': 'reserve_vide'}); ecrire_etat()
        tiktok.prevenir(SUJET, 'Méditations : réserve vide', f'Les {len(videos)} textes sont faits. Il faut une nouvelle réserve.', compte='meditation'); return
    v = dict(videos[etat['suivant']])
    try:
        cles = cles_tiktok()
        derniere = next((f['musique'] for f in reversed(etat['faites']) if f.get('musique')), None)
        v['musique'] = choisir_musique(STUDIO / 'musiques', derniere)
        # hors de GitHub Pages, le studio lit la liste des musiques dans liste.json
        (STUDIO / 'musiques/liste.json').write_text(json.dumps(sorted(f.name for f in (STUDIO / 'musiques').glob('*') if f.suffix.lower() in SONS), ensure_ascii=False))
        mp4 = fabriquer(v, Path('/tmp/meditation.mp4'))
        pid = tiktok.envoyer_video(cles['acces'], mp4)
    except Exception as e:
        k = t.isoformat(); etat['essais'][k] = etat['essais'].get(k, 0) + 1
        if etat['essais'][k] >= 3:   # trois essais ratés : on laisse ce créneau, le texte reste pour le suivant
            etat['faites'].append({'creneau': k, 'statut': 'erreur', 'erreur': str(e)[:300]})
            tiktok.prevenir(SUJET, 'Méditation ratée', f'« {v["titre"]} » : {e}'[:500], compte='meditation')
        ecrire_etat(); raise
    fait = {'creneau': t.isoformat(), 'n': etat['suivant'] + 1, 'titre': v['titre'], 'musique': v['musique'], 'id': pid, 'statut': 'envoi'}
    etat['faites'].append(fait); etat['suivant'] += 1; etat['essais'].pop(t.isoformat(), None); ecrire_etat()
    for _ in range(60):          # TikTok traite la vidéo puis la met dans la boîte de réception
        s, raison, _ = tiktok.statut(cles['acces'], pid)
        if s in ('SEND_TO_USER_INBOX', 'FAILED', 'PUBLISH_COMPLETE'): break
        time.sleep(10)
    fait['statut'] = {'SEND_TO_USER_INBOX': 'brouillon', 'FAILED': 'erreur', 'PUBLISH_COMPLETE': 'publie'}.get(s, 'envoi')
    if s == 'FAILED': fait['erreur'] = raison or 'raison inconnue'
    ecrire_etat()
    if s == 'FAILED': tiktok.prevenir(SUJET, 'Méditation refusée par TikTok', f'« {v["titre"]} » : {fait["erreur"]}', compte='meditation')
    else: tiktok.prevenir(SUJET, 'Méditation à poster', f'« {v["titre"]} » t’attend dans la boîte TikTok du compte des méditations. Coche « contenu généré par IA ». Légende à coller :\n\n{v["legende"]}', 'https://www.tiktok.com/', compte='meditation')


if __name__ == '__main__':
    if '--verifier' in sys.argv:
        a_faire = bool(creneau(datetime.now(PARIS)))
        print('À faire.' if a_faire else 'Rien à faire.')
        sys.exit(0 if a_faire else 1)
    else: tour()
