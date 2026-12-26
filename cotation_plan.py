"""Alice — plan de cotation automatique (fonctionnalité séparée de l'analyse).

À partir d'un JSON d'extraction produit par le probe (même format que
celui consommé par ``analyze_drawing`` — lu ici sans jamais le modifier),
ce module calcule le jeu de cotes qui définit la pièce :

- encombrements (boîte englobante, cadre local du projet : X = plus
  grande dimension, puis Y, Z par rang décroissant) ;
- diamètres des faces cylindriques ;
- filetages (désignation nette + profondeur si borgne), avec couverture
  des perçages avant taraudage coaxiaux ;
- chanfreins (cônes à ~45° ou de feature ``Chamfer``) ;
- congés (raysons toriques) ;
- positions des centres de perçages d'axe local Z (chaînes depuis les
  bords des encombrements).

Les matrices modèle→vue sont absentes des JSON d'extraction actuels :
la vue de pose de chaque cote sera déterminée en session SolidWorks
lors de la phase « pose » (écriture COM) ; le plan produit ici référence
donc les entités MODELE (faces) et laisse ``view`` à ``None`` en l'état.

Aucune dépendance aux modules de vérification : ce fichier est autonome
(json/math/re/sys/pathlib de la stdlib uniquement).

Usage CLI :
    python cotation_plan.py <extraction.json> [--out plan.json]
"""

from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

SCHEMA = "alice_cotation_plan/1"

_TOL_POS = 1e-3        # mm, regroupement des diamètres/positions/rayons
_TOL_COVERTURE = 0.05  # mm, cylindre couvert par un filetage coaxial
_TOL_CAXIALITE = 1e-2  # mm, distance entre deux lignes d'axe


# ----------------------------------------------------------------------
# Petits utilitaires vectoriels / formatage
# ----------------------------------------------------------------------

def _vec3(v) -> tuple[float, float, float] | None:
    try:
        return (float(v[0]), float(v[1]), float(v[2]))
    except Exception:
        return None


def _norme(v: tuple[float, float, float]) -> tuple[float, float, float] | None:
    n = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if n <= 0:
        return None
    return (v[0] / n, v[1] / n, v[2] / n)


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _signe_canonique(a):
    for c in a:
        if abs(c) > 1e-9:
            return (-a[0], -a[1], -a[2]) if c < 0 else a
    return a


def _fmt(v: float) -> str:
    """Nombre court pour désignations : 10, 4.4, 7.6 (pas de zéros utiles)."""
    if abs(v - round(v)) <= 1e-9:
        return str(int(round(v)))
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return s if s else "0"


def _fmt_cote(v: float) -> str:
    """Valeur de cote lue par un humain : 20.00, 7.60…"""
    return f"{v:.2f}"


# ----------------------------------------------------------------------
# Filetages : désignation nette
# ----------------------------------------------------------------------

_MOTIF_FILETAGE = re.compile(r"M\s*(\d+(?:[.,]\d+)?)(?:\s*[xX]\s*([0-9]+(?:[.,]\d+)?))?")


def _designation_filetage(brut: str) -> tuple[str, float | None]:
    """'Trou taraudé M4x0.7' -> ('M4x0.7', 4.0) ; 'M6x1.0' -> ('M6x1.0', 6.0)."""
    if not brut:
        return "", None
    m = _MOTIF_FILETAGE.search(brut)
    if not m:
        return brut.strip(), None
    nominal = float(m.group(1).replace(",", "."))
    texte = f"M{_fmt(nominal)}"
    if m.group(2):
        texte += f"x{m.group(2).replace(',', '.')}"
    return texte, nominal


# ----------------------------------------------------------------------
# Plan de cotation
# ----------------------------------------------------------------------

def _est_conge_cylindre(face: dict) -> bool:
    """Face cylindrique de congé (Fillet/Round), pas un trou/alésage.

    Même critère que l'analyseur (source_feature_type) : ces faces sont
    des quarts de cylindre — un Ø dessus est un contresens (terrain
    §48/§49 : Ø68/Ø100 relus sur les congés R5/R2 de la pièce test 3,
    pris pour des trous Ø10/Ø4 d'axe X/Z).
    """
    t = str(face.get("source_feature_type") or "").lower()
    return "fillet" in t or "round" in t


def build_cotation_plan(data: dict) -> dict:
    mg = data.get("model_geometry_evidence") or {}
    bbox = mg.get("bounding_box") or {}
    size_xyz = bbox.get("size_xyz_mm") or [0.0, 0.0, 0.0]
    min_mm = bbox.get("min_mm") or [0.0, 0.0, 0.0]

    # Cadre local du projet : X = plus grande dimension bbox, puis Y, Z.
    order = sorted(range(3), key=lambda i: -abs(float(size_xyz[i]) or 0.0))
    local_of_model = {idx: "XYZ"[rang] for rang, idx in enumerate(order)}
    sizes_local = {local_of_model[i]: float(size_xyz[i] or 0.0) for i in range(3)}

    def axe_local_dom(modele_vec) -> str:
        u = _norme(modele_vec) or (0.0, 0.0, 0.0)
        idx = max(range(3), key=lambda i: abs(u[i]))
        return local_of_model[idx]

    cylindres = mg.get("cylindrical_faces") or []
    coniques = mg.get("conical_faces") or []
    toriques = mg.get("toroidal_faces") or []
    threads = mg.get("model_cosmetic_threads") or []

    dimensions: list[dict] = []
    notes: list[str] = []

    # --- 1) Encombrements -------------------------------------------------
    for axe in "XYZ":
        dimensions.append({
            "kind": "overall", "axis": axe,
            "value_mm": round(sizes_local[axe], 4),
            "view": None, "entities": [],
            "label": _fmt_cote(sizes_local[axe]),
        })

    # --- Groupement des cylindres coaxiaux --------------------------------
    # Chaque groupe = une ligne d'axe (un alésage/trou multi-diamètres).
    groupes: list[dict] = []
    for cyl in cylindres:
        axe = _norme(_vec3(cyl.get("axis")) or (0.0, 0.0, 0.0))
        origine = _vec3(cyl.get("origin_mm")) or (0.0, 0.0, 0.0)
        if axe is None:
            continue
        axe_c = _signe_canonique(axe)
        t = _dot(origine, axe_c)
        point = (origine[0] - t * axe_c[0],
                 origine[1] - t * axe_c[1],
                 origine[2] - t * axe_c[2])
        trouve = None
        for g in groupes:
            if abs(_dot(g["axis"], axe_c)) < 0.999:
                continue
            d = math.dist(g["point"], point)
            if d <= _TOL_CAXIALITE:
                trouve = g
                break
        if trouve is None:
            trouve = {"axis": axe_c, "point": point,
                      "axe_local": axe_local_dom(axe_c), "faces": []}
            groupes.append(trouve)
        trouve["faces"].append(cyl)

    # --- 2) Filetages ------------------------------------------------------
    # Rattachement au groupe via la feature parente du thread cosmétique.
    def groupe_du_thread(thr) -> dict | None:
        pf = thr.get("parent_feature_name") or ""
        for g in groupes:
            if any((f.get("source_feature_name") or "") == pf for f in g["faces"]):
                return g
        return None

    threads_infos: list[dict] = []
    for thr in threads:
        brut = thr.get("designation_raw") or thr.get("size_raw") or ""
        designation, nominal = _designation_filetage(str(brut))
        if nominal is None and isinstance(thr.get("diameter_mm"), (int, float)):
            # Filetages non métriques (G1/8...) : le nominal est le
            # diamètre cosmétique du modèle — il sert à reconnaître le
            # perçage avant taraudage comme couvert par la cote de
            # filetage (pas de Ø8.80 redondant, terrain §49).
            nominal = float(thr["diameter_mm"])
        prof = thr.get("blind_depth_mm")
        prof = float(prof) if isinstance(prof, (int, float)) and prof > 0 else None
        g = groupe_du_thread(thr)
        entites = [f.get("face_id") for f in g["faces"]] if g else []
        info = {"designation": designation, "nominal_mm": nominal,
                "depth_mm": prof, "parent_feature_name": thr.get("parent_feature_name"),
                "groupe": g}
        threads_infos.append(info)
        dimensions.append({
            "kind": "thread", "axis": g["axe_local"] if g else None,
            "designation": designation, "nominal_mm": nominal,
            "depth_mm": prof, "view": None, "entities": entites,
            "label": designation + (f" (prof. {_fmt_cote(prof)})" if prof else ""),
        })
        if g is None:
            notes.append(f"Filetage {designation or '?'} non rattaché à un cylindre "
                         "(feature parente introuvable dans les faces cylindriques).")

    # --- 3) Diamètres -------------------------------------------------------
    def couvert_par_filetage(cyl, diametre) -> str | None:
        src = cyl.get("source_feature_name") or ""
        for info in threads_infos:
            if info["nominal_mm"] is None:
                continue
            if (info["parent_feature_name"] or "") != src:
                continue
            if diametre <= info["nominal_mm"] + _TOL_COVERTURE:
                return info["designation"] or "?"
        return None

    for g in groupes:
        par_diam: dict[float, list] = {}
        for f in g["faces"]:
            if _est_conge_cylindre(f):
                continue
            d = f.get("diameter_mm")
            if not isinstance(d, (int, float)):
                continue
            cle = None
            for k in par_diam:
                if abs(k - float(d)) <= _TOL_POS:
                    cle = k
                    break
            par_diam.setdefault(cle if cle is not None else float(d), []).append(f)
        for dval, faces_d in sorted(par_diam.items()):
            designations = [couvert_par_filetage(f, dval) for f in faces_d]
            couverte = next((x for x in designations if x), None)
            ids = [f.get("face_id") for f in faces_d]
            if couverte:
                notes.append(
                    f"Ø{_fmt(dval)} ({', '.join(str(i) for i in ids)}) coaxial au "
                    f"filetage {couverte} : couvert par la cote de filetage "
                    "(perçage avant taraudage ou nominal), pas de Ø séparé.")
            else:
                dimensions.append({
                    "kind": "diameter", "axis": g["axe_local"],
                    "value_mm": round(dval, 4),
                    "designation": f"Ø{_fmt(dval)}",
                    "view": None, "entities": ids,
                    "label": f"Ø{_fmt_cote(dval)}",
                })

    # --- 3b) Congés cylindriques (faces Fillet -> rayons) ------------------
    par_conge: dict[tuple, list] = {}
    for f in cylindres:
        if not _est_conge_cylindre(f):
            continue
        r = f.get("radius_mm")
        if not isinstance(r, (int, float)) and isinstance(f.get("diameter_mm"), (int, float)):
            r = float(f["diameter_mm"]) / 2.0
        if not isinstance(r, (int, float)):
            continue
        cle = (str(f.get("source_feature_name") or ""), round(float(r), 3))
        par_conge.setdefault(cle, []).append(f)
    for (_feat, rval), faces_c in sorted(par_conge.items(), key=lambda kv: kv[0][1]):
        dimensions.append({
            "kind": "radius", "axis": axe_local_dom(_vec3(faces_c[0].get("axis")) or (0, 0, 1)),
            "value_mm": round(float(rval), 4), "count": len(faces_c),
            "designation": f"R{_fmt(rval)}",
            "view": None, "entities": [f.get("face_id") for f in faces_c],
            "label": f"R{_fmt_cote(rval)}" + (f" (×{len(faces_c)})" if len(faces_c) > 1 else ""),
        })

    # --- 4) Chanfreins (cônes) ----------------------------------------------
    for cone in coniques:
        axe = _norme(_vec3(cone.get("axis")) or (0.0, 0.0, 0.0))
        box = cone.get("face_box_size_mm") or [0.0, 0.0, 0.0]
        demi = cone.get("half_angle_rad")
        r_ref = cone.get("reference_radius_mm")
        brut = cone.get("surface_params_raw") or []
        if len(brut) >= 8 and isinstance(brut[-1], (int, float)) and isinstance(brut[-2], (int, float)):
            # Schéma brut : [origine_m(3), axe(3), rayon_ref_m, demi-angle_rad].
            # Prioritaire : certains JSON anciens ont les champs nommés décalés.
            demi, r_ref = float(brut[-1]), float(brut[-2]) * 1000.0
        src_type = str(cone.get("source_feature_type") or "")
        if axe is None or not isinstance(demi, (int, float)) or not isinstance(r_ref, (int, float)) \
                or not (0.05 < float(demi) < 1.55):
            notes.append(f"Cône {cone.get('face_id')} illisible (paramètres manquants) : non coté.")
            continue
        angle_deg = math.degrees(float(demi))
        axial = sum(abs(axe[i]) * float(box[i] or 0.0) for i in range(3))
        est_chanfrein = "chamfer" in src_type.lower() or abs(angle_deg - 45.0) <= 2.0
        if est_chanfrein:
            d_ouv = 2.0 * (float(r_ref) + axial * math.tan(float(demi)))
            dimensions.append({
                "kind": "chamfer", "axis": axe_local_dom(axe),
                "value_mm": round(d_ouv, 4), "angle_deg": round(angle_deg, 3),
                "axial_mm": round(axial, 4),
                "designation": f"Ø{_fmt(d_ouv)} × {_fmt(angle_deg)}°",
                "view": None, "entities": [cone.get("face_id")],
                "label": f"Ø{_fmt_cote(d_ouv)} × {_fmt_cote(angle_deg)}°",
            })
        else:
            notes.append(
                f"Cône {cone.get('face_id')} de {angle_deg:.0f}° "
                f"({cone.get('source_feature_name') or '?'}) : dépouille/pointe, "
                "pas de cote de chanfrein générée.")

    # --- 5) Congés (tores -> rayons) -----------------------------------------
    par_rayon: dict[float, list] = {}
    for tor in toriques:
        r = tor.get("minor_radius_mm")
        if not isinstance(r, (int, float)):
            continue
        cle = None
        for k in par_rayon:
            if abs(k - float(r)) <= _TOL_POS:
                cle = k
                break
        par_rayon.setdefault(cle if cle is not None else float(r), []).append(tor)
    for rval, faces_r in sorted(par_rayon.items()):
        dimensions.append({
            "kind": "radius", "axis": axe_local_dom(_vec3(faces_r[0].get("axis")) or (0, 0, 1)),
            "value_mm": round(rval, 4), "count": len(faces_r),
            "designation": f"R{_fmt(rval)}",
            "view": None, "entities": [f.get("face_id") for f in faces_r],
            "label": f"R{_fmt_cote(rval)}" + (f" (×{len(faces_r)})" if len(faces_r) > 1 else ""),
        })

    # --- 6) Positions des centres (perçages d'axe local Z, v1) ---------------
    groupes_z = [g for g in groupes if g["axe_local"] == "Z"
                   and not all(_est_conge_cylindre(f) for f in g["faces"])]
    autres_groupes = [g for g in groupes if g["axe_local"] != "Z"]
    if groupes_z:
        for axe_local in ("X", "Y"):
            idx_modele = order["XYZ".index(axe_local)]
            bord_min = float(min_mm[idx_modele] or 0.0)
            # positions des centres projetées, distances depuis le bord min
            par_pos: dict[float, list] = {}
            for g in groupes_z:
                pos = round(g["point"][idx_modele] - bord_min, 3)
                par_pos.setdefault(pos, []).append(g)
            precedent = 0.0
            origine_txt = f"bord min {axe_local}"
            for pos in sorted(par_pos):
                val = pos - precedent
                if val > 1e-9:
                    ids = [f.get("face_id") for g in par_pos[pos] for f in g["faces"]]
                    dimensions.append({
                        "kind": "position" if precedent == 0.0 else "spacing",
                        "axis": axe_local, "value_mm": round(val, 4),
                        "from": origine_txt,
                        "to": "centre(s) " + ", ".join(str(i) for i in ids),
                        "view": None, "entities": ids,
                        "label": _fmt_cote(val),
                    })
                precedent = pos
                origine_txt = f"centre à {_fmt_cote(pos)} de {axe_local}"
    if autres_groupes:
        axes_autres = ", ".join(sorted({g["axe_local"] for g in autres_groupes}))
        notes.append(
            f"Positions des centres non générées en v1 pour les groupes d'axe "
            f"{axes_autres} (v1 : perçages d'axe local Z uniquement).")

    notes.append("Vue de pose de chaque cote : à déterminer en session "
                 "SolidWorks (matrices modèle→vue absentes des JSON d'extraction).")

    return {
        "schema": SCHEMA,
        "source_drawing": data.get("drawing_file_name"),
        "model_file_name": mg.get("model_file_name"),
        "frame": {"sizes_local_mm": {a: round(sizes_local[a], 4) for a in "XYZ"},
                  "model_axes_for_local": {a: order["XYZ".index(a)] for a in "XYZ"}},
        "dimensions": dimensions,
        "notes": notes,
    }


def render_plan_text(plan: dict) -> str:
    """Résumé lisible du plan de cotation (UI + CLI)."""
    dims = plan.get("dimensions") or []
    lignes = [
        f"Plan de cotation proposé — {plan.get('source_drawing') or '?'}",
        f"({len(dims)} cotes)",
        "",
    ]

    def section(titre, kind):
        sel = [d for d in dims if d["kind"] == kind]
        if sel:
            lignes.append(titre + " : " + " · ".join(d["label"] for d in sel))

    section("Encombrements", "overall")
    _diams = [d for d in dims if d["kind"] == "diameter"]
    if _diams:
        _vals: dict[str, tuple[float, int]] = {}
        for _d in _diams:
            _v, _n = _vals.get(_d["designation"], (_d["value_mm"], 0))
            _vals[_d["designation"]] = (_v, _n + 1)
        lignes.append("Diamètres : " + " · ".join(
            f"{des} (×{n})" if n > 1 else des
            for des, (_v, n) in sorted(_vals.items(), key=lambda kv: kv[1][0])))
    section("Filetages", "thread")
    section("Chanfreins", "chamfer")
    section("Congés", "radius")
    positions = [d for d in dims if d["kind"] in ("position", "spacing")]
    if positions:
        lignes.append("Positions :")
        for d in positions:
            lignes.append(f"  {d['axis']} : {d['label']}  ({d.get('from')} -> {d.get('to')})")
    notes = plan.get("notes") or []
    if notes:
        lignes += ["", "Notes :"]
        lignes += [f"  - {n}" for n in notes]
    return "\n".join(lignes)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("Usage : python cotation_plan.py <extraction.json> [--out plan.json]")
        return 2
    src = Path(argv[0])
    data = json.loads(src.read_text(encoding="utf-8"))
    plan = build_cotation_plan(data)
    print(render_plan_text(plan))
    out = None
    if "--out" in argv:
        out = Path(argv[argv.index("--out") + 1])
    if out:
        out.write_text(json.dumps(plan, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"\nPlan écrit : {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
