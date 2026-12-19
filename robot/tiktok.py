"""TikTok : clés, envoi des carrousels en brouillon, suivi. Partagé par robot.py et connexion.py.

La clé d'accès TikTok dure 2 heures et la clé de renouvellement change à chaque usage (180 jours).
Les deux sont rangées ensemble dans le secret TIKTOK du dépôt, sous forme JSON, jamais dans les fichiers publics.
"""
import json, os, subprocess, time, urllib.error, urllib.parse, urllib.request

API = os.environ.get('TIKTOK_API', 'https://open.tiktokapis.com')
CLE_APP = os.environ.get('TIKTOK_CLIENT_KEY', '').strip()
SECRET_APP = os.environ.get('TIKTOK_CLIENT_SECRET', '').strip()
GH = os.environ.get('GH_BIN', 'gh')

class ErreurTikTok(RuntimeError): pass

def _cacher(texte, *valeurs):
    for v in (SECRET_APP, *valeurs):
        if v and len(str(v)) > 12: texte = texte.replace(str(v), '***')
    return texte

def appel(chemin, jeton=None, corps=None, formulaire=None, cacher=()):
    entetes, donnees = {}, None
    if jeton: entetes['Authorization'] = 'Bearer ' + jeton
    if formulaire is not None:
        donnees = urllib.parse.urlencode(formulaire).encode(); entetes['Content-Type'] = 'application/x-www-form-urlencoded'
    elif corps is not None:
        donnees = json.dumps(corps).encode(); entetes['Content-Type'] = 'application/json; charset=UTF-8'
    req = urllib.request.Request(API + chemin, data=donnees, headers=entetes, method='POST' if donnees is not None else 'GET')
    try:
        with urllib.request.urlopen(req, timeout=60) as r: rep = json.load(r)
    except urllib.error.HTTPError as e:
        try: rep = json.load(e)
        except ValueError: raise ErreurTikTok(f'TikTok répond {e.code}.') from None
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErreurTikTok(f'TikTok ne répond pas ({type(e).__name__}).') from None
    err = rep.get('error')
    if isinstance(err, dict) and err.get('code') not in (None, 'ok'):
        raise ErreurTikTok(_cacher(f"{err.get('code')} : {err.get('message', '')}".strip(' :'), jeton, *cacher)[:300])
    if isinstance(err, str) and err:            # réponses OAuth : {"error": "...", "error_description": "..."}
        raise ErreurTikTok(_cacher(f"{err} : {rep.get('error_description', '')}".strip(' :'), *cacher)[:300])
    return rep

def _cles(rep):
    if not rep.get('access_token'): raise ErreurTikTok('TikTok n’a pas donné de clé.')
    print(f"::add-mask::{rep['access_token']}"); print(f"::add-mask::{rep.get('refresh_token', '')}")
    maintenant = int(time.time())
    return {'acces': rep['access_token'], 'acces_fin': maintenant + int(rep.get('expires_in', 7200)),
            'renouv': rep['refresh_token'], 'renouv_fin': maintenant + int(rep.get('refresh_expires_in', 15552000)),
            'open_id': rep.get('open_id'), 'scope': rep.get('scope', '')}

def echanger_code(code, retour):
    """Code renvoyé à la page de contrôle → clés."""
    return _cles(appel('/v2/oauth/token/', cacher=(code,), formulaire={'client_key': CLE_APP, 'client_secret': SECRET_APP, 'code': code,
                                                                     'grant_type': 'authorization_code', 'redirect_uri': retour}))

def renouveler(cles):
    return _cles(appel('/v2/oauth/token/', cacher=(cles['renouv'],), formulaire={'client_key': CLE_APP, 'client_secret': SECRET_APP,
                                                                                'grant_type': 'refresh_token', 'refresh_token': cles['renouv']}))

def ranger(cles, depot, jeton_github):
    """Écrit les clés dans le secret TIKTOK. Renvoie vrai si c'est fait."""
    if not jeton_github: return False
    s = subprocess.run([GH, 'secret', 'set', 'TIKTOK', '-R', depot], input=json.dumps(cles), text=True, capture_output=True,
                       env={**os.environ, 'GH_TOKEN': jeton_github})
    return s.returncode == 0

def profil(jeton):
    u = appel('/v2/user/info/?fields=open_id,display_name', jeton=jeton).get('data', {}).get('user', {})
    return u.get('display_name') or u.get('open_id')

def envoyer_brouillon(jeton, titre, description, images, couverture=0):
    """Envoie les images en brouillon : TikTok prévient dans la boîte de réception, on choisit le son et on publie."""
    rep = appel('/v2/post/publish/content/init/', jeton=jeton, corps={
        'media_type': 'PHOTO', 'post_mode': 'MEDIA_UPLOAD',
        'post_info': {'title': titre[:90], 'description': description[:4000]},
        'source_info': {'source': 'PULL_FROM_URL', 'photo_images': images[:35], 'photo_cover_index': couverture}})
    pid = rep.get('data', {}).get('publish_id')
    if not pid: raise ErreurTikTok('TikTok n’a pas renvoyé de numéro d’envoi.')
    return pid

def statut(jeton, publish_id):
    d = appel('/v2/post/publish/status/fetch/', jeton=jeton, corps={'publish_id': publish_id}).get('data', {})
    return d.get('status'), d.get('fail_reason')
