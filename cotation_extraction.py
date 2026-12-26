"""Alice — extraction géométrie pour la cotation, depuis le plan OUVERT.

Le probe de vérification refuse (par sécurité) d'extraire un plan déjà
ouvert dans SolidWorks : il l'ouvre lui-même en lecture seule. Pour la
cotation, l'utilisateur part au contraire du plan ouvert. Ce module lit
donc la géométrie du modèle référencé DEPUIS la session SolidWorks en
cours — lecture pure : rien n'est fermé, reconstruit ni enregistré.

Il réutilise tel quel ``extract_model_geometry_evidence`` de
``solidworks_model_geometry`` (import, aucune modification de ce
fichier ni du probe) et produit un JSON minimal compatible avec
``cotation_plan.build_cotation_plan`` :

    {
      "drawing_file_name": "...",
      "model_geometry_evidence": {...},   # schéma 1.5.0 du probe
      "extraction_cotation": true,
      "source": "..."
    }

Interface CLI (lancée par l'UI en sous-processus) :
    python cotation_extraction.py <plan.sldrw> <sortie.json>
Sortie : journal texte sur stdout. Code retour 0 = OK, 1 = échec propre.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from solidworks_model_geometry import extract_model_geometry_evidence


# ----------------------------------------------------------------------
# Connexion COM défensive (même posture que cotation_pose)
# ----------------------------------------------------------------------

def _com_get(obj, nom):
    try:
        v = getattr(obj, nom)
        return (v() if callable(v) else v), None
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"


def _connecter_solidworks():
    try:
        import win32com.client  # import paresseux : module importable sans pywin32
    except Exception as exc:
        return None, f"pywin32 indisponible ({type(exc).__name__})."
    try:
        return win32com.client.GetActiveObject("SldWorks.Application"), None
    except Exception as exc:
        return None, (f"SolidWorks injoignable ({type(exc).__name__} : {exc}). "
                      "Ouvre SolidWorks avec ton plan, puis reessaie.")


def _cast(obj, interface):
    """Cast COM vers une interface SolidWorks (comme le probe) ; repli = objet tel quel."""
    if obj is None:
        return None
    try:
        import win32com.client

        return win32com.client.CastTo(obj, interface)
    except Exception:
        return obj


def _norm_chemin(p: str) -> str:
    return str(p).replace("\\", "/").lower()


def _titre_sans_feuille(titre: str) -> str:
    """'pièce test 3 - Feuille1' -> 'pièce test 3' (comparaison au stem du fichier)."""
    t = str(titre).strip()
    if " - " in t:
        t = t.rsplit(" - ", 1)[0]
    return t.lower()


def _basename_windows(p: str) -> str:
    """Nom de fichier d'un chemin Windows, indépendamment de l'OS courant."""
    s = str(p).replace("/", "\\")
    return s.rsplit("\\", 1)[-1] if "\\" in s else s


def _stem_suffix_windows(p_or_name: str) -> tuple[str, str]:
    base = _basename_windows(p_or_name)
    if "." in base:
        racine, suffixe = base.rsplit(".", 1)
        return racine, "." + suffixe
    return base, ""


def _correspondance(titre_doc: str, chemin_doc: str, chemin_cible: Path) -> bool:
    """Le document ouvert correspond-il au plan cible ? (chemin, nom, titre)

    Tolérant aux chemins courts 8.3 (FLAVIE~1...) : le nom de fichier seul
    suffit en repli ; le titre est comparé sans suffixe « - Feuille… » ni
    extension, en égalité stricte (évite 'pièce test 3' vs 'pièce test 30').
    """
    nom_cible = chemin_cible.name.lower()
    stem_cible = chemin_cible.stem.lower()
    if chemin_doc:
        if _norm_chemin(chemin_doc) == _norm_chemin(str(chemin_cible)):
            return True
        if _basename_windows(chemin_doc).lower() == nom_cible:
            return True
    if titre_doc and _titre_sans_feuille(titre_doc) == stem_cible:
        return True
    return False


def _documents_ouverts(sw):
    """[(doc, titre, chemin), ...] des documents ouverts (diagnostic inclus)."""
    docs, _err = _com_get(sw, "GetDocuments")
    candidats = list(docs) if docs else []
    if not candidats:
        doc, _ = _com_get(sw, "ActiveDoc")
        if doc is not None:
            candidats = [doc]
    out = []
    for d in candidats:
        titre, _ = _com_get(d, "GetTitle")
        chemin, _ = _com_get(d, "GetPathName")
        out.append((d, str(titre or ""), str(chemin or "")))
    return out


def _premier_modele_reference(doc_plan):
    """Premier document modèle référencé par les vues du plan (lecture seule).

    Même navigation que le probe : cast IDrawingDoc, puis
    GetFirstView -> ReferencedDocument (cast IView) -> GetNextView.
    """
    drawing = _cast(doc_plan, "IDrawingDoc")
    v_iter, _ = _com_get(drawing, "GetFirstView")
    garde = 0
    while v_iter is not None and garde < 100:
        garde += 1
        vue = _cast(v_iter, "IView")
        rd, _ = _com_get(vue, "ReferencedDocument")
        if rd is not None:
            titre, _ = _com_get(rd, "GetTitle")
            return rd, str(titre or "")
        v_iter, _ = _com_get(vue, "GetNextView")
    return None, ""


def _modele_ouvert_meme_nom(ouverts, chemin_plan: Path):
    """Repli : document modèle (.SLDPRT/.SLDASM) ouvert de même nom que le plan."""
    stem = chemin_plan.stem.lower()
    for doc, _titre, chemin in ouverts:
        if not chemin:
            continue
        racine, suffixe = _stem_suffix_windows(chemin)
        if racine.lower() == stem and suffixe.lower() in (".sldprt", ".sldasm"):
            titre, _ = _com_get(doc, "GetTitle")
            return doc, str(titre or _basename_windows(chemin))
    return None, ""


# ----------------------------------------------------------------------
# Point d'entrée
# ----------------------------------------------------------------------

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) < 2:
        print("Usage : cotation_extraction.py <plan.sldrw> <sortie.json>")
        return 2
    chemin_plan = Path(argv[0])
    sortie = Path(argv[1])

    sw, err = _connecter_solidworks()
    if sw is None:
        print(err)
        return 1
    ouverts = _documents_ouverts(sw)
    doc = None
    for cand_doc, cand_titre, cand_chemin in ouverts:
        if _correspondance(cand_titre, cand_chemin, chemin_plan):
            doc = cand_doc
            break
    if doc is None:
        print(f"Plan non ouvert dans SolidWorks : {chemin_plan.name}.")
        print("Documents ouverts : " + (", ".join(t or c for _d, t, c in ouverts) or "(aucun)"))
        print("Ouvre-le dans SolidWorks (déjà fait ? vérifie qu'il s'agit bien de ce plan), "
              "puis reclique sur « Coter le plan ».")
        return 1
    ref_doc, ref_nom = _premier_modele_reference(doc)
    if ref_doc is None:
        ref_doc, ref_nom = _modele_ouvert_meme_nom(ouverts, chemin_plan)
        if ref_doc is not None:
            print(f"(Modèle référencé retrouvé parmi les documents ouverts : {ref_nom})")
    if ref_doc is None:
        print("Aucun modèle référencé trouvé dans les vues du plan, et aucun document "
              "modèle ouvert de même nom (.SLDPRT/.SLDASM) : impossible de coter.")
        print("Documents ouverts : " + (", ".join(t or c for _d, t, c in ouverts) or "(aucun)"))
        return 1
    try:
        mg = extract_model_geometry_evidence(ref_doc, ref_nom)
    except Exception as exc:
        print(f"Lecture de la géométrie du modèle échouée ({type(exc).__name__} : {exc}).")
        return 1

    data = {
        "drawing_file_name": chemin_plan.name,
        "model_file_name": ref_nom,
        "extraction_cotation": True,
        "source": ("Document déjà ouvert dans SolidWorks, lu en lecture seule "
                   "(rien n'a été fermé, reconstruit ni enregistré)."),
        "model_geometry_evidence": mg,
    }
    try:
        sortie.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        print(f"Écriture du JSON de cotation impossible ({exc}).")
        return 1

    bb = (mg.get("bounding_box") or {}).get("size_xyz_mm")
    print(f"Modèle lu dans le document ouvert : {ref_nom or '?'}")
    print(f"Boîte englobante (mm) : {bb}")
    print(f"{mg.get('cylindrical_face_count', 0)} face(s) cylindrique(s), "
          f"{mg.get('conical_face_count', 0)} conique(s), "
          f"{mg.get('toroidal_face_count', 0)} torique(s), "
          f"{mg.get('model_cosmetic_thread_count', 0)} filetage(s) cosmétique(s).")
    print(f"JSON de cotation écrit : {sortie}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
