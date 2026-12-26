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


def _trouve_document(sw, chemin: Path):
    docs, _err = _com_get(sw, "GetDocuments")
    candidats = list(docs) if docs else []
    if not candidats:
        doc, _ = _com_get(sw, "ActiveDoc")
        if doc is not None:
            candidats = [doc]
    cible = str(chemin).replace("\\", "/").lower()
    stem = chemin.name.lower()
    for doc in candidats:
        p, _ = _com_get(doc, "GetPathName")
        if p and str(p).replace("\\", "/").lower() == cible:
            return doc
    for doc in candidats:
        t, _ = _com_get(doc, "GetTitle")
        if t and str(t).lower().startswith(stem):
            return doc
    return None


def _premier_modele_reference(doc_plan):
    """Premier document modèle référencé par les vues du plan (lecture seule).

    Même navigation que le probe : GetFirstView -> ReferencedDocument ->
    GetNextView, entièrement défensive.
    """
    vues_raw, _err = _com_get(doc_plan, "GetViews")
    # Voie moderne : tableau de vues. Repli : chaînage GetFirstView.
    if vues_raw:
        for v in vues_raw:
            rd, _ = _com_get(v, "ReferencedDocument")
            if rd is not None:
                titre, _ = _com_get(rd, "GetTitle")
                return rd, str(titre or "")
        return None, ""
    v_iter, _ = _com_get(doc_plan, "GetFirstView")
    garde = 0
    while v_iter is not None and garde < 100:
        garde += 1
        rd, _ = _com_get(v_iter, "ReferencedDocument")
        if rd is not None:
            titre, _ = _com_get(rd, "GetTitle")
            return rd, str(titre or "")
        v_iter, _ = _com_get(v_iter, "GetNextView")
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
    doc = _trouve_document(sw, chemin_plan)
    if doc is None:
        print(f"Plan non ouvert dans SolidWorks : {chemin_plan.name}. "
              "Ouvre-le dans SolidWorks (déjà fait ? vérifie qu'il s'agit bien de ce plan), "
              "puis reclique sur « Coter le plan ».")
        return 1
    ref_doc, ref_nom = _premier_modele_reference(doc)
    if ref_doc is None:
        print("Aucun modèle référencé trouvé dans les vues du plan : impossible de coter.")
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
