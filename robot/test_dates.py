"""Les textes à date fixe sont bons et prennent leur créneau : python robot/test_dates.py"""
import sys;sys.path.insert(0,__file__.rsplit("/",1)[0] if "/" in __file__ else ".")
import manifestation as m
from datetime import datetime
D=m.lire(m.MF/'dates.json',{})
for k,v in D.items():
    t=datetime.strptime(k,'%Y-%m-%d %H:%M').replace(tzinfo=m.PARIS); s=m.du_jour(t,'meditation'); assert s,m.defauts(v); assert m.du_jour(t,'c2') is None
    assert not [l for l in v['lignes'] if m.FUTUR.search(l)],v['lignes']
    assert len(v['images']['choix'])==13 and all((m.PHOTOS/f).is_file() for f in v['images']['choix'])
    print(k,len(v['souhait']),len(v['lignes']),max(len(l.split()) for l in v['lignes']),m.signer(v)['legende'])
    assert m.creneau(t)==(t,'meditation',t.isoformat()),m.creneau(t)
A=m.lire(m.MF/'accroches.json',{}); assert all(A[v['souhait']].endswith(' ?') for v in [*D.values(),*m.banque()])   # chaque souhait a son accroche
assert m.du_jour(datetime(2027,1,1,21,30),'meditation') is None
