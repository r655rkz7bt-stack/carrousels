"""Vérifie les carrousels « photo annotée » sans lancer le robot : seules ses fonctions sont lues, rien n'est envoyé. python robot/test_annotes.py"""
import ast, json, random, re, tempfile
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
R = Path(__file__).resolve().parent.parent
code = ast.parse((R / 'robot/robot.py').read_text('utf-8'))
fonctions = compile(ast.Module([n for n in code.body if isinstance(n, ast.FunctionDef)], []), 'robot.py', 'exec')
lire = lambda f: json.loads((R / f).read_text('utf-8'))
LISTE = lire('robot/annotes.json')
for a in LISTE:
    assert len(a['phrase']) <= 90 and a['legende'].count('#') <= 5 and '#manifestation' in a['legende'], a['id']
    assert {f.stem for f in (R / 'annotes' / a['id']).glob('*.jpg')} == {*map(str, range(1, a['images'] + 1)), 'bande', 'vignette'}, a['id']

def robot(compte):
    e = dict(RACINE=R, COMPTE=compte, random=random, re=re, json=json, Path=Path, datetime=datetime, timedelta=timedelta, posts=[], AUTRES=[], etat={}, decisions={}, messages=[], ignorees=set(),
             RENDUS=Path(tempfile.mkdtemp()), shutil=__import__('shutil'), reg={**{'photos_par_carrousel': 5, 'heures': [], 'frein': True, 'annotes': [], 'themes_coupes': [], 'pause': False}, **lire('reglages.json'), **(lire('reglages-c3.json') if compte else {})})
    exec(fonctions, e)
    e.update(lire=lambda f, d: LISTE if 'annotes' in f else d, lister_images=lambda: (['t'], {'m': list('abcde')}), lire_phrases=lambda: [('p', 'g')], extraire=lambda nom, vers: vers.write_bytes((R / nom).read_bytes()))
    e['creer'] = lambda jour, n, quand, *_: e['posts'].append(dict(id=f'{jour:%y%m%d}-{n}', jour=f'{jour:%F}', n=n, creneau=quand.isoformat(), etat='attente', phrase='p'))
    return e
assert len({a['systeme'] for a in LISTE if a['compte'] == ''}) == 20          # l'essai : 20 systèmes, à tour de rôle
for compte, ordinaires, prevus in (('', 2, 3), ('c3', 0, 0)):
    e = robot(compte); t = datetime(2026, 12, 31, 5, tzinfo=ZoneInfo('Europe/Paris'))
    for _ in range(7):
        e['preparer'](t)
        for p in e['posts']:
            if p['jour'] == f'{t:%F}' and p['etat'] == 'attente': p.update(etat='publie', publie_le=t.isoformat())
        t += timedelta(days=1)
    partis = [p for p in e['posts'] if p['etat'] == 'publie']
    ann = [p['annote'] for p in partis if p.get('annote')]
    assert ann == [a['id'] for a in LISTE if a['compte'] == compte], ann
    premier = [p for p in partis if p['jour'] == '2026-12-31']
    assert sum('annote' not in p for p in premier) == ordinaires and sum('annote' in p for p in premier) == prevus
    assert len(partis) == (35 if not compte else 0), len(partis)     # après la liste : @noirjais reprend ses 5 ordinaires
e = robot(''); t = datetime(2026, 12, 31, 5, tzinfo=ZoneInfo('Europe/Paris')); e['preparer'](t); e['preparer'](t + timedelta(days=3))     # jamais envoyés : ils repassent
assert [p['annote'] for p in e['posts'] if p['etat'] == 'attente' and p.get('annote')][:1] == [LISTE[0]['id']]
print(len(LISTE), 'carrousels annotés OK')
