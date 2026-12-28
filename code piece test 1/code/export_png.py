"""Export PNG des plans (.SLDDRW) à côté des fichiers — §74.

Bouton « PNG des plans » d'Alice : pour chaque plan sélectionné
(fichier ou dossier — sous-dossiers ignorés, §82 côté app), le plan
est ouvert en
lecture seule silencieuse dans SolidWorks (ou réutilisé s'il est
déjà ouvert — jamais fermé ni enregistré dans ce cas), zoomé sur
la feuille entière, puis exporté en BMP (IModelDoc2.SaveBMP,
doc API Dassault) converti en PNG via PIL (déjà embarqué dans
Alice). Le PNG sort à côté du plan : <nom du plan>.PNG, côté long
3000 px par défaut (texte lisible dans les rapports de lot).

Usage : export_png.py [cote_long_px] <plan1.SLDDRW> [plan2...]
Journal streamé sur stdout (une ligne [export] par plan), lu par
Alice comme celui de la pose (§65). Jamais fatal par plan.
"""
from __future__ import annotations

import sys
from pathlib import Path

import cotation_pose as cp

COTE_LONG_DEFAUT = 3000


def _dims_depuis_outline(outline, cote_long: int) -> tuple[int, int]:
    """(largeur, hauteur) px selon le contour de la feuille.

    Le côté long vaut `cote_long` ; l'autre suit l'aspect du
    contour (x_min, y_min, x_max, y_max en mètres). Repli A3
    paysage (420×297) si le contour est illisible.
    """
    cote_long = int(cote_long)
    try:
        if outline is not None and len(outline) >= 4:
            w = abs(float(outline[2]) - float(outline[0]))
            h = abs(float(outline[3]) - float(outline[1]))
            if w > 0 and h > 0:
                if w >= h:
                    return cote_long, max(1, int(round(cote_long * h / w)))
                return max(1, int(round(cote_long * w / h))), cote_long
    except Exception:
        pass
    return cote_long, max(1, int(round(cote_long * 297.0 / 420.0)))


def _outline_feuille(doc):
    """Contour de la vue de feuille (première vue d'un plan), ou None."""
    try:
        doc = cp._late(doc)
        cp._flag_members(doc, "GetFirstView")
        vue = doc.GetFirstView()
        if vue is None:
            return None
        vue = cp._late(vue)
        cp._flag_members(vue, "GetOutline")
        out = vue.GetOutline()
        return list(out) if out is not None else None
    except Exception:
        return None


def _zoom_feuille(doc) -> bool:
    """Cadre la feuille entière avant export (SaveBMP = vue courante).

    §75 (terrain test1 : feuille reléguée à droite à 43 % de l'image) :
    ViewZoomtofit2 ne cadre que la VUE ACTIVE — en mise en plan, il
    faut IModelDocExtension.ViewZoomToSheet. On force l'extension
    d'abord, replis sur le zoom de vue, puis GraphicsRedraw2 +
    pause pour laisser la fenêtre se repeindre avant la capture.
    """
    doc = cp._late(doc)
    fait = False
    ext, _err = cp._com_get(doc, "Extension")
    if ext is not None:
        ext = cp._late(ext)
        fn = getattr(ext, "ViewZoomToSheet", None)
        if callable(fn):
            try:
                fn()
                fait = True
            except Exception:
                pass
    if not fait:
        for nom in ("ViewZoomtofit2", "ViewZoomtofit", "ViewZoomToFit2", "ViewZoomToFit"):
            fn = getattr(doc, nom, None)
            if callable(fn):
                try:
                    fn()
                    fait = True
                    break
                except Exception:
                    continue
    # §76 : SaveBMP rend la vue fenêtre ancrée en haut à gauche (terrain
    # §75 : feuille cadree puis tronquée à droite/en bas au format bitmap).
    # On dézoome donc : la feuille tient ENTIÈRE dans la capture, le
    # recadrage exact sur son cadre se fait ensuite dans l'image
    # (_finalise_png) — insensible à la fenêtre SolidWorks.
    # §79 : TROIS crans (lot Cotation-2 : test2/4/5 tronqués à droite,
    # marge 0, ratio 3000x2410 — deux crans ne suffisaient plus quand
    # la fenêtre partait très zoomée, ex. échelle 5:1).
    for _nom_out in ("ViewZoomout", "ViewZoomOut"):
        _fn_out = getattr(doc, _nom_out, None)
        if callable(_fn_out):
            for _i_out in range(3):
                try:
                    _fn_out()
                except Exception:
                    break
            break
    try:
        cp._flag_members(doc, "GraphicsRedraw2")
        doc.GraphicsRedraw2()
    except Exception:
        pass
    cp._pause(0.5)
    return fait


def _ouvre_ro(sw, chemin: Path):
    """Ouvre le plan en lecture seule silencieuse ; None si échec."""
    sw = cp._late(sw)
    cp._flag_members(sw, "OpenDoc6")
    for options in (3, 1):  # 3 = Silent | ReadOnly, repli 1 = Silent
        for byref in (True, False):
            try:
                if byref:
                    res = sw.OpenDoc6(str(chemin), 3, options, "",
                                      cp._byref_int(), cp._byref_int())
                else:
                    res = sw.OpenDoc6(str(chemin), 3, options, "", 0, 0)
            except Exception:
                continue
            doc = res[0] if isinstance(res, (tuple, list)) else res
            if doc is not None:
                return cp._late(doc)
    return None


def _cadre_contenu(im):
    """Boîte englobante des pixels sombres de l'image, ou None.

    Le cadre de la feuille est le tracé le plus externe d'une mise
    en plan : sa boîte = celle du contenu sombre (les vues et le
    cartouche sont dedans).
    """
    try:
        gris = im.convert("L").point(lambda v: 255 if v < 160 else 0)
        return gris.getbbox()
    except Exception:
        return None


def _finalise_png(im, cote_long: int):
    """Recadre sur la feuille et met le côté long à `cote_long` px (§76).

    Repli : image claire sans contenu sombre détecté -> image telle
    quelle, juste redimensionnée au côté long demandé.
    """
    from PIL import Image as _Image
    boite = _cadre_contenu(im)
    if boite:
        _x0, _y0, _x1, _y1 = boite
        _marge = max(2, int(0.004 * max(_x1 - _x0, _y1 - _y0)))
        _x0 = max(0, _x0 - _marge); _y0 = max(0, _y0 - _marge)
        _x1 = min(im.size[0], _x1 + _marge); _y1 = min(im.size[1], _y1 + _marge)
        im = im.crop((_x0, _y0, _x1, _y1))
    cw, ch = im.size
    long_cote = max(cw, ch)
    if long_cote <= 0:
        return im
    echelle = float(cote_long) / float(long_cote)
    nouv = (max(1, int(round(cw * echelle))), max(1, int(round(ch * echelle))))
    if nouv != (cw, ch):
        im = im.resize(nouv, _Image.LANCZOS)
    return im


def _exporte_plan(sw, chemin: Path, cote_long: int, journal: list) -> bool:
    """Exporte UN plan en PNG à côté du .SLDDRW. Jamais fatal."""
    doc = None
    ouvert_par_nous = False
    titre = None
    bmp = chemin.with_name(chemin.stem + ".png.bmp")
    png = chemin.with_name(chemin.stem + ".PNG")
    try:
        doc = cp._document_ouvert(sw, chemin)
        if doc is None:
            doc = _ouvre_ro(sw, chemin)
            if doc is None:
                doc, _err = cp._ouvre_plan(sw, chemin)  # repli historique
            if doc is None:
                journal.append(f"[export impossible] {chemin.name} : ouverture refusée")
                return False
            ouvert_par_nous = True
            cp._pause(1.0)
        doc = cp._late(doc)
        titre, _ = cp._com_get(doc, "GetTitle")
        _zoom_feuille(doc)
        # §76 : capture surdimensionnée (feuille dézoomée dans la fenêtre),
        # recadrage sur le cadre + côté long cible dans l'image.
        # §79 : surcapture x2 (au lieu de x5/3) — compense le dézoom
        # supplémentaire, le recadrage garde une définition pleine.
        capture_long = int(round(int(cote_long) * 2.0))
        largeur, hauteur = _dims_depuis_outline(_outline_feuille(doc), capture_long)
        cp._flag_members(doc, "SaveBMP")
        ok_bmp = bool(doc.SaveBMP(str(bmp), int(largeur), int(hauteur)))
        if not ok_bmp or not bmp.exists():
            journal.append(f"[export impossible] {chemin.name} : SaveBMP a refusé (capture {largeur}x{hauteur})")
            return False
        from PIL import Image  # embarqué dans Alice (app customtkinter/PIL)
        with Image.open(bmp) as im:
            im_finale = _finalise_png(im.convert("RGB"), int(cote_long))
            largeur, hauteur = im_finale.size
            im_finale.save(str(png))
        try:
            bmp.unlink(missing_ok=True)
        except Exception:
            pass
        journal.append(f"[export] {chemin.name} -> {png.name} ({largeur}x{hauteur})")
        return True
    except Exception as exc:
        journal.append(f"[export impossible] {chemin.name} : {type(exc).__name__} {str(exc)[:90]}")
        return False
    finally:
        if ouvert_par_nous and titre:
            cp._ferme_plan(sw, str(titre))  # fermeture sans enregistrement


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cote_long = COTE_LONG_DEFAUT
    if argv and str(argv[0]).isdigit():
        cote_long = int(argv[0])
        argv = argv[1:]
    plans = [Path(a) for a in argv]
    if not plans:
        cp._print_sur("Usage : export_png.py [cote_long_px] <plan1.SLDDRW> [plan2...]")
        return 2

    class _Journal(list):
        """Journal streamé sur stdout (flush), comme la pose (§65)."""
        def append(self, item):
            super().append(item)
            cp._print_sur(str(item))

    journal = _Journal()
    cp._print_sur(f"[export] démarrage — connexion à SolidWorks…")
    sw, err = cp._connecter()
    if sw is None:
        cp._print_sur(f"[export impossible] {err}")
        return 1
    ok = 0
    for chemin in plans:
        if _exporte_plan(sw, chemin, cote_long, journal):
            ok += 1
    cp._print_sur(f"[export] terminé : {ok}/{len(plans)} PNG")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
