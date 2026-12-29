"""Les textes des hypnoses sont bons, un créneau ouvre l'export muet sans fabriquer de vidéo, et la garde contre les éclairs marche : python robot/test_dates.py"""
import sys;sys.path.insert(0,__file__.rsplit("/",1)[0] if "/" in __file__ else ".")
import manifestation as m
from datetime import datetime
m.reg['pause']=False
D=m.lire(m.MF/'dates.json',{})
for v in [*D.values(),*m.banque()]:
    assert not m.defauts(v),(v['titre'],m.defauts(v)); assert not [l for l in v['phrases'] if m.FUTUR.search(l)],v['phrases']
    assert 'anifest' in v['phrases'][0] and '🐅' in m.signer(v)['legende'] and v['legende'].count('#')<=5,v['titre']
en=m.banque(m.ANGLAIS)
for v in en:
    assert not m.defauts(v),(v['titre'],m.defauts(v)); assert "It's decided 🐅 #manifestation" in m.signer(v,m.ANGLAIS)['legende'] and v['legende'].count('#')<=5,v['titre']
m.reg['heures'],m.etat['faites']=[],[]          # @manifestyourjais passe d'abord, et les créneaux déjà faits sont sautés
for hm in m.lire(m.RACINE/'reglages-c2.json',{})['hypnose']:
    t=datetime.strptime('2026-12-28 '+hm,'%Y-%m-%d %H:%M').replace(tzinfo=m.PARIS); assert m.creneau(t)==(t,'c2',t.isoformat()+'|c2'),m.creneau(t)
m.etat['faites']=[{'creneau':t.isoformat()+'|c2','a_prevenir':True}]; assert m.a_prevenir(t) and not m.a_prevenir(t.replace(hour=0))
assert m.eclairs([.1,.9]*8)>3 and m.eclairs([.1,.2,.4,.6,.8,.6,.4,.2]*3)<=3
m.ecrire_etat=m.prevenir_pretes=lambda:None; m.demande=lambda x:(None,None)
t=datetime(2026,12,29,13,30,tzinfo=m.PARIS); m.reg['heures']=['13:30']; assert m.creneau(t)==(t,'meditation',t.isoformat()),m.creneau(t)
m.creneau=lambda x,c=(t,'meditation',t.isoformat()):c; m.fabriquer=None; m.tour()          # fabriquer=None : une vidéo fabriquée ferait échouer le test
f=m.etat['faites'][-1]; assert f['compte']=='meditation' and f['a_prevenir'] and 'fichier' not in f,f
print(len(D),'textes à date,',len(m.banque()),'en banque,',len(en),'en anglais')
