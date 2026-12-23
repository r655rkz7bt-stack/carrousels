"""Supprime les images en double dans images/ (même fichier, ou même image réenregistrée) et prévient par ntfy.
Garde celle du dossier tigres/ si l'une y est, sinon la première par ordre de nom. --essai : liste sans rien supprimer."""
import io, itertools, os, subprocess, sys
from PIL import Image, ImageOps
import pillow_heif
pillow_heif.register_heif_opener()

EXT = ('.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif')

def empreinte(octets):
    """dHash 64 bits + vignette 32×32 en gris, pour comparer deux images quel que soit leur format."""
    im = Image.open(io.BytesIO(octets)); im.draft('L', (256, 256))
    im = ImageOps.exif_transpose(im).convert('L')
    p = im.resize((9, 8)).tobytes()
    h = sum(1 << i for i in range(64) if p[(i // 8) * 9 + i % 8] > p[(i // 8) * 9 + i % 8 + 1])
    return h, im.resize((32, 32)).tobytes()

def pareilles(a, b):
    # seuils mesurés sur le dépôt : vrais doublons ≤ 7, images différentes ≥ 17 (écart moyen sur 255)
    return bin(a[0] ^ b[0]).count('1') <= 4 and sum(abs(x - y) for x, y in zip(a[1], b[1])) / 1024 < 10

def garder_en_premier(n): return (not n.startswith('images/tigres/'), n)

def doublons(images):
    """images : {nom: (sha du fichier, empreinte)} → liste des noms à supprimer."""
    noms = sorted(images, key=garder_en_premier); jetes = set()
    for a, b in itertools.combinations(noms, 2):
        if a in jetes or b in jetes: continue
        if images[a][0] == images[b][0] or pareilles(images[a][1], images[b][1]): jetes.add(b)
    return sorted(jetes)

# Recadrage ou filtre de couleur (23/12, demandé par Etienne) : même photo, pixels différents. On compare des points
# caractéristiques (ORB) après égalisation de la lumière ; une similitude (déplacement, échelle, rotation) doit en relier
# beaucoup. Mesuré sur le dépôt : mêmes photos ≥ 41 points reliés (bateau tourné et recoloré), photos différentes ≤ 20.
SEUIL_ORB = 32
def points(octets):
    import cv2, numpy as np
    im = Image.open(io.BytesIO(octets)); taille = im.size; im.draft('L', (1200, 1200))
    a = np.asarray(ImageOps.exif_transpose(im).convert('L')); k = 600 / max(a.shape)
    a = cv2.equalizeHist(cv2.resize(a, None, fx=k, fy=k))
    kp, d = cv2.ORB_create(1500).detectAndCompute(a, None)
    return taille[0] * taille[1], np.float32([x.pt for x in kp]) if kp else None, d

def meme_photo(a, b):
    import cv2, numpy as np
    if a[2] is None or b[2] is None or len(a[2]) < 10 or len(b[2]) < 10: return False
    m = [x[0] for x in cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(a[2], b[2], k=2) if len(x) == 2 and x[0].distance < .75 * x[1].distance]
    if len(m) < SEUIL_ORB: return False
    _, ok = cv2.estimateAffinePartial2D(a[1][[x.queryIdx for x in m]], b[1][[x.trainIdx for x in m]], method=cv2.RANSAC, ransacReprojThreshold=5)
    return ok is not None and int(ok.sum()) >= SEUIL_ORB

def recadrees(pts, neuves):
    """pts : {nom: points()} ; neuves : images à comparer à toutes les autres → noms à supprimer (on garde la plus grande)."""
    jetes = set()
    for a in neuves:
        for b in sorted(pts):
            if a == b or a in jetes or b in jetes or not meme_photo(pts[a], pts[b]): continue
            jetes.add(min((a, b), key=lambda n: (pts[n][0], not garder_en_premier(n)[0], n)))
    return sorted(jetes)

def main():
    lignes = subprocess.run(['git', '-c', 'core.quotepath=off', 'ls-tree', '-r', '-z', 'HEAD', 'images/'], capture_output=True, text=True, check=True).stdout.split('\0')
    images, octets_de = {}, {}
    for l in filter(None, lignes):
        info, nom = l.split('\t', 1); sha = info.split()[2]
        if not nom.lower().endswith(EXT): continue
        octets = subprocess.run(['git', 'cat-file', 'blob', sha], capture_output=True, check=True).stdout
        try: images[nom] = (sha, empreinte(octets)); octets_de[nom] = octets
        except Exception as e: print(f'Illisible, gardée : {nom} ({e})')
    jetes = doublons(images)
    # les images arrivées depuis le passage précédent (ou toutes avec --tout) sont comparées à toutes les autres
    neuves = set(subprocess.run(['git', '-c', 'core.quotepath=off', 'diff', '--name-only', '--diff-filter=AM', 'HEAD~1', 'HEAD', '--', 'images/'], capture_output=True, text=True).stdout.split('\n'))
    restent = [n for n in images if n not in jetes]
    pts = {n: points(octets_de[n]) for n in restent}
    jetes += recadrees(pts, [n for n in restent if '--tout' in sys.argv or n in neuves])
    print('\n'.join(jetes) or 'Aucun doublon.')
    if not jetes or '--essai' in sys.argv: return
    subprocess.run(['git', 'rm', '-q', '--sparse', '--', *jetes], check=True)
    sys.path.insert(0, os.path.dirname(__file__)); import tiktok
    tiktok.prevenir(os.environ.get('NTFY_TOPIC'), 'Images en double supprimées', f'{len(jetes)} : ' + ', '.join(n.split('/')[-1] for n in jetes))

if __name__ == '__main__':
    if '--test' in sys.argv:
        e = lambda h, v: (h, bytes([v]) * 1024)
        im = {'images/photos/a.jpg': ('1', e(0, 10)), 'images/tigres/a.JPG': ('1', e(5, 99)), 'images/photos/b.jpg': ('2', e(1, 12)),
              'images/photos/c.jpg': ('3', e(0b111, 10)), 'images/photos/d.jpg': ('4', e(0, 40))}
        assert doublons(im) == ['images/photos/a.jpg', 'images/photos/c.jpg'], doublons(im); print('ok')
    else: main()
