"""Les rappels des vidéos YouTube sur le téléphone (ntfy), d'après youtube/rythme.json (jours : 1 = lundi, 7 = dimanche ; heures de Paris).

La veille : lancer la vidéo. Le jour même : la poster.
Chaque passage confie à ntfy les rappels des 30 prochaines heures, et ntfy les envoie à l'heure juste : un passage GitHub en retard ou sauté ne se voit pas.
sequence_id : le même rappel confié deux fois remplace le premier, il n'arrive qu'une fois.

python youtube/rappels.py               : confie les rappels (secret NTFY_TOPIC)
python youtube/rappels.py --verifier    : le calendrier, sans rien envoyer
"""
import json, os, sys, time, urllib.request
from datetime import date, datetime, time as heure, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

PARIS = ZoneInfo('Europe/Paris')
PAGE = 'https://r655rkz7bt-stack.github.io/carrousels/?youtube'
TEXTES = {'preparer': ('Vidéo de demain à préparer', 'Colle un texte dans l’onglet YouTube et lance-la : GitHub met jusqu’à 3 heures. Déjà prête ? Rien à faire.'),
          'poster': ('Vidéo YouTube à poster', 'Télécharge la vidéo et sa miniature, puis copie le titre et la description.')}


def jour_de_video(r, j):
    p = [p for p in r['paliers'] if date.fromisoformat(p['des']) <= j]
    return bool(p) and j.isoweekday() in max(p, key=lambda p: p['des'])['jours']

def rappels(r, maintenant, heures=30):
    """[(identifiant, moment, sorte)] des prochaines heures."""
    out = []
    for n in range(4):
        j = maintenant.date() + timedelta(n)
        if r.get('pause') or not jour_de_video(r, j): continue
        for sorte, k in (('preparer', j - timedelta(1)), ('poster', j)):
            t = datetime.combine(k, heure.fromisoformat(r[sorte]), PARIS)
            if maintenant + timedelta(minutes=1) < t <= maintenant + timedelta(hours=heures): out.append((f'yt-{sorte}-{j}', t, sorte))
    return out

def confier(sujet, cle, t, sorte):
    titre, texte = TEXTES[sorte]
    corps = {'topic': sujet, 'title': f'YOUTUBE · {titre}', 'message': texte, 'tags': ['tv'], 'click': PAGE, 'delay': str(int(t.timestamp())), 'sequence_id': cle}
    for essai in range(5):          # l'adresse des serveurs GitHub est partagée : ntfy la refuse parfois (429)
        try: urllib.request.urlopen(urllib.request.Request(os.environ.get('NTFY', 'https://ntfy.sh'), json.dumps(corps).encode(), {'Content-Type': 'application/json'}), timeout=20); return
        except OSError as e: print(f'essai {essai + 1} : {e}', flush=True); time.sleep(20 * (essai + 1))
    sys.exit('ntfy refuse le rappel : le prochain passage réessaiera')


if __name__ == '__main__':
    r = json.loads((Path(__file__).parent / 'rythme.json').read_text())
    if '--verifier' in sys.argv:
        par_semaine = lambda d: sum(jour_de_video(r, date.fromisoformat(d) + timedelta(n)) for n in range(7))
        assert not jour_de_video(r, date(2026, 12, 27)) and jour_de_video(r, date(2026, 12, 30))
        # toutes les 12 h pendant 60 jours : chaque rappel est confié au moins deux fois, à la bonne heure de Paris (changement d'heure compris)
        vus, m = {}, datetime(2026, 12, 28, 6, tzinfo=PARIS)
        for n in range(240):
            for cle, t, s in rappels(r, m + timedelta(hours=12 * n)): vus.setdefault(cle, []).append(t)
        assert all(len(set(v)) == 1 and v[0].strftime('%H:%M') == r[c.split('-')[1]] for c, v in vus.items()) and all(len(v) > 1 for v in list(vus.values())[:-4])
        assert not rappels({**r, 'pause': True}, m)
        print(par_semaine('2026-12-30'), par_semaine('2027-01-13'), par_semaine('2027-01-27'), 'par semaine ; prochain :', *rappels(r, m, 60)[0][1:])
    elif not os.environ.get('NTFY_TOPIC', '').strip(): sys.exit('NTFY_TOPIC manquant')
    else:
        for x in rappels(r, datetime.now(PARIS)): confier(os.environ['NTFY_TOPIC'].strip(), *x); print('confié :', x[0], x[1])
