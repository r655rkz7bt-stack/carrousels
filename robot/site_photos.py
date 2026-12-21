"""Prépare la banque de photos du site manifest : toutes les images de images/ (photos et tigres), sans doublons,
recadrées en 280×336 et rangées par couleur (chaque photo ressemble à la précédente), groupées par 8 dans
docs/site/bandes/NN.jpg, plus docs/site/photos.json ({"n": nombre de photos, "par": 8}). Le site lit ces fichiers."""
import glob, hashlib, json, os, sys
import numpy as np
from PIL import Image, ImageOps
sys.path.insert(0, os.path.dirname(__file__))
from doublons import EXT, empreinte, doublons

PAR, L, H, SORTIE = 8, 280, 336, 'docs/site'

def lab(rgb):
    c = rgb / 255.; c = np.where(c > .04045, ((c + .055) / 1.055) ** 2.4, c / 12.92)
    x, y, z = (c @ np.array([[.4124, .3576, .1805], [.2126, .7152, .0722], [.0193, .1192, .9505]]).T / np.array([.9505, 1, 1.089])).T
    f = lambda t: np.where(t > .008856, np.cbrt(t), 7.787 * t + 16 / 116)
    return np.stack([116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))], -1)

def ordre_couleur(cols):
    """Part de la photo la plus sombre, puis va toujours à la plus proche en couleur (Lab moyen)."""
    reste = list(range(len(cols))); i = int(np.argmin(cols[:, 0])); o = [i]; reste.remove(i)
    while reste:
        r = np.array(reste); j = int(r[np.argmin(((cols[r] - cols[o[-1]]) ** 2).sum(1))]); o.append(j); reste.remove(j)
    return o

def main():
    noms = sorted(n for n in glob.glob('images/**/*', recursive=True) if n.lower().endswith(EXT))
    infos = {}
    for n in noms:
        b = open(n, 'rb').read()
        try: infos[n] = (hashlib.sha1(b).hexdigest(), empreinte(b))
        except Exception: print('illisible :', n)
    jetes = set(doublons(infos)); ims, cols = [], []
    for n in sorted(set(infos) - jetes):
        im = ImageOps.fit(ImageOps.exif_transpose(Image.open(n)).convert('RGB'), (L, H), Image.LANCZOS)
        ims.append(im); cols.append(lab(np.asarray(im.resize((8, 10)), np.float64).reshape(-1, 3)).mean(0))
    o = ordre_couleur(np.array(cols))
    os.makedirs(SORTIE + '/bandes', exist_ok=True)
    for f in glob.glob(SORTIE + '/bandes/*.jpg'): os.remove(f)
    for k in range(0, len(o), PAR):
        b = Image.new('RGB', (L, H * PAR), 'white')
        for j, i in enumerate(o[k:k + PAR]): b.paste(ims[i], (0, H * j))
        b.save(f'{SORTIE}/bandes/{k // PAR:02d}.jpg', quality=82, optimize=True)
    json.dump({'n': len(o), 'par': PAR}, open(SORTIE + '/photos.json', 'w'))
    print(len(o), 'photos,', -(-len(o) // PAR), 'bandes')

if __name__ == '__main__':
    assert ordre_couleur(np.array([[50., 0, 0], [10, 0, 0], [30, 0, 0]])) == [1, 2, 0]
    main()
