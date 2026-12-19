"""Code 0 s'il faut un tour du robot des carrousels maintenant : un carrousel à l'heure, « Poster maintenant », ou 30 min sans tour."""
import json, os, sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

def lire(f, d):
    try: return json.loads(Path(f).read_text('utf-8'))
    except FileNotFoundError: return d

def a_faire(t, posts, decisions, reg, etat):
    valider = reg.get('validation', True)
    dernier = datetime.fromisoformat(etat['tour']) if etat.get('tour') else None
    # un carrousel devenu dû depuis le dernier tour ; s'il n'a pas pu partir, il est réessayé au tour suivant (30 min), pas toutes les 2 min
    du = not reg.get('pause') and any(p['etat'] == 'attente' and (decisions.get(p['id']) == 'maintenant' or (not dernier or datetime.fromisoformat(p['creneau']) > dernier) and datetime.fromisoformat(p['creneau']) <= t
             and (not valider or decisions.get(p['id']) == 'ok')) for p in posts)
    return du or not etat.get('tour') or t - datetime.fromisoformat(etat['tour']) > timedelta(minutes=30)

if __name__ == '__main__':
    t, c = datetime.now(ZoneInfo('Europe/Paris')), os.environ.get('COMPTE', '')   # c2, c3 : comptes TikTok en plus
    d, reg = f'donnees-{c}' if c else 'donnees', {**lire('reglages.json', {}), **(lire(f'reglages-{c}.json', {}) if c else {})}
    sys.exit(0 if a_faire(t, lire(f'{d}/posts.json', []), lire('decisions.json', {}), reg, lire(f'{d}/etat.json', {})) else 1)
