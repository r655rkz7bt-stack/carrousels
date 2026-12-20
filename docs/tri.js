// Tri automatique d'un gros lot de photos : tigres, photos pour les carrousels, ou à part.
// Chaque photo est comparée (CLIP, dans le navigateur) aux images déjà en réserve et à 560 photos ordinaires (a-part.bin).
const MODELE = 'Xenova/clip-vit-base-patch32', CACHE = 'tri-refs-v1', PERSO = 'tri-apart-v1', K = 3;
let pret;
function charger() {
  return pret ??= (async () => {
    const t = await import('https://cdn.jsdelivr.net/npm/@huggingface/transformers@4.3.2');
    const [proc, modele, neg] = await Promise.all([t.AutoProcessor.from_pretrained(MODELE), t.CLIPVisionModelWithProjection.from_pretrained(MODELE, { dtype: 'q8' }),
      fetch(new URL('a-part.bin', import.meta.url)).then(r => r.arrayBuffer())]);
    const n = new Int8Array(neg), base = []; for (let i = 0; i < n.length; i += 512) base.push(unit(n.subarray(i, i + 512)));
    return { t, proc, modele, base };
  })().catch(e => { pret = null; throw e; });
}
const unit = a => { let s = 0; for (const x of a) s += x * x; s = Math.sqrt(s) || 1; return Float32Array.from(a, x => x / s); };
const dot = (a, b) => { let s = 0; for (let i = 0; i < 512; i++) s += a[i] * b[i]; return s; };
// rangé en 512 octets par image : le cosinus ne dépend pas de l'échelle
const ranger = v => { const m = Math.max(...v.map(Math.abs)) || 1; return btoa(String.fromCharCode(...Uint8Array.from(v, x => Math.round(x / m * 127) & 255))); };
const sortir = s => unit(Int8Array.from(atob(s), c => c.charCodeAt(0) << 24 >> 24));
const lireMem = (k, d) => { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } };
const ecrireMem = (k, v) => { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} };

// Même cadrage que CLIP : côté court à 224, centre gardé. Fait ici pour ne jamais décoder une grande image en entier.
export async function vecteur(blob) {
  const { t, proc, modele } = await charger();
  const b = await createImageBitmap(blob, { imageOrientation: 'from-image' }), k = 224 / Math.min(b.width, b.height);
  const w = Math.round(b.width * k), hh = Math.round(b.height * k), c = new OffscreenCanvas(224, 224), g = c.getContext('2d');
  g.imageSmoothingQuality = 'high'; g.drawImage(b, (224 - w) / 2, (224 - hh) / 2, w, hh); b.close();
  const img = new t.RawImage(g.getImageData(0, 0, 224, 224).data, 224, 224, 4).rgb();
  const { image_embeds } = await modele(await proc(img));
  return unit(image_embeds.data);
}

// Vecteurs des images de la réserve, gardés sur l'appareil : seules les nouvelles sont calculées.
export async function references(chemins, url, progres) {
  const vieux = lireMem(CACHE, {}), neuf = {}; let n = 0;
  for (const p of chemins) {
    if (!vieux[p]) {
      progres?.(++n);
      try { const r = await fetch(url(p)); if (!r.ok) continue; vieux[p] = ranger([...await vecteur(await r.blob())]); } catch { continue; }
      if (n % 20 === 0) ecrireMem(CACHE, vieux); // une page fermée en route ne perd pas tout
    }
    neuf[p] = vieux[p];
  }
  ecrireMem(CACHE, neuf);
  return Object.entries(neuf).map(([p, s]) => ({ tigre: p.startsWith('images/tigres/'), v: sortir(s) }));
}
export const aFaire = chemins => { const c = lireMem(CACHE, {}); return chemins.filter(p => !c[p]).length; };

const moyenneHaut = (v, liste) => { const s = liste.map(x => dot(v, x.v || x)).sort((a, b) => b - a).slice(0, K); return s.reduce((a, b) => a + b, 0) / (s.length || 1); };
// note > 0 : plus proche de la réserve que des photos ordinaires. Tigre si la majorité des voisins sont des tigres.
export function noter(v, refs, base) {
  const proches = refs.map(r => [dot(v, r.v), r.tigre]).sort((a, b) => b[0] - a[0]).slice(0, K);
  const pos = proches.reduce((a, b) => a + b[0], 0) / (proches.length || 1);
  return { note: pos - moyenneHaut(v, base), tigre: proches.filter(x => x[1]).length * 2 > proches.length };
}
export async function base() { const { base } = await charger(); return [...base, ...lireMem(PERSO, []).map(sortir)]; }
// Les photos laissées à part par Etienne rejoignent les exemples « à part » de cet appareil.
export function retenirAPart(vecteurs) { ecrireMem(PERSO, [...lireMem(PERSO, []), ...vecteurs.map(v => ranger([...v]))].slice(-500)); }
// Même image (recadrée, réenregistrée, HEIC ou JPEG) : cosinus ≥ 0,968 sur les 6 doublons connus du dépôt,
// alors que deux images différentes de la réserve ne dépassent pas 0,917 (mesuré le 20/12 sur 200 images).
const DOUBLON = 0.95;
export const doublon = (v, liste) => liste.some(w => dot(v, w.v || w) >= DOUBLON);
