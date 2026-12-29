# Studio images : même traitement que le montage vidéo, une image finie par photo.
import filecmp
import io
import random
import shutil
import numpy as np
import cv2
from PIL import Image, ImageEnhance, ImageOps
import pillow_heif

pillow_heif.register_heif_opener()

EXPORT_4K = True      # Passe l'arrière-plan à 2160 px de large s'il est plus petit
JPEG_QUALITY = 96     # Qualité des images exportées

# ---------- Fonctions reprises à l'identique du montage vidéo ----------

def has_enough_grain(img_gray):
    """Détecte si la photo possède déjà du grain ou une texture marquée."""
    laplacian_var = cv2.Laplacian(img_gray, cv2.CV_64F).var()
    return laplacian_var > 450

def add_organic_grain(pil_img, intensity):
    """Ajoute un grain argentique fin calibré à la haute résolution."""
    img_arr = np.array(pil_img, dtype=np.float32)
    h, w, c = img_arr.shape
    
    noise = np.random.normal(0, intensity, (h, w, 1))
    color_noise = np.random.normal(0, intensity * 0.20, (h, w, c))
    
    noisy_img = np.clip(img_arr + noise + color_noise, 0, 255).astype(np.uint8)
    return Image.fromarray(noisy_img)

STYLES = ('bw_high_contrast', 'bw_soft_film', 'moody_desaturated', 'warm_vintage_dark', 'cool_editorial')

def adapt_colorimetry_for_dark_bg(pil_img, style):
    """Adapte la colorimétrie au fond sombre avec des variations subtiles par photo."""
    gray = np.array(pil_img.convert('L'))
    mean_brightness = np.mean(gray)
    already_dark = mean_brightness < 85
    
    
    img = pil_img.copy()
    
    if style == 'bw_high_contrast':
        img = ImageOps.grayscale(img).convert('RGB')
        img = ImageEnhance.Contrast(img).enhance(random.uniform(1.25, 1.50))
        if not already_dark:
            img = ImageEnhance.Brightness(img).enhance(random.uniform(0.76, 0.90))
            
    elif style == 'bw_soft_film':
        img = ImageOps.grayscale(img).convert('RGB')
        img = ImageEnhance.Contrast(img).enhance(random.uniform(1.08, 1.25))
        if not already_dark:
            img = ImageEnhance.Brightness(img).enhance(random.uniform(0.80, 0.92))
            
    elif style == 'moody_desaturated':
        img = ImageEnhance.Color(img).enhance(random.uniform(0.38, 0.65))
        img = ImageEnhance.Contrast(img).enhance(random.uniform(1.15, 1.35))
        if not already_dark:
            img = ImageEnhance.Brightness(img).enhance(random.uniform(0.74, 0.88))
            
    elif style == 'warm_vintage_dark':
        img = ImageEnhance.Color(img).enhance(random.uniform(0.55, 0.80))
        r, g, b = img.split()
        r = r.point(lambda i: min(255, int(i * 1.04)))
        b = b.point(lambda i: int(i * 0.92))
        img = Image.merge('RGB', (r, g, b))
        img = ImageEnhance.Contrast(img).enhance(random.uniform(1.12, 1.30))
        if not already_dark:
            img = ImageEnhance.Brightness(img).enhance(random.uniform(0.76, 0.88))
            
    elif style == 'cool_editorial':
        img = ImageEnhance.Color(img).enhance(random.uniform(0.45, 0.70))
        r, g, b = img.split()
        r = r.point(lambda i: int(i * 0.93))
        b = b.point(lambda i: min(255, int(i * 1.05)))
        img = Image.merge('RGB', (r, g, b))
        img = ImageEnhance.Contrast(img).enhance(random.uniform(1.18, 1.38))
        if not already_dark:
            img = ImageEnhance.Brightness(img).enhance(random.uniform(0.76, 0.88))
            
    return img

# ---------- Arrière-plan : mêmes règles que le montage vidéo ----------

def prepare_background(path):
    bg = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
    if EXPORT_4K and bg.width < 2160:
        new_h = int(bg.height * 2160 / bg.width)
        return bg.resize((2160, new_h + new_h % 2), Image.Resampling.LANCZOS)
    w, h = bg.size
    if w % 2 or h % 2:
        bg = bg.resize((w - w % 2, h - h % 2), Image.Resampling.LANCZOS)
    return bg

# ---------- Une photo -> une image finie ----------

def make_image(photo_path, background, style):
    bg_w, bg_h = background.size
    img = ImageOps.exif_transpose(Image.open(photo_path)).convert('RGB')
    img = adapt_colorimetry_for_dark_bg(img, style)

    # Photo entière, sans recadrage : elle garde ses proportions et tient dans l'arrière-plan
    ratio = random.uniform(0.76, 0.86) * TAILLE
    scale = min(bg_w * ratio / img.width, min(bg_h, bg_w * 5 / 4) * ratio / img.height)   # même taille qu'en 4:5, sur un fond plus haut
    target_w, target_h = round(img.width * scale), round(img.height * scale)
    img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)

    if not has_enough_grain(np.array(img.convert('L'))):
        img = add_organic_grain(img, random.uniform(11.0, 22.0))

    final = background.copy()
    final.paste(img, (int((bg_w - target_w) / 2), int((bg_h - target_h) / 2)))
    return final

def to_jpeg(img, quality=JPEG_QUALITY):
    out = io.BytesIO()
    img.save(out, format='JPEG', quality=quality, subsampling=0)
    return out.getvalue()

# Carrousels : image 1 = tigre + phrase manuscrite, images 2 à 6 = photos traitées par le studio.
import math
import os
from PIL import ImageDraw, ImageFont, ImageFilter

SLIDE_W, SLIDE_H = 1080, 1920          # 9:16, format vertical de TikTok
CADRE_H = 1350                         # hauteur de l'ancien format 4:5, qui garde la taille des images
TAILLE = .93                           # images 7 % plus petites qu'en 4:5, sur le fond 9:16
ICI = os.path.dirname(os.path.abspath(__file__))
FONT_PATH = os.path.join(ICI, 'police.ttf')
DEFAULT_BG = os.path.join(ICI, 'fond.jpg')
VARIANTS = {'O': 'O\ue001\ue002', 'E': 'E\ue003', 'T': 'T\ue004', 'M': 'M\ue005'}

def split_phrase(text):
    """Coupe la phrase en 1 à 4 lignes équilibrées."""
    words = text.upper().split()
    total = len(' '.join(words))
    count = min(len(words), 1 if total <= 11 else 2 if total <= 30 else 3 if total <= 48 else 4)
    best = None
    def walk(start, left, lines):
        nonlocal best
        if left == 1:
            lines = lines + [' '.join(words[start:])]
            score = max(map(len, lines)) * 2 - min(map(len, lines))
            if best is None or score < best[0]: best = (score, lines)
            return
        for end in range(start + 1, len(words) - left + 2):
            walk(end, left - 1, lines + [' '.join(words[start:end])])
    walk(0, count, [])
    return best[1]

def text_mask(lines, size):
    """Dessine la phrase en blanc sur noir : lignes décalées, lettres répétées légèrement différentes."""
    font = ImageFont.truetype(FONT_PATH, round(size))
    seen, rows = {}, []
    for line in lines:
        row = []
        for ch in line:
            n = seen[ch] = seen.get(ch, -1) + 1
            alt = VARIANTS.get(ch, ch)
            row.append((alt[n % len(alt)], math.sin(n * 7.3 + ord(ch)) * 2 if n >= len(alt) else 0, font.getlength(alt[n % len(alt)])))
        rows.append(row)
    indent = size * 1.1
    width = max(sum(r[2] for r in row) + indent * (i % 2) for i, row in enumerate(rows))
    step, pad = size * 1.55, round(size * .4)
    mask = Image.new('L', (round(width) + 2 * pad, round(step * (len(rows) - 1) + size) + 2 * pad), 0)
    for i, row in enumerate(rows):
        x, y = pad + indent * (i % 2), pad + i * step
        for ch, angle, adv in row:
            cell = Image.new('L', (round(adv + size * .6), round(size * 1.5)), 0)
            ImageDraw.Draw(cell).text((size * .3, size * 1.0), ch, font=font, fill=255, anchor='ls')
            if angle: cell = cell.rotate(angle, Image.Resampling.BICUBIC)
            at = (round(x - size * .3), round(y - size * .2))
            mask.paste(255, (at[0], at[1], at[0] + cell.width, at[1] + cell.height), cell)
            x += adv
    return mask

def calm_place(img, w, h):
    """Cherche la zone la plus calme et la plus sombre pour poser la phrase."""
    k = 8
    g = np.asarray(img.convert('L').resize((img.width // k, img.height // k), Image.Resampling.BOX), dtype=np.float64)
    busy = np.abs(np.gradient(g)[0]) + np.abs(np.gradient(g)[1])
    score = busy * 3 + g * .35
    s = np.pad(score.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    bw, bh = min(w // k, g.shape[1] - 1), min(h // k, g.shape[0] - 1)
    best = None
    top = min(6, max(0, (g.shape[0] - bh) // 2))
    for y in range(top, g.shape[0] - bh - top + 1, 2):
        for x in range(max(0, (g.shape[1] - bw) // 2 - 8), min(g.shape[1] - bw, (g.shape[1] - bw) // 2 + 8) + 1, 4):
            v = (s[y + bh, x + bw] - s[y, x + bw] - s[y + bh, x] + s[y, x]) / (bw * bh)
            if best is None or v < best[0]: best = (v, x * k, y * k)
    return best[1], best[2]

def write_phrase(img, phrase, share=.84, band=None):
    """Pose la phrase sur l'image. band = (haut, bas) pour forcer une zone."""
    W, H = img.size
    lines = split_phrase(phrase)
    probe = text_mask(lines, 100)
    room = band[1] - band[0] - 60 if band else max(H * .5, min(H * .8, 330))
    size = min(150, 100 * W * share / (probe.width - 80), 100 * room / probe.height)
    mask = text_mask(lines, size)
    if size < 115: mask = mask.filter(ImageFilter.MaxFilter(3))            # trait un peu plus épais quand c'est petit
    x, y = ((W - mask.width) // 2, min(band[0] + 20, H - mask.height - 40)) if band else calm_place(img, mask.width, mask.height)
    layer = Image.new('L', img.size, 0)
    layer.paste(mask, (x, y))
    # Voile doux derrière la phrase, puis ombre fine : la phrase reste lisible sur le pelage
    veil = layer.resize((W // 4, H // 4)).filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(20)).resize(img.size, Image.Resampling.BICUBIC)
    box = (max(0, x), max(0, y), min(W, x + mask.width), min(H, y + mask.height))
    under = np.asarray(img.convert('L').resize((1, 1), Image.Resampling.BOX, box=box))[0, 0]
    strength = min(.6, max(0, (float(under) - 30) / 115))
    img = Image.composite(Image.new('RGB', img.size, (8, 7, 7)), img, veil.point(lambda v: min(255, int(v * 1.5 * strength))))
    for blur, alpha in ((size * .12, .7), (size * .04, .85)):
        img = Image.composite(Image.new('RGB', img.size, (0, 0, 0)), img, layer.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: min(255, int(v * alpha))))
    return Image.composite(Image.new('RGB', img.size, (250, 248, 244)), img, layer)

def finish_tiger(img):
    """Tirage argentique chaud, un peu assombri, avec du grain. Toujours en couleur."""
    img = ImageEnhance.Color(img).enhance(random.uniform(.78, .95))
    r, g, b = img.split()
    img = Image.merge('RGB', (r.point(lambda i: min(255, int(i * 1.02))), g, b.point(lambda i: int(i * .93))))
    img = ImageEnhance.Brightness(ImageEnhance.Contrast(img).enhance(1.1)).enhance(.88)
    return add_organic_grain(img, 6 if has_enough_grain(np.array(img.convert('L'))) else random.uniform(9, 14))

def make_cover(path, phrase, background=None):
    src = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
    if background is not None:                              # encadré : même mise en page que les autres photos
        ratio = random.uniform(.78, .86) * TAILLE
        scale = min(SLIDE_W * ratio / src.width, CADRE_H * ratio / src.height)
        tile = src.resize((round(src.width * scale), round(src.height * scale)), Image.Resampling.LANCZOS)
        final = background.resize((SLIDE_W, SLIDE_H), Image.Resampling.LANCZOS)
        at = ((SLIDE_W - tile.width) // 2, (SLIDE_H - tile.height) // 2)
        final.paste(write_phrase(finish_tiger(tile), phrase, .9), at)
        return final
    H = CADRE_H                                             # plein écran : le tigre en 4:5, puis posé sur le fond 9:16
    if src.width / src.height > 1.45:                       # image très large : entière, sur fond noir
        img = Image.new('RGB', (SLIDE_W, H), (12, 11, 11))
        part = src.resize((SLIDE_W, round(src.height * SLIDE_W / src.width)), Image.Resampling.LANCZOS)
        img.paste(part, (0, (H - part.height) // 2))
        low = (H + part.height) // 2
        cadre = write_phrase(finish_tiger(img), phrase, band=(low, H) if H - low > 260 else None)
    else: cadre = write_phrase(finish_tiger(ImageOps.fit(src, (SLIDE_W, H), Image.Resampling.LANCZOS)), phrase)
    cadre = cadre.resize((round(SLIDE_W * TAILLE), round(H * TAILLE)), Image.Resampling.LANCZOS)
    final = carousel_background().resize((SLIDE_W, SLIDE_H), Image.Resampling.LANCZOS)
    final.paste(cadre, ((SLIDE_W - cadre.width) // 2, (SLIDE_H - cadre.height) // 2))
    return final

def carousel_background(path=None):
    if path is None:                                        # fond clair d'origine, ramené au format 9:16
        return ImageOps.fit(Image.open(DEFAULT_BG).convert('RGB'), (2160, 3840), Image.Resampling.LANCZOS)
    return ImageOps.fit(ImageOps.exif_transpose(Image.open(path)).convert('RGB'), (2160, 3840), Image.Resampling.LANCZOS)

def make_slide(photo_path, background, style):
    return make_image(photo_path, background, style).resize((SLIDE_W, SLIDE_H), Image.Resampling.LANCZOS)

def mesurer(path):
    """Lumière, saturation et chaleur d'une image, de 0 à 255 (chaleur : rouge moins bleu)."""
    a = np.asarray(ImageOps.exif_transpose(Image.open(path)).convert('RGB').resize((64, 64)), dtype=float)
    return {'lumiere': round(a.mean()), 'saturation': round((a.max(2) - a.min(2)).mean()), 'chaleur': round((a[..., 0] - a[..., 2]).mean())}

def nettoyer(img):
    """Retire le bandeau « … sur Pinterest », les bords unis, puis recadre au plus en 2:3 (vertical ou horizontal)."""
    a = np.asarray(img, dtype=np.int16)
    h, w = a.shape[:2]
    # Bandeau de partage Pinterest : logo blanc en haut à gauche, sur un fond uni
    zone = a[: int(h * .1), : int(w * .14)]
    fond = a[2, 2]
    blanc = (zone.min(2) > 225) & (np.abs(zone - fond).max(2) > 40)
    if blanc.mean() > .08 and np.abs(a[:3] - fond).max() < 12:
        bande = a[: int(h * .14)]
        lignes = np.where(((bande.min(2) > 225) & (np.abs(bande - fond).max(2) > 40)).mean(1) > .004)[0]
        if len(lignes): a = a[min(h - 10, lignes.max() + int(h * .012)):]
    # Bords parfaitement unis (fond d'écran, cadre clair) : on les enlève
    plat = lambda bloc: bloc.std(0).max() < 3.5
    haut, bas, gauche, droite = 0, a.shape[0], 0, a.shape[1]
    while bas - haut > 50 and plat(a[haut, gauche:droite]): haut += 1
    while bas - haut > 50 and plat(a[bas - 1, gauche:droite]): bas -= 1
    while droite - gauche > 50 and plat(a[haut:bas, gauche]): gauche += 1
    while droite - gauche > 50 and plat(a[haut:bas, droite - 1]): droite -= 1
    if (bas - haut) * (droite - gauche) > .12 * h * w: a = a[haut:bas, gauche:droite]
    img = Image.fromarray(a.astype(np.uint8))
    w, h = img.size
    if h > w * 1.5: img = ImageOps.fit(img, (w, round(w * 1.5)), Image.Resampling.LANCZOS, centering=(.5, .42))
    elif w > h * 1.5: img = ImageOps.fit(img, (round(h * 1.5), h), Image.Resampling.LANCZOS)
    return img

def preparer_source(path):
    img = ImageOps.exif_transpose(Image.open(path)).convert('RGB')
    nettoyer(img).save(path + '.jpg', quality=95, subsampling=0)
    return path + '.jpg'

def poser_fin(dossier, n, fin):
    """Pose la dernière image (« Stop being realistic. » ou la carte postale), aussi dans l'aperçu. Renvoie vrai si elle a changé."""
    source, cible, apercu = os.path.join(ICI, f'fin-{fin}.jpg'), os.path.join(dossier, f'{n}.jpg'), os.path.join(dossier, 'bande.jpg')
    if os.path.exists(cible) and filecmp.cmp(source, cible, shallow=False): return False
    bande = Image.open(apercu).convert('RGB')
    bande.paste(Image.open(source).convert('RGB').resize((200, 356), Image.Resampling.LANCZOS), ((n - 1) * 208, 0))
    bande.save(apercu, quality=80); shutil.copyfile(source, cible)
    return True

def creer_carrousel(tigre, phrase, photos, dossier, encadre=True, styles=STYLES, fin=0):
    """Écrit 1.jpg à N.jpg, plus bande.jpg (aperçu léger) et renvoie ce qui a été tiré au sort."""
    os.makedirs(dossier, exist_ok=True)
    fond = carousel_background()
    tigre, photos = preparer_source(tigre), [preparer_source(p) for p in photos]
    vues, tires = [make_cover(tigre, phrase, fond if encadre else None)], []
    for p in photos:
        tires.append(random.choice(list(styles)))
        vues.append(make_slide(p, fond, tires[-1]))
    for n, v in enumerate(vues, 1):
        v.save(os.path.join(dossier, f'{n}.jpg'), quality=92, subsampling=0)
    bande = Image.new('RGB', (len(vues) * 208 + 200, 356), (255, 255, 255))
    for n, v in enumerate(vues):
        bande.paste(v.resize((200, 356), Image.Resampling.LANCZOS), (n * 208, 0))
    bande.save(os.path.join(dossier, 'bande.jpg'), quality=80)
    poser_fin(dossier, len(vues) + 1, fin)
    return tires, vues[0].resize((160, 284), Image.Resampling.LANCZOS)
