"""Code 0 s'il faut un tour du robot des carrousels maintenant : un carrousel à l'heure, « Poster maintenant », ou 30 min sans tour."""
import json, sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

def lire(f, d):
    try: return json.loads(Path(f).read_text('utf-8'))
    except FileNotFoundError: return d

def a_faire(t, posts, decisions, reg, etat):
    valider = reg.get('validation', True)
    du = not reg.get('pause') and any(p['etat'] == 'attente' and (decisions.get(p['id']) == 'maintenant' or datetime.fromisoformat(p['creneau']) <= t
             and (not valider or decisions.get(p['id']) == 'ok')) for p in posts)
    return du or not etat.get('tour') or t - datetime.fromisoformat(etat['tour']) > timedelta(minutes=30)

if __name__ == '__main__':
    t = datetime.now(ZoneInfo('Europe/Paris'))
    sys.exit(0 if a_faire(t, lire('donnees/posts.json', []), lire('decisions.json', {}), lire('reglages.json', {}), lire('donnees/etat.json', {})) else 1)
