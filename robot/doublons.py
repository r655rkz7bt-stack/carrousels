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

def main():
    lignes = subprocess.run(['git', '-c', 'core.quotepath=off', 'ls-tree', '-r', '-z', 'HEAD', 'images/'], capture_output=True, text=True, check=True).stdout.split('\0')
    images = {}
    for l in filter(None, lignes):
        info, nom = l.split('\t', 1); sha = info.split()[2]
        if not nom.lower().endswith(EXT): continue
        octets = subprocess.run(['git', 'cat-file', 'blob', sha], capture_output=True, check=True).stdout
        try: images[nom] = (sha, empreinte(octets))
        except Exception as e: print(f'Illisible, gardée : {nom} ({e})')
    jetes = doublons(images)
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
