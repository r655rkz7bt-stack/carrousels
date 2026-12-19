"""Échange le code renvoyé par Meta ou TikTok contre une clé, et la range dans les secrets du dépôt. N'affiche jamais la clé."""
import json, os, subprocess, sys, urllib.error, urllib.parse, urllib.request

API = os.environ.get('META_API', 'https://graph.facebook.com') + '/v26.0/'
APP, SECRET, JETON = (os.environ.get(k, '').strip() for k in ('META_APP_ID', 'META_APP_SECRET', 'JETON_GITHUB'))
GH = os.environ.get('GH_BIN', 'gh')

class Refus(Exception): pass

def appel(chemin, **params):
    try:
        with urllib.request.urlopen(API + chemin + '?' + urllib.parse.urlencode(params), timeout=60) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        try: texte = json.load(e)['error'].get('message', '')
        except (ValueError, KeyError): texte = str(e)
        for cache in (SECRET, *map(str, params.values())):
            if len(cache) > 12: texte = texte.replace(cache, '***')
        raise Refus(texte[:250]) from None
    except OSError as e: raise Refus(f'Meta ne répond pas ({type(e).__name__}).') from None

def connecter(demande):
    manque = [n for n, v in (('META_APP_ID', APP), ('META_APP_SECRET', SECRET), ('JETON_GITHUB', JETON)) if not v]
    if manque: raise Refus('Il manque dans les secrets du dépôt : ' + ', '.join(manque) + '.')
    adresse, r, erreur = demande['retour'], None, None
    for a in (adresse, adresse.rstrip('/')):
        try: r = appel('oauth/access_token', client_id=APP, client_secret=SECRET, redirect_uri=a, code=demande['code']); break
        except Refus as e: erreur = erreur or e
    if not r: raise erreur
    cle = r['access_token']; print(f'::add-mask::{cle}')
    if r.get('expires_in') and r['expires_in'] < 864000:          # clé courte : on demande la version longue
        cle = appel('oauth/access_token', grant_type='fb_exchange_token', client_id=APP, client_secret=SECRET, fb_exchange_token=cle)['access_token']; print(f'::add-mask::{cle}')
    comptes = appel('me/assigned_instagram_accounts', fields='id,username', access_token=cle).get('data', [])
    if not comptes: raise Refus('Connexion réussie, mais aucun compte Instagram n’a été partagé. Recommence et coche ton compte Instagram.')
    s = subprocess.run([GH, 'secret', 'set', 'INSTAGRAM_TOKEN', '-R', os.environ['GITHUB_REPOSITORY']], input=cle, text=True, capture_output=True, env={**os.environ, 'GH_TOKEN': JETON})
    if s.returncode: raise Refus('La clé Instagram est prête, mais GitHub refuse de la ranger : donne le droit Secrets (Read and write) à ta clé JETON_GITHUB.')
    return 'Instagram est connecté : ' + ', '.join('@' + c.get('username', c['id']) for c in comptes) + '.'

def connecter_tiktok(demande):
    import tiktok
    manque = [n for n, v in (('TIKTOK_CLIENT_KEY', tiktok.CLE_APP), ('TIKTOK_CLIENT_SECRET', tiktok.SECRET_APP), ('JETON_GITHUB', JETON)) if not v]
    if manque: raise Refus('Il manque dans les secrets du dépôt : ' + ', '.join(manque) + '.')
    try:
        cles = tiktok.echanger_code(demande['code'], demande['retour'])
        med = demande.get('compte') == 'meditation'
        if 'video.upload' not in cles['scope']: raise Refus('Connexion réussie, mais sans le droit d’envoyer des brouillons. Recommence et laisse tout coché.')
        nom = tiktok.profil(cles['acces'])
    except tiktok.ErreurTikTok as e: raise Refus(str(e)) from None
    ici, la = ('TIKTOK_MEDITATION', 'TIKTOK') if med else ('TIKTOK', 'TIKTOK_MEDITATION')
    if not tiktok.ranger(cles, os.environ['GITHUB_REPOSITORY'], JETON, ici):
        raise Refus('La clé TikTok est prête, mais GitHub refuse de la ranger : donne le droit Secrets (Read and write) à ta clé JETON_GITHUB.')
    role = 'méditations' if med else 'carrousels'
    # un compte ne sert jamais aux deux : s'il servait à l'autre robot, on le lui retire
    if cles['open_id'] and cles['open_id'] == tiktok.compte_carrousels(la):
        tiktok.ranger({}, os.environ['GITHUB_REPOSITORY'], JETON, la)
        autre = 'carrousels' if med else 'méditations'
        return f'Compte des {role} connecté : {nom}. Ce compte servait aux {autre} : ils sont maintenant débranchés, reconnecte le bon compte des {autre}.'
    return f'Compte des {role} connecté : {nom}.'


demande = json.load(open('connexion.json', encoding='utf-8'))
if not demande.get('code'): print('Rien à faire.'); sys.exit()
plateforme = demande.get('plateforme', 'instagram')
try: res = {'ok': True, 'message': (connecter_tiktok if plateforme == 'tiktok' else connecter)(demande)}
except Refus as e: res = {'ok': False, 'message': str(e)}
res['plateforme'] = plateforme
if plateforme == 'tiktok': res['compte'] = 'meditation' if demande.get('compte') == 'meditation' else 'carrousels'
print(res['message']); json.dump(res, open('connexion.json', 'w', encoding='utf-8'), ensure_ascii=False)
if plateforme == 'tiktok':   # l'état de chaque compte, pour la page (connexion.json ne garde que la dernière)
    import datetime
    try: comptes = json.load(open('comptes.json', encoding='utf-8'))
    except FileNotFoundError: comptes = {}
    comptes[res['compte']] = {'ok': res['ok'], 'le': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')}
    if res['ok'] and 'débranchés' in res['message']: comptes['meditation' if res['compte'] == 'carrousels' else 'carrousels'] = {'ok': False}
    json.dump(comptes, open('comptes.json', 'w', encoding='utf-8'), ensure_ascii=False)
