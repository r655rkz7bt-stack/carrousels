"""Les textes des hypnoses sont bons, ceux à date fixe prennent leur créneau, et la garde contre les éclairs marche : python robot/test_dates.py"""
import sys;sys.path.insert(0,__file__.rsplit("/",1)[0] if "/" in __file__ else ".")
import manifestation as m
from datetime import datetime
D=m.lire(m.MF/'dates.json',{})
for k,v in D.items():
    t=datetime.strptime(k,'%Y-%m-%d %H:%M').replace(tzinfo=m.PARIS); assert m.du_jour(t,'meditation'),m.defauts(v); assert m.du_jour(t,'c2') is None
    assert m.creneau(t)==(t,'meditation',t.isoformat()),m.creneau(t)
for v in [*D.values(),*m.banque()]:
    assert not m.defauts(v),(v['titre'],m.defauts(v)); assert not [l for l in v['phrases'] if m.FUTUR.search(l)],v['phrases']
    assert 'anifest' in v['phrases'][0] and '🐅' in m.signer(v)['legende'] and v['legende'].count('#')<=5,v['titre']
assert m.du_jour(datetime(2027,1,1,21,30),'meditation') is None
assert m.eclairs([.1,.9]*8)>3 and m.eclairs([.1,.2,.4,.6,.8,.6,.4,.2]*3)<=3
print(len(D),'textes à date,',len(m.banque()),'en banque')
