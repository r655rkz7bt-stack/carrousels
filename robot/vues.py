"""Vues gagnées chaque jour par compte TikTok, pour le widget iPhone : donnees/vues.json. Essai : python robot/vues.py"""

def ajouter(c, jour, vues, abonnes=None):
    """c : un compte de vues.json. « vus » garde le dernier compteur de chaque post, « jours » les vues gagnées par jour."""
    vus = c.get('vus')
    # premier relevé : point de départ, sans compter les anciennes vues comme celles du jour
    gain = 0 if vus is None else sum(max(0, n - vus.get(i, 0)) for i, n in vues.items())
    # un post absent d'une réponse garde son ancien compteur, sinon toutes ses vues seraient recomptées à son retour
    c['vus'] = {**(vus or {}), **{i: max(n, (vus or {}).get(i, 0)) for i, n in vues.items()}}
    jours = c.setdefault('jours', {}); jours[jour] = jours.get(jour, 0) + gain
    if abonnes is not None: c.setdefault('abonnes', {})[jour] = abonnes

if __name__ == '__main__':
    c = {}
    ajouter(c, '1', {'a': 500}); assert c['jours'] == {'1': 0}
    ajouter(c, '1', {'a': 510, 'b': 40}, 12); assert c['jours'] == {'1': 50} and c['abonnes'] == {'1': 12}
    ajouter(c, '2', {'b': 45}); ajouter(c, '2', {'a': 509, 'b': 45}); ajouter(c, '2', {'a': 512}); assert c['jours'] == {'1': 50, '2': 7}
    print('Vues OK')
