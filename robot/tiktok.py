"""TikTok : clés, envoi des carrousels en brouillon, suivi. Partagé par robot.py et connexion.py.

La clé d'accès TikTok dure 2 heures et la clé de renouvellement change à chaque usage (180 jours).
Les deux sont rangées ensemble dans le secret TIKTOK du dépôt, sous forme JSON, jamais dans les fichiers publics.
"""
import json, os, subprocess, time, urllib.error, urllib.parse, urllib.request

API = os.environ.get('TIKTOK_API', 'https://open.tiktokapis.com')
CLE_APP = os.environ.get('TIKTOK_CLIENT_KEY', '').strip()
SECRET_APP = os.environ.get('TIKTOK_CLIENT_SECRET', '').strip()
GH = os.environ.get('GH_BIN', 'gh')

# Un secret par compte TikTok. c2 et c3 : comptes de carrousels en plus (TikTok seul). Un compte ne sert jamais à deux rôles.
SECRETS = {'carrousels': 'TIKTOK', 'meditation': 'TIKTOK_MEDITATION', 'c2': 'TIKTOK_C2', 'c3': 'TIKTOK_C3'}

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

def charger(secret='TIKTOK'):
    """Les clés du secret, ou celles rangées plus tôt dans ce même job : un robot qui tourne des heures garde le secret
    de son lancement, et TikTok refuse une clé de renouvellement déjà utilisée."""
    f = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), secret + '.json')
    try: return json.loads(open(f).read() if os.path.exists(f) else os.environ.get(secret) or '{}')
    except ValueError: return {}

def ranger(cles, depot, jeton_github, secret='TIKTOK'):
    """Écrit les clés dans le secret TIKTOK (TIKTOK_MEDITATION pour le compte des méditations). Renvoie vrai si c'est fait."""
    f = os.path.join(os.environ.get('RUNNER_TEMP', '/tmp'), secret + '.json')
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as o: json.dump(cles, o)
    if not jeton_github: return False
    s = subprocess.run([GH, 'secret', 'set', secret, '-R', depot], input=json.dumps(cles), text=True, capture_output=True,
                       env={**os.environ, 'GH_TOKEN': jeton_github})
    return s.returncode == 0

def compte_carrousels(secret='TIKTOK'):
    """open_id du compte rangé dans ce secret (TIKTOK ou TIKTOK_MEDITATION) : les deux comptes ne doivent jamais se mélanger."""
    try: return json.loads(os.environ.get(secret) or '{}').get('open_id')
    except ValueError: return None

def profil(jeton, abonnes=False):
    """Nom du compte ; avec abonnes=True, renvoie (nom, nombre d'abonnés ou None)."""
    champs = 'open_id,display_name' + (',follower_count' if abonnes else '')
    try: u = appel('/v2/user/info/?fields=' + champs, jeton=jeton).get('data', {}).get('user', {})
    except ErreurTikTok:
        if not abonnes: raise
        return profil(jeton), None          # clé faite sans le droit user.info.stats
    nom = u.get('display_name') or u.get('open_id')
    return (nom, u.get('follower_count')) if abonnes else nom

def envoyer_brouillon(jeton, titre, description, images, couverture=0):
    """Envoie les images en brouillon : TikTok prévient dans la boîte de réception, on choisit le son et on publie."""
    rep = appel('/v2/post/publish/content/init/', jeton=jeton, corps={
        'media_type': 'PHOTO', 'post_mode': 'MEDIA_UPLOAD',
        'post_info': {'title': titre[:90], 'description': description[:4000]},
        'source_info': {'source': 'PULL_FROM_URL', 'photo_images': images[:35], 'photo_cover_index': couverture}})
    pid = rep.get('data', {}).get('publish_id')
    if not pid: raise ErreurTikTok('TikTok n’a pas renvoyé de numéro d’envoi.')
    return pid

def envoyer_video(jeton, chemin):
    """Envoie une vidéo MP4 en brouillon dans la boîte TikTok (la légende s'écrit dans TikTok). 5 brouillons en attente au plus par 24 h."""
    taille = os.path.getsize(chemin)
    # un seul morceau jusqu'à 64 Mo (règle TikTok) ; une méditation d'une minute en fait environ 25
    if taille > 64 * 1024 * 1024: raise ErreurTikTok(f'Vidéo trop lourde pour un seul envoi ({taille // 1048576} Mo).')
    rep = appel('/v2/post/publish/inbox/video/init/', jeton=jeton, corps={
        'source_info': {'source': 'FILE_UPLOAD', 'video_size': taille, 'chunk_size': taille, 'total_chunk_count': 1}}).get('data', {})
    if not rep.get('upload_url'): raise ErreurTikTok('TikTok n’a pas donné d’adresse d’envoi.')
    with open(chemin, 'rb') as f: octets = f.read()
    req = urllib.request.Request(rep['upload_url'], data=octets, method='PUT', headers={
        'Content-Type': 'video/mp4', 'Content-Length': str(taille), 'Content-Range': f'bytes 0-{taille - 1}/{taille}'})
    try: urllib.request.urlopen(req, timeout=600).close()
    except urllib.error.HTTPError as e: raise ErreurTikTok(f'TikTok refuse la vidéo ({e.code}).') from None
    except (urllib.error.URLError, TimeoutError) as e: raise ErreurTikTok(f'Envoi de la vidéo coupé ({type(e).__name__}).') from None
    return rep['publish_id']

def statut(jeton, publish_id):
    """(statut, raison d'échec, numéros des posts publiés : connus seulement après la modération de TikTok)."""
    d = appel('/v2/post/publish/status/fetch/', jeton=jeton, corps={'publish_id': publish_id}).get('data', {})
    return d.get('status'), d.get('fail_reason'), [str(i) for i in d.get('publicaly_available_post_id') or []]

def chiffres(jeton, ids):
    """Vues, likes, commentaires et partages des posts donnés (droit video.list). {numéro: {...}}"""
    sortie = {}
    for i in range(0, len(ids), 20):            # 20 numéros au plus par demande
        r = appel('/v2/video/query/?fields=id,view_count,like_count,comment_count,share_count', jeton=jeton, corps={'filters': {'video_ids': ids[i:i + 20]}})
        for v in r.get('data', {}).get('videos', []):
            sortie[str(v['id'])] = {'vues': v.get('view_count', 0), 'likes': v.get('like_count', 0), 'commentaires': v.get('comment_count', 0), 'partages': v.get('share_count', 0)}
    return sortie

def toutes_les_vues(jeton):
    """Vues de chaque vidéo publique du compte, postées à la main comprises (droit video.list). {numéro: vues}"""
    sortie, corps = {}, {'max_count': 20}
    while True:
        d = appel('/v2/video/list/?fields=id,view_count', jeton=jeton, corps=corps).get('data', {})
        sortie.update({str(v['id']): v.get('view_count', 0) for v in d.get('videos', [])})
        if not d.get('has_more') or not d.get('videos'): return sortie
        corps['cursor'] = d['cursor']

# Pour reconnaître le compte d'un coup d'œil : une couleur (carré en tête du titre) et un nom par compte
MARQUES = {'carrousels': ('red_square', '@noirjais'), 'meditation': ('purple_square', '@manifestyourjais'),
           'c2': ('blue_square', 'Anglais'), 'c3': ('green_square', 'Carrousels 3')}

def prevenir(sujet, titre, texte, lien=None, compte=None):
    """Notification sur le téléphone par ntfy.sh (appli gratuite, sans compte). Le sujet est secret : qui le connaît reçoit les messages."""
    if not sujet: return
    tag, nom = MARQUES.get(compte, ('tiger', ''))
    if nom: titre = f'{nom.upper()} · {titre}'
    if nom.startswith('@') and lien == 'https://www.tiktok.com/': lien += nom
    corps = {'topic': sujet, 'title': titre, 'message': texte, 'tags': [tag], **({'click': lien} if lien else {})}
    try: urllib.request.urlopen(urllib.request.Request(os.environ.get('NTFY', 'https://ntfy.sh'), data=json.dumps(corps).encode(), headers={'Content-Type': 'application/json'}), timeout=20)
    except OSError: pass                        # une notification ratée ne doit pas bloquer le robot
