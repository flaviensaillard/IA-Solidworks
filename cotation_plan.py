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
    """Valeur de cote affichee (§72, demande terrain) : jusqu'a 3 decimales,
    zeros superflus retires — 10.00 -> « 10 », 123.360 -> « 123.36 »,
    235.6986 -> « 235.699 ». Meme format que _fmt (designations)."""
    return _fmt(v)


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


def _valeurs_section102(planes, cylindres, local_of_model, min_mm, max_mm,
                        axe_profil_local):
    """§100/§102/§103 : valeurs de section d'un profilé standard issues
    des faces marquées ``is_from_profile_feature``. Le planner §72
    n'écarte que les encombrements de section qu'il génère lui-même ;
    le natif (AutoDimension baseline) crée aussi des CUMULÉES depuis
    un datum et des écarts entre sommets de la section. §103 (retour
    terrain « aucun changement » après §102) : on collecte les
    COORDONNÉES caractéristiques des faces du profilé le long des
    axes de section — plans (coordonnée le long de leur normale),
    cylindres de congé (centre et centre±rayon sur les axes
    perpendiculaires à leur axe : tangentes), extrêmes et MILIEU de
    la boîte (plan médian/centerline) — puis on enregistre les
    positions depuis min/max (kind ``position``), les écarts entre
    coordonnées (kind ``spacing``) et les rayons. Sur test1 (UPE 140)
    : 17 = centre des congés R12 le long de la largeur, 21/119 =
    centre des congés le long de la hauteur, 12 = écart tangente/plan
    intérieur (61-49), 70 = milieu de la hauteur — aucune de ces
    valeurs n'est une origine de face plane (§102 ne les voyait pas)."""
    out = []
    vus = set()

    def _ajoute(kind, axis, val):
        _k = (kind, axis, round(float(val), 3))
        if _k in vus or float(val) <= 0.05:
            return
        vus.add(_k)
        out.append({"kind": kind, "axis": axis,
                    "value_mm": round(float(val), 4)})

    def _num(v):
        return float(v) if isinstance(v, (int, float)) else None

    def _dom(vec):
        if not isinstance(vec, (list, tuple)) or len(vec) != 3:
            return None
        _vals = [_num(vec[k]) for k in range(3)]
        if any(v is None for v in _vals):
            return None
        _k = max(range(3), key=lambda i: abs(_vals[i]))
        return _k if abs(_vals[_k]) >= 0.9 else None

    _coords = {}   # indice modèle -> coordonnées caractéristiques (mm)
    for _k in range(3):
        _axe = (local_of_model or {}).get(_k)
        if not _axe or _axe == axe_profil_local:
            continue
        _mn, _mx = _num((min_mm or [])[_k] if min_mm and len(min_mm) > _k else None), \
            _num((max_mm or [])[_k] if max_mm and len(max_mm) > _k else None)
        if _mn is None or _mx is None:
            continue
        _coords[_k] = {_mn, _mx, round((_mn + _mx) / 2.0, 3)}
    for _f in planes or []:
        if not _f.get("is_from_profile_feature"):
            continue
        _k = _dom(_f.get("normal"))
        _o = _f.get("origin_mm")
        _c = _num(_o[_k]) if _k is not None and isinstance(_o, (list, tuple)) and len(_o) == 3 else None
        if _k in _coords and _c is not None:
            _coords[_k].add(round(_c, 3))
    for _f in cylindres or []:
        if not _f.get("is_from_profile_feature"):
            continue
        _r = _num(_f.get("radius_mm"))
        if _r is None:
            continue
        _ak = _dom(_f.get("axis"))
        _axe_r = (local_of_model or {}).get(_ak, axe_profil_local) if _ak is not None else axe_profil_local
        _ajoute("radius", _axe_r, _r)
        _o = _f.get("origin_mm")
        if not isinstance(_o, (list, tuple)) or len(_o) != 3:
            continue
        for _k in _coords:
            if _ak is not None and _k == _ak:
                continue  # le long de l'axe du cylindre : origine arbitraire
            _c = _num(_o[_k])
            if _c is None:
                continue
            _coords[_k].update({round(_c - _r, 3), round(_c, 3), round(_c + _r, 3)})
    for _k, _cs in _coords.items():
        _axe = (local_of_model or {}).get(_k)
        _mn, _mx = float(min_mm[_k]), float(max_mm[_k])
        _tri = sorted(_cs)
        for _c in _tri:
            _ajoute("position", _axe, _c - _mn)
            _ajoute("position", _axe, _mx - _c)
        for _a in range(len(_tri)):
            for _b in range(_a + 1, len(_tri)):
                _ajoute("spacing", _axe, _tri[_b] - _tri[_a])
    return out


def _chamfer_interne137(cone, cylindres_coax, Ro, bornes, axe57, A57, smin, smax) -> bool:
    """§137 Phase C : chanfrein INTERNE si le cylindre coaxial adjacent
    au PETIT rayon du cône (span axial touchant le cône) a un rayon
    sous l'enveloppe extérieure Ro à cette station — bouche d'alésage
    (test2 : Ø4,4 sous le boss Ø6). Un chanfrein externe a son petit
    rayon sur le cylindre extérieur lui-même (rayon == Ro) ou sur un
    plan (aucun cylindre adjacent) -> False. (Les stations §57 des
    runs intérieurs sont assignées par optimisation : inutilisables
    pour un test de recouvrement, d'où ce critère géométrique direct
    sur les spans de faces.)"""
    try:
        _half = cone.get("half_angle_rad")
        _rref = cone.get("reference_radius_mm")
        _box = cone.get("face_box_size_mm") or []
        if not isinstance(_half, (int, float)) or not isinstance(_rref, (int, float)):
            return False
        _axl = float(_box[A57]) if len(_box) == 3 and isinstance(_box[A57], (int, float)) else 0.0
        _trans = [float(_box[k]) for k in range(3) if k != A57] if len(_box) == 3 else []
        _rmax = (max(_trans) / 2.0) if _trans and max(_trans) > 0.05 \
            else float(_rref) + _axl * math.tan(float(_half))
        _rmin = max(0.0, _rmax - _axl * math.tan(float(_half)))
        _org = _vec3(cone.get("origin_mm")) or (0.0, 0.0, 0.0)
        _scone = _dot([float(x) for x in _org], axe57)
        _smid = _scone + _axl / 2.0 if _scone + _axl <= smax + 0.1 else _scone - _axl / 2.0
        _Ro_mid = None
        for _i in range(len(bornes) - 1):
            if bornes[_i] - 0.01 <= _smid <= bornes[_i + 1] + 0.01 and _i < len(Ro or []):
                _Ro_mid = Ro[_i]
                break
        for _f in cylindres_coax or []:
            _rf = _f.get("radius_mm")
            if not isinstance(_rf, (int, float)):
                _rf = float(_f["diameter_mm"]) / 2.0 if isinstance(_f.get("diameter_mm"), (int, float)) else None
            if _rf is None or abs(float(_rf) - _rmin) > 0.06:
                continue
            if _Ro_mid is not None and float(_rf) >= float(_Ro_mid) - 0.01:
                continue  # le cylindre adjacent EST l'enveloppe extérieure
            _of = _vec3(_f.get("origin_mm")) or (0.0, 0.0, 0.0)
            _so = _dot([float(x) for x in _of], axe57)
            _boxf = _f.get("face_box_size_mm") or []
            _laxf = float(_boxf[A57]) if len(_boxf) == 3 and isinstance(_boxf[A57], (int, float)) else 0.0
            for (_sa, _sb) in ((_so, _so + _laxf), (_so - _laxf, _so)):
                _lo, _hi = min(_sa, _sb), max(_sa, _sb)
                if _lo < smin - 0.1 or _hi > smax + 0.1:
                    continue  # span hors boîte modèle = mauvaise direction
                if not (_hi < _scone - _axl - 0.1 or _lo > _scone + _axl + 0.1):
                    return True  # adjacent au cône, sous l'enveloppe
    except Exception:
        return False
    return False


def _cloture_chaines137(dimensions, sizes_local, axe_diam_local=None, sans_overall=False):
    """§137 Phase C (étapes 6-7 du workflow arbre) : fermeture des
    chaînes APRÈS le schéma §123 — (7) encombrement d'axe absent du
    plan -> ajouté entre parenthèses (cote de référence, jamais
    pilotante) ; (6) audits de couverture journalisés dans les notes
    du plan (Ø de tronçon tourné sans cote couvrante, longueur de
    filetage extérieur borgne absente) — AUCUNE valeur inventée :
    ce qui n'est pas synthétisable est signalé, pas fabriqué.
    Retourne (dimensions, notes)."""
    out = list(dimensions)
    notes: list[str] = []
    # Pièce profilée (§100) : les encombrements de section sont
    # retirés à dessein (bulle profil) — ne pas les ré-ajouter.
    _vals_overall = {round(float(d["value_mm"]), 3) for d in out
                     if d.get("kind") == "overall" and isinstance(d.get("value_mm"), (int, float))}
    for _axe in (() if sans_overall else "XYZ"):
        _val = sizes_local.get(_axe) if isinstance(sizes_local, dict) else None
        if not isinstance(_val, (int, float)) or float(_val) <= 0:
            continue
        if any(d.get("kind") == "overall" and d.get("axis") == _axe for d in out):
            continue
        if round(float(_val), 3) in _vals_overall:
            continue  # même valeur déjà en overall (ex. pièce ronde Y=Z) : pas de doublon parenthésé
        _base = f"Ø{_fmt_cote(float(_val))}" if _axe == axe_diam_local else _fmt_cote(float(_val))
        out.append({
            "kind": "overall", "axis": _axe,
            "value_mm": round(float(_val), 4), "view": None, "entities": [],
            "label": f"({_base})", "texte_all": f"({_base})",
            "parentheses": True,  # §137 étape 7 : référence, la pose l'écrit « (val) »
        })
        notes.append(f"Encombrement {_axe} absent du plan : ajouté entre parenthèses "
                     f"({_base}) — cote de référence (§137 étape 7).")
    _couverts: set = set()
    for _d in out:
        if _d.get("kind") in ("diameter", "diameter_profil", "overall") \
                and isinstance(_d.get("value_mm"), (int, float)):
            _couverts.add(round(float(_d["value_mm"]), 3))
        if _d.get("kind") == "thread" and isinstance(_d.get("nominal_mm"), (int, float)):
            _couverts.add(round(float(_d["nominal_mm"]), 3))
    for _d in out:
        if _d.get("kind") != "turned_segment":
            continue
        _m = re.search(r"Ø\s*(\d+(?:[.,]\d+)?)", str(_d.get("label") or ""))
        if _m and round(float(_m.group(1).replace(",", ".")), 3) not in _couverts:
            notes.append(f"Chaîne tournée : le Ø{_m.group(1)} du tronçon « {_d.get('label')} » "
                         "n'a pas de cote de diamètre/filetage couvrante dans le plan "
                         "(audit §137 étape 6) — non synthétisée sans points radiaux (§57).")
    _longueurs = [str(_d.get("label") or "") for _d in out if _d.get("kind") == "thread_length"]
    for _d in out:
        if _d.get("kind") != "thread" or _d.get("interne") or _d.get("traversant"):
            continue
        _prof = _d.get("depth_mm")
        _des = _d.get("designation") or ""
        if isinstance(_prof, (int, float)) and _prof > 0 and _des \
                and not any(_des in _lab for _lab in _longueurs):
            notes.append(f"Longueur du filetage extérieur {_des} (profondeur "
                         f"{_fmt_cote(float(_prof))}) absente du plan — audit §137 "
                         "étape 6 (§57 ne l'a pas émise : tronçon coaxial manquant).")
    return out, notes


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
    planaires = mg.get("planar_faces") or []
    max_mm = bbox.get("max_mm") or [float(min_mm[i] or 0.0) + float(size_xyz[i] or 0.0)
                                    for i in range(3)]
    coniques = mg.get("conical_faces") or []
    toriques = mg.get("toroidal_faces") or []
    threads = mg.get("model_cosmetic_threads") or []

    # §136 Phase B : faits de l'arbre de création (feature_tree §134) —
    # priorité arbre pour désignation/profondeur des filetages,
    # intentions chanfrein/congé en champs joints. Jamais bloquant :
    # arbre absent/pauvre -> listes vides, planner B-Rep inchangé.
    _faits136: dict = {}
    try:
        import arbre_modele as _arb136
        _faits136 = _arb136.faits_arbre(data) or {}
    except Exception:
        _faits136 = {}
    _threads_arbre136 = _faits136.get("threads") or []
    _chamfers_arbre136 = _faits136.get("chamfers") or []
    _fillets_arbre136 = _faits136.get("fillets") or []
    _utilises136: set = set()
    _chamfers_utilises136: set = set()
    _fillets_utilises136: set = set()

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

    # --- Détection pièce de révolution (§57) --------------------------------
    # Axe de révolution : faces Rev*/toroïdales ; le groupe coaxial aux plus
    # gros diamètres donne la ligne d'axe de référence.
    _tourne57 = False
    _A57 = None
    _axe57 = None      # unitaire signée +e_A (modèle)
    _pt57 = None       # point sur la ligne d'axe
    _groupe57 = None
    _rev_candidates = [f for f in cylindres
                       if str(f.get("source_feature_type") or "").startswith("Rev")]
    _rev_candidates += list(toriques)
    if _rev_candidates:
        _dom57: dict[int, int] = {}
        for _f57 in _rev_candidates:
            _u57 = _norme(_vec3(_f57.get("axis")) or (0.0, 0.0, 0.0))
            if _u57 is None:
                continue
            _k57 = max(range(3), key=lambda i: abs(_u57[i]))
            if abs(_u57[_k57]) > 0.9:
                _dom57[_k57] = _dom57.get(_k57, 0) + 1
        if _dom57:
            _A57 = max(_dom57, key=lambda k: _dom57[k])
            _e57 = tuple(1.0 if k == _A57 else 0.0 for k in range(3))
            _cands_g57 = [g for g in groupes if abs(_dot(g["axis"], _e57)) > 0.999]
            if _cands_g57:
                _groupe57 = max(
                    _cands_g57,
                    key=lambda g: sum(float(f.get("diameter_mm") or 0.0) for f in g["faces"]))
                _tourne57 = True
                _axe57 = _e57
                _pt57 = _groupe57["point"]

    # --- §79/§80 : type de pièce (demande utilisateur) --------------------
    # Vocabulaire atelier : tôlerie (features de pli) > soudé
    # (construction soudée) > tournage (révolution §57) > fraisage
    # (prismatique, par défaut). _profils79 = sous-cas du soudé à
    # profilés standards (bulle §72, positions retirées §79).
    # Exposé dans le plan, le résumé et le journal de pose.
    _profils79 = bool(mg.get("is_weldment") and mg.get("profile_names"))
    _type_piece79 = (
        "tôlerie" if any(str(f.get("source_feature_type") or "")
                         in ("SketchBend", "OneBend") for f in cylindres)
        else "soudé" if mg.get("is_weldment")
        else "tournage" if _tourne57
        else "fraisage")

    def _dist_pt_axe57(pt) -> float:
        if not _tourne57:
            return 1e18
        _w = [float(pt[k]) - float(_pt57[k]) for k in range(3)]
        _t = _dot(_w, _axe57)
        return math.sqrt(max(sum(x * x for x in _w) - _t * _t, 0.0))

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
        # §77 (terrain, point 2) : usinage traversant (end_condition SW
        # 1 = ThroughAll) -> on ne mentionne NI profondeur NI longueur,
        # même si une blind_depth traîne dans l'extraction.
        _travers77 = (thr.get("end_condition") == 1)
        if _travers77:
            prof = None
        # §136 : l'arbre prime sur la désignation/profondeur B-Rep
        # (même nominal) — source lue dans la fonction du modèle.
        _ft136 = None
        for _cand136 in _threads_arbre136:
            if id(_cand136) in _utilises136:
                continue
            _nomc136 = _cand136.get("nominal_mm")
            if (isinstance(nominal, (int, float)) and isinstance(_nomc136, (int, float))
                    and abs(float(_nomc136) - float(nominal)) <= 0.05):
                _ft136 = _cand136
                break
            if nominal is None and designation and _cand136.get("designation") == designation:
                _ft136 = _cand136
                break
        if _ft136 is not None:
            _utilises136.add(id(_ft136))
            if _ft136.get("designation"):
                designation = _ft136["designation"]
            if isinstance(_ft136.get("nominal_mm"), (int, float)):
                nominal = float(_ft136["nominal_mm"])
            if isinstance(_ft136.get("depth_mm"), (int, float)) and not _travers77:
                prof = float(_ft136["depth_mm"])
        g = groupe_du_thread(thr)
        entites = [f.get("face_id") for f in g["faces"]] if g else []
        info = {"designation": designation, "nominal_mm": nominal,
                "depth_mm": prof, "traversant": bool(_travers77 or prof is None),
                "parent_feature_name": thr.get("parent_feature_name"),
                "parent_type": str(thr.get("parent_feature_type") or ""),
                "groupe": g}
        threads_infos.append(info)
        _dim_f = {
            "kind": "thread", "axis": g["axe_local"] if g else None,
            "designation": designation, "nominal_mm": nominal,
            "depth_mm": prof, "traversant": bool(_travers77 or prof is None),
            "view": None, "entities": entites,
            "label": designation + (f" (prof. {_fmt_cote(prof)})" if prof else ""),
        }
        if "holewzd" in str(thr.get("parent_feature_type") or "").lower():
            # Taraudage HoleWizard : appel au format natif (§58,
            # demande utilisateur). En vue de face, la pose utilise
            # l'outil « symbole pour le perçage » (AddHoleCallout2,
            # §61) ; ce littéral résolu est le REPLI quand l'outil
            # est indisponible : pas de classe « - 6H » (jamais sur
            # leurs plans, §61) et <HOLE-DEPTH> que SW résout en
            # symbole de profondeur (le caractère ↧ ne s'affiche pas
            # partout). Rendu : « G1/8 <HOLE-DEPTH> 19,46 ».
            _court = designation
            for _pref in ("Trou taraudé ", "Taraudage ", "Filetage "):
                if _court.startswith(_pref):
                    _court = _court[len(_pref):].strip()
                    break
            _dim_f["label"] = _court + (f" prof. {_fmt_cote(prof)}" if prof else "")
            _dim_f["thread_callout_literal"] = (
                f"{_court} <HOLE-DEPTH> {_fmt_cote(prof).replace('.', ',')}"
                if prof else f"{_court}")
        # Taraudage interne (perçage < nominal) ou extérieur (§61 :
        # l'appel de perçage ne vaut qu'en vue de face ; en coupe, un
        # taraudage interne se cote Ø du perçage + longueur).
        _faces61 = [f for f in (g["faces"] if g else [])
                    if isinstance(f.get("diameter_mm"), (int, float))]
        _sous61 = [f for f in _faces61 if float(f["diameter_mm"]) <= float(nominal) + 0.05] if nominal else []
        _choisie61 = (max(_sous61, key=lambda f: float(f["diameter_mm"])) if _sous61
                      else (min(_faces61, key=lambda f: abs(float(f["diameter_mm"]) - float(nominal)))
                            if _faces61 and nominal else None))
        _dim_f["interne"] = bool(
            _choisie61 is not None and float(_choisie61["diameter_mm"]) < float(nominal) - 0.02)
        if _dim_f.get("interne") and prof and not _travers77:
            # §132 (référence test2 : « M4x0.7 » nu en coupe, profondeur en cote axiale « 8 ») : plus de « prof. » dans l'inscription du taraudage — la profondeur part en cote axiale à la pose (cotation_pose, bloc profondeur §112/§132).
            _dim_f["profondeur_en_longueur"] = True
            _dim_f["label"] = designation
        if _ft136 is not None:  # §136 : provenance arbre
            _dim_f["source_arbre"] = _ft136.get("feature_name") or "feature_tree"
            if isinstance(_ft136.get("pitch_mm"), (int, float)):
                _dim_f["pitch_mm"] = _ft136["pitch_mm"]
            for _k136 in ("drill_diameter_mm", "drill_depth_mm", "drill_point_deg"):
                if isinstance(_ft136.get(_k136), (int, float)):
                    _dim_f[_k136] = _ft136[_k136]
            if isinstance(_ft136.get("cosmetic_diameter_mm"), (int, float)):  # §143 : Ø mineur représenté (longueur filetée)
                _dim_f["cosmetic_diameter_mm"] = _ft136["cosmetic_diameter_mm"]
        dimensions.append(_dim_f)
        if g is None:
            notes.append(f"Filetage {designation or '?'} non rattaché à un cylindre "
                         "(feature parente introuvable dans les faces cylindriques).")

    # §136 Phase B : filetages lus dans l'arbre sans équivalent B-Rep
    # (ex. taraudage M4 dont aucune face Ø4 n'existe en coupe — trou
    # V133) : ajoutés au plan, rattachés au groupe portant le foret
    # (taraudage) ou le Ø nominal (extérieur). Points et thread_length
    # sont générés plus bas (§57) par le même chemin que les B-Rep.
    for _ft136 in _threads_arbre136:
        if id(_ft136) in _utilises136:
            continue
        _des136 = _ft136.get("designation") or ""
        _nom136 = _ft136.get("nominal_mm")
        if not _des136 or not isinstance(_nom136, (int, float)):
            continue
        _prof136 = _ft136.get("depth_mm")
        _prof136 = float(_prof136) if isinstance(_prof136, (int, float)) and _prof136 > 0 else None
        _cible136 = _ft136.get("drill_diameter_mm") or float(_nom136)
        _g136 = None
        for _gcand in groupes:
            if any(isinstance(_fc1.get("diameter_mm"), (int, float))
                   and abs(float(_fc1["diameter_mm"]) - float(_cible136)) <= 0.06
                   for _fc1 in _gcand["faces"]):
                _g136 = _gcand
                break
        _int136 = _ft136.get("interne")
        if _int136 is None:
            _int136 = bool(_ft136.get("drill_diameter_mm"))
        _dim136 = {
            "kind": "thread", "axis": _g136["axe_local"] if _g136 else None,
            "designation": _des136, "nominal_mm": float(_nom136),
            "depth_mm": _prof136, "traversant": _prof136 is None,
            "view": None,
            "entities": [f.get("face_id") for f in _g136["faces"]] if _g136 else [],
            "label": _des136, "interne": bool(_int136),
            "source_arbre": _ft136.get("feature_name") or "feature_tree",
        }
        if isinstance(_ft136.get("pitch_mm"), (int, float)):
            _dim136["pitch_mm"] = _ft136["pitch_mm"]
        for _k136 in ("drill_diameter_mm", "drill_depth_mm", "drill_point_deg"):
            if isinstance(_ft136.get(_k136), (int, float)):
                _dim136[_k136] = _ft136[_k136]
        if isinstance(_ft136.get("cosmetic_diameter_mm"), (int, float)):  # §143
            _dim136["cosmetic_diameter_mm"] = _ft136["cosmetic_diameter_mm"]
        if _dim136["interne"] and _prof136:
            _dim136["profondeur_en_longueur"] = True  # §132 : axiale séparée à la pose
        threads_infos.append({
            "designation": _des136, "nominal_mm": float(_nom136),
            "depth_mm": _prof136, "traversant": _prof136 is None,
            "parent_feature_name": _ft136.get("parent_feature_name"),
            "parent_type": str(_ft136.get("source") or ""),
            "groupe": _g136})
        dimensions.append(_dim136)
        notes.append(f"Filetage {_des136} lu dans l'arbre de création "
                     f"(feature {_ft136.get('feature_name') or '?'}) : ajouté au plan (§136).")

    # --- 3a) Rainures : paires de demi-cylindres d'une même feature --------
    # Une rainure (oblongue) = 2 faces cylindriques en demi-cylindre
    # (boîte transverse 2R × R), même feature, même rayon, axes
    # parallèles. On la cote par sa LARGEUR (2R, entre les faces
    # latérales planes), jamais par un Ø sur les extrémités (§53 :
    # « la rainure a une largeur, elle n'a pas à m'indiquer Ø10 »).
    slots = []
    slot_face_ids = set()
    _par_feat: dict[str, list] = {}
    for f in cylindres:
        if isinstance(f.get("diameter_mm"), (int, float)) and f.get("source_feature_name"):
            _par_feat.setdefault(str(f["source_feature_name"]), []).append(f)
    for _nom, _faces in _par_feat.items():
        for _i in range(len(_faces)):
            for _j in range(_i + 1, len(_faces)):
                fa, fb = _faces[_i], _faces[_j]
                if fa.get("face_id") in slot_face_ids or fb.get("face_id") in slot_face_ids:
                    continue
                if abs(float(fa["diameter_mm"]) - float(fb["diameter_mm"])) > 0.01:
                    continue
                aa = _norme(_vec3(fa.get("axis")) or (0.0, 0.0, 0.0))
                ab = _norme(_vec3(fb.get("axis")) or (0.0, 0.0, 0.0))
                if aa is None or ab is None:
                    continue
                if abs(abs(sum(aa[k] * ab[k] for k in range(3))) - 1.0) > 0.01:
                    continue
                boxa = fa.get("face_box_size_mm") or []
                boxb = fb.get("face_box_size_mm") or []
                if len(boxa) != 3 or len(boxb) != 3:
                    continue
                ax_idx = max(range(3), key=lambda k: abs(aa[k]))
                trans = [k for k in range(3) if k != ax_idx]
                r = float(fa["radius_mm"]) if isinstance(fa.get("radius_mm"), (int, float)) \
                    else float(fa["diameter_mm"]) / 2.0

                def _demi72(_box72):
                    return (max(float(_box72[trans[0]]), float(_box72[trans[1]])) >= 1.5 * r
                            and min(float(_box72[trans[0]]), float(_box72[trans[1]])) <= 1.3 * r)

                # §72 : les DEUX extrémités doivent paraître demi-cylindres.
                # Terrain test5 : un trou plein Ø10 apparié à un trou
                # tronqué au pli -> « rainure » fantôme et Ø10 perdu.
                if r <= 0 or not (_demi72(boxa) and _demi72(boxb)):
                    continue
                w_idx = trans[0] if float(boxa[trans[0]]) >= float(boxa[trans[1]]) else trans[1]
                slots.append({"faces": [fa, fb], "r": r, "w_idx": w_idx, "ax_idx": ax_idx})
                slot_face_ids.add(fa.get("face_id"))
                slot_face_ids.add(fb.get("face_id"))

    # Groupes radiaux sur pièce tournée (§57) : axe perpendiculaire à l'axe
    # de révolution et sécant de cette ligne (perçage radial traversant le
    # centre). Leurs positions seront cotées au §8, pas au §6 générique.
    _radial57: list[dict] = []
    if _tourne57:
        for g in groupes:
            if g is _groupe57 or abs(_dot(g["axis"], _axe57)) > 0.01:
                continue
            if all(_est_conge_cylindre(f) for f in g["faces"]):
                continue
            if all(f.get("face_id") in slot_face_ids for f in g["faces"]):
                continue
            _p1, _d1, _p2, _d2 = g["point"], g["axis"], _pt57, _axe57
            _rv = [_p1[k] - _p2[k] for k in range(3)]
            _aa, _bb, _cc = _dot(_d1, _d1), _dot(_d1, _d2), _dot(_d2, _d2)
            _dd, _ee = _dot(_d1, _rv), _dot(_d2, _rv)
            _den = _aa * _cc - _bb * _bb
            if abs(_den) < 1e-9:
                continue
            _ss = (_bb * _ee - _cc * _dd) / _den
            _tt = (_aa * _ee - _bb * _dd) / _den
            _dist57 = math.dist([_p1[k] + _ss * _d1[k] for k in range(3)],
                                [_p2[k] + _tt * _d2[k] for k in range(3)])
            if _dist57 <= 0.5:
                _radial57.append(g)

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
        if _tourne57 and abs(_dot(g["axis"], _axe57)) > 0.999:
            continue  # Ø coaxiaux : cotés en profil (§57, tronçons tournés)
        par_diam: dict[float, list] = {}
        for f in g["faces"]:
            if _est_conge_cylindre(f):
                continue
            if f.get("face_id") in slot_face_ids:
                continue  # extrémité de rainure : cotée en largeur (§53)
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
        _dim_r136 = {
            "kind": "radius", "axis": axe_local_dom(_vec3(faces_c[0].get("axis")) or (0, 0, 1)),
            "value_mm": round(float(rval), 4), "count": len(faces_c),
            "designation": f"R{_fmt(rval)}",
            "view": None, "entities": [f.get("face_id") for f in faces_c],
            "label": f"R{_fmt_cote(rval)}" + (f" (×{len(faces_c)})" if len(faces_c) > 1 else ""),
        }
        for _fi136 in _fillets_arbre136:  # §136
            if id(_fi136) in _fillets_utilises136:
                continue
            _rv136 = _fi136.get("radius_mm")
            if isinstance(_rv136, (int, float)) and abs(float(_rv136) - float(rval)) <= 0.06:
                _fillets_utilises136.add(id(_fi136))
                _dim_r136["rayon_arbre_mm"] = round(float(_rv136), 4)
                _dim_r136["source_arbre"] = _fi136.get("feature_name") or "feature_tree"
                break
        dimensions.append(_dim_r136)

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
            # §81 terrain test2/test4 : Ø d'embouchure = PETIT rayon de
            # la bande conique pour un chanfrein externe (base sur le
            # cylindre adjacent au rayon max de la boîte), GRAND rayon
            # pour un chanfrein interne (base sur l'alésage au rayon
            # min). Avant : r_ref + boîte*tan(45°) = Ø7,6 pour le
            # chanfrein du test2 (r_ref est au plan de la base Ø6).
            # §149 : cet Ø d'embouchure (test2 : 4,4 — égal par
            # coïncidence au Ø du col sous le boss !) ne sert plus
            # qu'aux candidatures d'entités/repli ; l'affichage est
            # jambe × angle (DimXpert, réf. test2 « 0,8 × 45° »).
            _tan81 = math.tan(float(demi))
            _ad81 = max(range(3), key=lambda _k81: abs(axe[_k81]))
            _trans81 = [float(box[_k81] or 0.0) for _k81 in range(3) if _k81 != _ad81]
            if _trans81 and max(_trans81) > 0.05:
                _rmax81 = max(_trans81) / 2.0
            else:
                _rmax81 = float(r_ref) + axial * _tan81
            _rmin81 = max(0.0, _rmax81 - axial * _tan81)
            _mont81 = _mo81 = False
            for _fc81 in cylindres:
                _rc81 = _fc81.get("radius_mm")
                if not isinstance(_rc81, (int, float)) and isinstance(_fc81.get("diameter_mm"), (int, float)):
                    _rc81 = float(_fc81["diameter_mm"]) / 2.0
                if not isinstance(_rc81, (int, float)):
                    continue
                _axc81 = _norme(_vec3(_fc81.get("axis")) or (0.0, 0.0, 0.0))
                if _axc81 is None or abs(_dot(_axc81, axe)) < 0.999:
                    continue
                if abs(float(_rc81) - _rmax81) <= 0.06:
                    _mont81 = True
                elif abs(float(_rc81) - _rmin81) <= 0.06:
                    _mo81 = True
            _interne81 = bool(_mo81 and not _mont81)
            d_ouv = 2.0 * (_rmax81 if _interne81 else _rmin81)
            if d_ouv <= 0.05:
                d_ouv = 2.0 * float(r_ref)
            _dim_ch136 = {
                "kind": "chamfer", "axis": axe_local_dom(axe),
                # §149 : value_mm CONSERVÉ = Ø d'embouchure (compat
                # anciens moteurs/repli) ; affichage DimXpert =
                # jambe axiale × angle (« 0.8 × 45° » test2), jamais
                # « Ø<embouchure> × angle » (4,4 du test2 = Ø du col).
                "value_mm": round(d_ouv, 4), "mouth_diameter_mm": round(d_ouv, 4),
                "angle_deg": round(angle_deg, 3),
                "axial_mm": round(axial, 4), "leg_mm": round(axial, 4),  # §81 + §149
                "designation": f"{_fmt(axial)} × {_fmt(angle_deg)}°",
                "view": None, "entities": [cone.get("face_id")],
                "label": f"{_fmt_cote(axial)} × {_fmt_cote(angle_deg)}°",
            }
            # §136 : intention arbre (C distance×angle) appariée par
            # angle + jambe axiale — jointe en champs. §149 : la
            # désignation B-Rep est désormais jambe × angle, même
            # forme que designation_intention (fin du « Ø4,4 × 45° »).
            _ch_best136 = None
            _ch_score136 = None
            for _ch136 in _chamfers_arbre136:
                if id(_ch136) in _chamfers_utilises136:
                    continue
                _ang136 = _ch136.get("angle_deg")
                _dis136 = _ch136.get("distance_mm")
                if not isinstance(_ang136, (int, float)) or abs(float(_ang136) - angle_deg) > 2.0:
                    continue
                _score136 = abs(float(_ang136) - angle_deg) * 10.0
                if isinstance(_dis136, (int, float)):
                    _score136 += abs(float(_dis136) - axial)
                if _ch_score136 is None or _score136 < _ch_score136:
                    _ch_score136 = _score136
                    _ch_best136 = _ch136
            if _ch_best136 is not None:
                _chamfers_utilises136.add(id(_ch_best136))
                _dim_ch136["intention_distance_mm"] = _ch_best136.get("distance_mm")
                _dim_ch136["intention_angle_deg"] = _ch_best136.get("angle_deg")
                _dim_ch136["source_arbre"] = _ch_best136.get("feature_name") or "feature_tree"
                if isinstance(_ch_best136.get("distance_mm"), (int, float)) \
                        and isinstance(_ch_best136.get("angle_deg"), (int, float)):
                    _dim_ch136["designation_intention"] = (  # §137 : forme d'intention de l'arbre
                        f"{_fmt_cote(float(_ch_best136['distance_mm']))} × "
                        f"{_fmt_cote(float(_ch_best136['angle_deg']))}°")
            dimensions.append(_dim_ch136)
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
        _dim_r136 = {
            "kind": "radius", "axis": axe_local_dom(_vec3(faces_r[0].get("axis")) or (0, 0, 1)),
            "value_mm": round(rval, 4), "count": len(faces_r),
            "designation": f"R{_fmt(rval)}",
            "view": None, "entities": [f.get("face_id") for f in faces_r],
            "label": f"R{_fmt_cote(rval)}" + (f" (×{len(faces_r)})" if len(faces_r) > 1 else ""),
        }
        for _fi136 in _fillets_arbre136:  # §136 : rayon lu dans l'arbre
            if id(_fi136) in _fillets_utilises136:
                continue
            _rv136 = _fi136.get("radius_mm")
            if isinstance(_rv136, (int, float)) and abs(float(_rv136) - float(rval)) <= 0.06:
                _fillets_utilises136.add(id(_fi136))
                _dim_r136["rayon_arbre_mm"] = round(float(_rv136), 4)
                _dim_r136["source_arbre"] = _fi136.get("feature_name") or "feature_tree"
                break
        dimensions.append(_dim_r136)

    # --- 6) Positions des centres (tous axes de groupe, §77) ----------------
    # §77 (terrain test5) : la v1 ne générait les positions que pour les
    # groupes d'axe local Z — les trous sur brides (axe X/Y) restaient
    # sans position, inexploitables en fabrication. Chaînes position/
    # espacement générées par (axe du groupe, axe de position) ; les
    # groupes de plis sont filtrés plus bas (§77 tôlerie).
    _pos77 = [g for g in groupes
              if not all(_est_conge_cylindre(f) for f in g["faces"])
              and not any(g is _rg for _rg in _radial57)]
    if _profils79:  # §80 : sous-cas profilé standard du type soudé
        # §79 : les trous venus du profilé standard (fournis percés par
        # le fournisseur) ne sont pas cotés — ni Ø (§72) ni positions
        # (terrain test1 : le « 17 » sur la coupe donnait l'impression
        # d'une section de profilé cotée). Les usinages (rainure, Ø)
        # gardent leurs positions.
        _pos77 = [g for g in _pos77
                  if not all(f.get("is_from_profile_feature") for f in g["faces"])]
    for _axe_g77 in ("Z", "X", "Y"):
        _gs77 = [g for g in _pos77 if g["axe_local"] == _axe_g77
                 and not (_axe_g77 != "Z" and _tourne57
                          and abs(_dot(g["axis"], _axe57)) > 0.999
                          and _dist_pt_axe57(g["point"]) <= 0.05)]
        if not _gs77:
            continue
        for axe_local in "XYZ":
            if axe_local == _axe_g77:
                continue
            idx_modele = order["XYZ".index(axe_local)]
            bord_min = float(min_mm[idx_modele] or 0.0)
            # positions des centres projetées, distances depuis le bord min
            par_pos: dict[float, list] = {}
            for g in _gs77:
                pos = round(g["point"][idx_modele] - bord_min, 3)
                par_pos.setdefault(pos, []).append(g)
            precedent = 0.0
            origine_txt = f"bord min {axe_local}"
            for pos in sorted(par_pos):
                val = pos - precedent
                if val >= 1.0:  # §63 : écarts < 1 mm = bruit (centres
                    # quasi confondus, terrain test4 : 0,25 partout)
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

    # --- 7) Formes planaires : rainure, poche, chanfrein plat, épaulements --
    # Les faces planes ne portent pas de nom de feature dans l'extraction :
    # on les reconnaît à leur géométrie (normales, offsets dans la bbox).
    # Garde-fou : pièces de révolution exclues (leurs épaulements sont des
    # marches d'arbre déjà couvertes par le profil, corpus §53).
    def _avec(idx, val=1.0):
        v = [0.0, 0.0, 0.0]
        v[idx] = float(val)
        return v

    _off_exclues: dict[int, set] = {0: set(), 1: set(), 2: set()}
    for sl in slots:
        fa = sl["faces"][0]
        r, w_idx, ax_idx = sl["r"], sl["w_idx"], sl["ax_idx"]
        o = _vec3(fa.get("origin_mm")) or (0.0, 0.0, 0.0)
        boxa = fa.get("face_box_size_mm") or [0.0, 0.0, 0.0]

        def _pslot(axial_off, w_off, _o=o, _ax=ax_idx, _w=w_idx):
            p = list(_o)
            p[_ax] += float(axial_off)
            p[_w] += float(w_off)
            return [round(float(x), 4) for x in p]

        _p1, _p2 = _pslot(0.0, -r), _pslot(0.0, r)
        _v1 = [_pslot(float(boxa[ax_idx]), -r), _pslot(float(boxa[ax_idx]), r)]
        dimensions.append({
            "kind": "slot_width", "axis": local_of_model[w_idx],
            "value_mm": round(2.0 * r, 4),
            "label": f"Largeur rainure {_fmt_cote(2.0 * r)}",
            "entities": [f.get("face_id") for f in sl["faces"]],
            "points_mm": [_p1, _p2], "points_variantes_mm": [[_p1, _p2], _v1],
            "measure_dir_mm": _avec(w_idx),
        })
        _off_exclues[w_idx].add(round(float(o[w_idx]) - r, 3))
        _off_exclues[w_idx].add(round(float(o[w_idx]) + r, 3))

    _est_tournee = any(str(f.get("source_feature_type") or "").startswith("Rev")
                       for f in cylindres)
    if not _est_tournee:
        # --- Poche : coins = groupe de congés à axes parallèles ------------
        _par_conge_feat: dict[str, list] = {}
        for f in cylindres:
            if _est_conge_cylindre(f) and f.get("source_feature_name"):
                _par_conge_feat.setdefault(str(f["source_feature_name"]), []).append(f)
        for _nom, _faces in _par_conge_feat.items():
            if len(_faces) < 2:
                continue
            _axes = [_norme(_vec3(f.get("axis")) or (0.0, 0.0, 0.0)) for f in _faces]
            if any(a is None for a in _axes):
                continue
            A = max(range(3), key=lambda k: abs(_axes[0][k]))
            if any(abs(abs(sum(_axes[0][k] * a[k] for k in range(3))) - 1.0) > 0.01
                   for a in _axes):
                continue
            B, C = [k for k in range(3) if k != A]
            _rayons = [float(f["radius_mm"]) for f in _faces
                       if isinstance(f.get("radius_mm"), (int, float))]
            if not _rayons or max(_rayons) - min(_rayons) > 0.01:
                continue
            r = _rayons[0]
            centres = [_vec3(f.get("origin_mm")) or (0.0, 0.0, 0.0) for f in _faces]
            bmin, bmax = min(c[B] for c in centres) - r, max(c[B] for c in centres) + r
            cmin, cmax = min(c[C] for c in centres) - r, max(c[C] for c in centres) + r
            if bmax - bmin < 0.05 or cmax - cmin < 0.05:
                continue
            moyA = sum(c[A] for c in centres) / len(centres)
            fond = None
            for pl in planaires:
                n = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
                oo = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
                if n is None or abs(abs(n[A]) - 1.0) > 0.01:
                    continue
                off = float(oo[A])
                if not (float(min_mm[A]) + 0.01 < off < float(max_mm[A]) - 0.01):
                    continue
                dist = abs(off - moyA)
                if fond is None or dist < fond[0]:
                    fond = (dist, off, pl)
            if fond is None:
                continue
            fondA = fond[1]
            extremeA = float(max_mm[A]) if fondA >= (float(min_mm[A]) + float(max_mm[A])) / 2.0 \
                else float(min_mm[A])
            prof = abs(extremeA - fondA)
            bcen, ccen = (bmin + bmax) / 2.0, (cmin + cmax) / 2.0

            def _pp(a_, b_, c_, _A=A, _B=B, _C=C):
                v = [0.0, 0.0, 0.0]
                v[_A], v[_B], v[_C] = float(a_), float(b_), float(c_)
                return [round(x, 4) for x in v]

            _ids = [f.get("face_id") for f in _faces]

            _sign_ext = 1.0 if fondA >= (float(min_mm[A]) + float(max_mm[A])) / 2.0 else -1.0
            _face_dir = _avec(A, _sign_ext)

            def _ajoute(kind, valeur, pts, label, mdir, ents, variantes=None):
                _dim = {
                    "kind": kind, "axis": local_of_model[mdir],
                    "value_mm": round(float(valeur), 4), "label": label,
                    "entities": ents, "points_mm": pts,
                    "points_variantes_mm": variantes if variantes else [pts],
                    "measure_dir_mm": _avec(mdir),
                }
                if _face_dir is not None:
                    _dim["face_dir_mm"] = _face_dir
                dimensions.append(_dim)

            # Variantes aux COINS de la poche (sommets réels) en plus du
            # milieu d'arête historique : un pick au milieu d'une arête
            # projetée en point (arête parallèle à la vue) est fragile.
            _ajoute("pocket_depth", prof,
                    [_pp(extremeA, bmax, ccen), _pp(fondA, bmax, ccen)],
                    f"Profondeur poche {_fmt_cote(prof)}", A,
                    _ids + [fond[2].get("face_id")],
                    variantes=[[_pp(extremeA, bv, cv), _pp(fondA, bv, cv)]
                               for bv, cv in ((bmax, ccen), (bmax, cmin), (bmax, cmax),
                                              (bmin, ccen), (bmin, cmin), (bmin, cmax))])
            _ajoute("pocket_size", bmax - bmin,
                    [_pp(fondA, bmin, ccen), _pp(fondA, bmax, ccen)],
                    f"Côté poche ({local_of_model[B]}) {_fmt_cote(bmax - bmin)}", B, _ids,
                    variantes=[[_pp(fondA, bmin, cv), _pp(fondA, bmax, cv)]
                               for cv in (ccen, cmin, cmax)])
            _ajoute("pocket_size", cmax - cmin,
                    [_pp(fondA, bcen, cmin), _pp(fondA, bcen, cmax)],
                    f"Côté poche ({local_of_model[C]}) {_fmt_cote(cmax - cmin)}", C, _ids,
                    variantes=[[_pp(fondA, bv, cmin), _pp(fondA, bv, cmax)]
                               for bv in (bcen, bmin, bmax)])
            if bmin - float(min_mm[B]) > 0.05:
                _ajoute("pocket_gap", bmin - float(min_mm[B]),
                        [_pp(extremeA, float(min_mm[B]), ccen), _pp(extremeA, bmin, ccen)],
                        f"Position poche ({local_of_model[B]}) "
                        f"{_fmt_cote(bmin - float(min_mm[B]))}", B, _ids,
                        variantes=[[_pp(extremeA, float(min_mm[B]), cv),
                                    _pp(extremeA, bmin, cv)] for cv in (ccen, cmin, cmax)])
            if cmin - float(min_mm[C]) > 0.05:
                _ajoute("pocket_gap", cmin - float(min_mm[C]),
                        [_pp(extremeA, bcen, float(min_mm[C])), _pp(extremeA, bcen, cmin)],
                        f"Position poche ({local_of_model[C]}) "
                        f"{_fmt_cote(cmin - float(min_mm[C]))}", C, _ids,
                        variantes=[[_pp(extremeA, bv, float(min_mm[C])),
                                    _pp(extremeA, bv, cmin)] for bv in (bcen, bmin, bmax)])
            _off_exclues[A].add(round(fondA, 3))
            _off_exclues[B].update((round(bmin, 3), round(bmax, 3)))
            _off_exclues[C].update((round(cmin, 3), round(cmax, 3)))

        # --- Chanfrein d'angle plat (normale à deux composantes égales) -----
        for pl in planaires:
            n = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
            oo = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
            if n is None:
                continue
            comps = [k for k in range(3) if abs(n[k]) > 0.3]
            if len(comps) != 2:
                continue
            a, b = comps
            if abs(abs(n[a]) - abs(n[b])) > 0.02:
                continue
            k = 3 - a - b
            off = sum(n[i] * float(oo[i]) for i in range(3))
            ca = float(min_mm[a]) if n[a] > 0 else float(max_mm[a])
            cb = float(min_mm[b]) if n[b] > 0 else float(max_mm[b])
            ya = (off - n[a] * ca) / n[b]
            xb = (off - n[b] * cb) / n[a]
            leg_a, leg_b = abs(ca - xb), abs(cb - ya)
            if leg_a < 0.05 or leg_b < 0.05:
                continue
            angle_deg = math.degrees(math.atan2(leg_b, leg_a))
            kmid = (float(min_mm[k]) + float(max_mm[k])) / 2.0

            def _pc(av, bv, kv, _a=a, _b=b, _k=k):
                v = [0.0, 0.0, 0.0]
                v[_a], v[_b], v[_k] = float(av), float(bv), float(kv)
                return [round(x, 4) for x in v]

            _p1, _p2 = _pc(ca, ya, kmid), _pc(xb, cb, kmid)
            dimensions.append({
                "kind": "chamfer_flat", "axis": local_of_model[a],
                "value_mm": round(leg_a, 4), "angle_deg": round(angle_deg, 3),
                "label": f"Chanfrein d'angle {_fmt_cote(leg_a)} × {_fmt_cote(angle_deg)}°",
                "entities": [pl.get("face_id")],
                "points_mm": [_p1, _p2],
                "points_variantes_mm": [[_p1, _p2],
                                       [_pc(ca, ya, float(min_mm[k])), _pc(xb, cb, float(min_mm[k]))],
                                       [_pc(ca, ya, float(max_mm[k])), _pc(xb, cb, float(max_mm[k]))]],
                "measure_dir_mm": _avec(a),
            })

        # --- Épaulements : plans axiaux intérieurs hors poche/rainure -------
        _epau_vus: set = set()
        for pl in planaires:
            n = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
            oo = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
            if n is None:
                continue
            A = max(range(3), key=lambda i: abs(n[i]))
            if abs(abs(n[A]) - 1.0) > 0.01:
                continue
            off = float(oo[A])
            if not (float(min_mm[A]) + 0.01 < off < float(max_mm[A]) - 0.01):
                continue
            if round(off, 3) in _off_exclues.get(A, set()):
                continue
            # Épaulement = vraie marche (surface ≥ 10 % de la section de la
            # bbox perpendiculaire) ; les micro-faces (fonds de perçage,
            # 4116 : 8-13 mm²) ne sont pas des épaulements. Un même offset
            # ne produit qu'une cote.
            _cle_epau = (A, round(off, 3))
            if _cle_epau in _epau_vus:
                continue
            _cross = float(size_xyz[(A + 1) % 3] or 0.0) * float(size_xyz[(A + 2) % 3] or 0.0)
            _aire = pl.get("area_m2")
            if not isinstance(_aire, (int, float)) or _cross <= 0 \
                    or float(_aire) * 1e6 < 0.10 * _cross:
                continue
            _epau_vus.add(_cle_epau)
            val = off - float(min_mm[A])
            B, C = [kk for kk in range(3) if kk != A]
            bmid = (float(min_mm[B]) + float(max_mm[B])) / 2.0
            cmid = (float(min_mm[C]) + float(max_mm[C])) / 2.0

            def _psh(av, bv, cv, _A=A, _B=B, _C=C):
                v = [0.0, 0.0, 0.0]
                v[_A], v[_B], v[_C] = float(av), float(bv), float(cv)
                return [round(x, 4) for x in v]

            _variantes = [[_psh(float(min_mm[A]), bv, cv), _psh(off, bv, cv)]
                          for bv, cv in ((float(max_mm[B]), float(max_mm[C])),
                                         (float(max_mm[B]), cmid),
                                         (bmid, float(max_mm[C])),
                                         (bmid, cmid))]
            dimensions.append({
                "kind": "shoulder_pos", "axis": local_of_model[A],
                "value_mm": round(val, 4),
                "label": f"Épaulement {local_of_model[A]} {_fmt_cote(val)}",
                "entities": [pl.get("face_id")],
                "points_mm": _variantes[0], "points_variantes_mm": _variantes,
                "measure_dir_mm": _avec(A),
            })

    # --- 8) Pièce de révolution (§57) : tronçons, gorges, Ø en profil, ----
    # perçages/taraudages radiaux, longueur de filetage extérieur, méplats.
    # Le profil axial est reconstruit par ENVELOPPE : bornes = offsets des
    # faces planes normales à l'axe (+ extrémités bbox) ; chaque cylindre
    # coaxial est apparié au tronçon de même longueur axiale (l'origine des
    # faces Revolution est le plus souvent l'origine du profil, inutilisable
    # comme station — tolérance large pour absorber chanfreins/congés).
    if _tourne57:
        _A = _A57
        _B57, _C57 = [k for k in range(3) if k != _A]
        _eB57 = tuple(1.0 if k == _B57 else 0.0 for k in range(3))
        _eC57 = tuple(1.0 if k == _C57 else 0.0 for k in range(3))
        _smin57 = float(min_mm[_A] or 0.0)
        _smax57 = float(max_mm[_A] or 0.0)

        def _sur_axe57(s):
            _p = [float(_pt57[0]), float(_pt57[1]), float(_pt57[2])]
            _p[_A] = float(s)
            return tuple(_p)

        def _pt_ax57(s, rho, u):
            _b = _sur_axe57(s)
            return [round(float(_b[k] + float(rho) * float(u[k])), 4) for k in range(3)]

        def _neg57(u):
            return tuple(-float(x) for x in u)

        _bset57 = {_smin57, _smax57}
        for pl in planaires:
            _n57 = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
            if _n57 is None or abs(abs(_dot(_n57, _axe57)) - 1.0) > 0.01:
                continue
            _oo57 = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
            if _smin57 + 0.01 < _oo57[_A] < _smax57 - 0.01:
                _bset57.add(round(float(_oo57[_A]), 3))
        _B57 = sorted(_bset57)
        _nseg57 = len(_B57) - 1

        _cyls_coax57 = []
        for g in groupes:
            if abs(_dot(g["axis"], _axe57)) > 0.999 and _dist_pt_axe57(g["point"]) <= 0.05:
                for f in g["faces"]:
                    if _est_conge_cylindre(f) or f.get("face_id") in slot_face_ids:
                        continue
                    if isinstance(f.get("diameter_mm"), (int, float)):
                        _cyls_coax57.append(f)
        _cyls_coax57.sort(key=lambda f: -float(f["diameter_mm"]))

        _Rout57 = [None] * max(_nseg57, 0)
        _Rin57 = [None] * max(_nseg57, 0)
        _face_seg57: dict[int, tuple] = {}
        # Aires des faces planes normales à l'axe par borne : un épaulement
        # extérieur vaut pi/4*|Rg^2 - Rd^2|, un épaulement d'alésage
        # pi*|Rg^2 - Rd^2| — contraintes physiques pour l'enveloppe (§57).
        _aire_bord57 = [0.0] * len(_B57)
        for pl in planaires:
            _nn57 = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
            if _nn57 is None or abs(abs(_dot(_nn57, _axe57)) - 1.0) > 0.01:
                continue
            _oo57 = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
            _aire57 = pl.get("area_m2")
            if not isinstance(_aire57, (int, float)):
                continue
            for _bi57, _bv57 in enumerate(_B57):
                if abs(float(_oo57[_A]) - _bv57) <= 0.01:
                    _aire_bord57[_bi57] += float(_aire57) * 1e6
                    break

        def _candidats57(f):
            _box57 = f.get("face_box_size_mm") or []
            if len(_box57) != 3:
                return 0.0, []
            _lax57 = float(_box57[_A] or 0.0)
            if _lax57 <= 0.05:
                return 0.0, []
            _tol57 = max(3.5, 0.3 * _lax57)
            _cands = []
            for _i57 in range(_nseg57):
                for _j57 in range(_i57 + 1, _nseg57 + 1):
                    _err57 = abs((_B57[_j57] - _B57[_i57]) - _lax57)
                    if _err57 <= _tol57:
                        _cands.append((_err57, _i57, _j57))
            return _lax57, _cands

        _cands_par_face57: dict[int, tuple] = {}
        for f in _cyls_coax57:
            _lax57, _cands57 = _candidats57(f)
            _cands_par_face57[id(f)] = (_lax57, _cands57)

        def _enveloppe57(assign):
            _Ro = [None] * max(_nseg57, 0)
            for f in _cyls_coax57:
                if id(f) not in assign:
                    continue
                _ii, _jj = assign[id(f)]
                _rr = float(f["diameter_mm"]) / 2.0
                for _kk in range(_ii, _jj):
                    if _Ro[_kk] is None or _rr > _Ro[_kk]:
                        _Ro[_kk] = _rr
            _Ri = [None] * max(_nseg57, 0)
            for f in _cyls_coax57:
                if id(f) not in assign:
                    continue
                _ii, _jj = assign[id(f)]
                _rr = float(f["diameter_mm"]) / 2.0
                for _kk in range(_ii, _jj):
                    if _Ro[_kk] is not None and _rr < _Ro[_kk] - 0.01:
                        if _Ri[_kk] is None or _rr > _Ri[_kk]:
                            _Ri[_kk] = _rr
            return _Ro, _Ri

        def _cout57(assign):
            _Ro, _Ri = _enveloppe57(assign)
            _cout = 0.0
            for f in _cyls_coax57:
                _lax57, _cands57 = _cands_par_face57[id(f)]
                if id(f) not in assign:
                    _cout += 60.0
                else:
                    _ii, _jj = assign[id(f)]
                    _cout += abs((_B57[_jj] - _B57[_ii]) - _lax57)
            for _b57 in range(1, _nseg57):
                _RL, _RR = _Ro[_b57 - 1], _Ro[_b57]
                if _RL is None or _RR is None:
                    continue
                _exp = math.pi / 4.0 * abs(_RL * _RL - _RR * _RR)
                _il = _Ri[_b57 - 1] or 0.0
                _ir = _Ri[_b57] or 0.0
                _exp += math.pi * abs(_il * _il - _ir * _ir)
                _act = _aire_bord57[_b57]
                _ec57 = abs(_act - _exp)
                if _ec57 > 0.25 * _exp + 5.0:
                    _cout += 25.0 + min(_ec57 / (0.25 * _exp + 20.0), 10.0)
            return _cout

        # Affectation initiale : meilleure longueur seule ; puis recherche
        # locale (déplacer un cylindre vers un autre intervalle candidat
        # tant que le coût global — longueurs + aires — diminue).
        _assign57: dict[int, tuple] = {}
        for f in _cyls_coax57:
            _lax57, _cands57 = _cands_par_face57[id(f)]
            if _cands57:
                _cands57.sort()
                _assign57[id(f)] = (_cands57[0][1], _cands57[0][2])
        _cout_courant57 = _cout57(_assign57)
        for _passe57 in range(6):
            _ameliore57 = False
            for f in _cyls_coax57:
                _lax57, _cands57 = _cands_par_face57[id(f)]
                if not _cands57:
                    continue
                _ancien57 = _assign57.get(id(f))
                _meilleur57 = (_cout_courant57, _ancien57)
                for (_err57, _ii57, _jj57) in _cands57:
                    if _ancien57 == (_ii57, _jj57):
                        continue
                    _assign57[id(f)] = (_ii57, _jj57)
                    _c57 = _cout57(_assign57)
                    if _c57 < _meilleur57[0] - 1e-9:
                        _meilleur57 = (_c57, (_ii57, _jj57))
                if _meilleur57[1] is None:
                    _assign57.pop(id(f), None)
                else:
                    _assign57[id(f)] = _meilleur57[1]
                if _meilleur57[0] < _cout_courant57 - 1e-9:
                    _cout_courant57 = _meilleur57[0]
                    _ameliore57 = True
            if not _ameliore57:
                break
        _face_seg57 = dict(_assign57)
        _Rout57, _Rin57 = _enveloppe57(_face_seg57)

        def _runs57(Rtab):
            _runs = []
            _k = 0
            while _k < _nseg57:
                _r = Rtab[_k]
                if _r is None:
                    _k += 1
                    continue
                _j = _k
                while _j + 1 < _nseg57 and Rtab[_j + 1] is not None and abs(Rtab[_j + 1] - _r) <= 0.01:
                    _j += 1
                _runs.append((_B57[_k], _B57[_j + 1], _r, _k, _j + 1))
                _k = _j + 1
            return _runs

        _runs_out57 = _runs57(_Rout57)
        _runs_in57 = _runs57(_Rin57)

        # §137 Phase C : drapeau interne des chanfreins (coupe d'abord
        # à la pose si bouche d'alésage — cf. _chamfer_interne137).
        for _dch137 in dimensions:
            if _dch137.get("kind") != "chamfer":
                continue
            for _c137 in coniques:
                if _c137.get("face_id") in (_dch137.get("entities") or []):
                    _dch137["interne"] = bool(_chamfer_interne137(
                        _c137, _cyls_coax57, _Rout57, _B57, _axe57, _A57, _smin57, _smax57))
                    break

        def _R_out_en57(s):
            for (_s0, _s1, _r, _i0, _j0) in _runs_out57:
                if _s0 - 0.01 <= s <= _s1 + 0.01:
                    return _r
            return None

        def _entites_troncon57(_i0, _j0, _r):
            _ids = []
            for f in _cyls_coax57:
                if id(f) not in _face_seg57:
                    continue
                _fi, _fj = _face_seg57[id(f)]
                if _fi < _j0 and _fj > _i0 and abs(float(f["diameter_mm"]) / 2.0 - _r) <= 0.01:
                    if f.get("face_id") not in _ids:
                        _ids.append(f.get("face_id"))
            return _ids

        def _variantes_axe57(_s0, _s1, _r):
            # §123 (terrain journal-12 RD5/RD7 : deux tronçons de 5 mm
            # posés sur les MÊMES arêtes) : ordre d'essai rentré -> halo
            # -> coin. Le point de coin EXACT est partagé par les deux
            # tronçons adjacents — la sélection y est ambiguë et SW
            # peut accrocher l'arête du voisin ; un point rentré dans
            # le tronçon est sans ambiguïté. Le coin reste en repli.
            _vars = []
            _ins57 = min(0.6, 0.15 * (_s1 - _s0))
            if _s1 - _s0 > 2.0 * _ins57 + 0.05:
                _vars += [[_pt_ax57(_s0 + _ins57, _r, _u), _pt_ax57(_s1 - _ins57, _r, _u)]
                          for _u in (_eB57, _eC57)]
                _vars += [[_pt_ax57(_s0 + _ins57, -_r, _u), _pt_ax57(_s1 - _ins57, -_r, _u)]
                          for _u in (_eB57, _eC57)]
            _halo57 = 0.15
            if _s1 - _s0 > 2.0 * _halo57 + 0.05:
                _vars += [[_pt_ax57(_s0 + _halo57, _r, _u), _pt_ax57(_s1 - _halo57, _r, _u)]
                          for _u in (_eB57, _eC57)]
                _vars += [[_pt_ax57(_s0 + _halo57, -_r, _u), _pt_ax57(_s1 - _halo57, -_r, _u)]
                          for _u in (_eB57, _eC57)]
            _vars += [[_pt_ax57(_s0, _r, _u), _pt_ax57(_s1, _r, _u)] for _u in (_eB57, _eC57)]
            _vars += [[_pt_ax57(_s0, -_r, _u), _pt_ax57(_s1, -_r, _u)] for _u in (_eB57, _eC57)]
            return _vars

        # Tronçons extérieurs (gorges incluses : tronçon de rayon localement
        # minimal) puis intérieurs (alésages, en coupe uniquement).
        for _idx57, (_s0, _s1, _r, _i0, _j0) in enumerate(_runs_out57):
            _lng57 = _s1 - _s0
            if _lng57 <= 0.05:
                continue
            if abs(_s0 - _smin57) <= 0.01 and abs(_s1 - _smax57) <= 0.01:
                continue  # cylindre plein : couvert par l'encombrement axial
            _gorge57 = (0 < _idx57 < len(_runs_out57) - 1
                        and _r < _runs_out57[_idx57 - 1][2] - 0.01
                        and _r < _runs_out57[_idx57 + 1][2] - 0.01)
            _vars57 = _variantes_axe57(_s0, _s1, _r)
            dimensions.append({
                "kind": "turned_segment", "axis": local_of_model[_A],
                "value_mm": round(float(_lng57), 4),
                "label": (f"Largeur gorge {_fmt_cote(_lng57)}" if _gorge57
                          else f"Tronçon Ø{_fmt_cote(2.0 * _r)} L{_fmt_cote(_lng57)}"),
                "entities": _entites_troncon57(_i0, _j0, _r),
                "points_mm": _vars57[0], "points_variantes_mm": _vars57,
                "measure_dir_mm": list(_axe57),
            })
        for (_s0, _s1, _r, _i0, _j0) in _runs_in57:
            _lng57 = _s1 - _s0
            if _lng57 <= 0.05:
                continue
            if abs(_s0 - _smin57) <= 0.01 and abs(_s1 - _smax57) <= 0.01:
                continue  # alésage traversant plein : Ø seul suffit
            _vars57 = _variantes_axe57(_s0, _s1, _r)
            dimensions.append({
                "kind": "turned_segment", "axis": local_of_model[_A],
                "value_mm": round(float(_lng57), 4),
                "label": f"Tronçon intérieur Ø{_fmt_cote(2.0 * _r)} L{_fmt_cote(_lng57)}",
                "entities": _entites_troncon57(_i0, _j0, _r),
                "points_mm": _vars57[0], "points_variantes_mm": _vars57,
                "measure_dir_mm": list(_axe57), "section_only": True,
            })

        # Encombrement axial : si la chaîne de tronçons couvre toute la
        # longueur, l'encombrement de l'axe est redondant (surcotation
        # 150 = 50+40+7+53) — on le retire, la chaîne fait foi.
        if _runs_out57:
            _couvre57 = (abs(_runs_out57[0][0] - _smin57) <= 0.01
                         and abs(_runs_out57[-1][1] - _smax57) <= 0.01
                         and all(abs(_runs_out57[_k][1] - _runs_out57[_k + 1][0]) <= 0.01
                                 for _k in range(len(_runs_out57) - 1)))
            if _couvre57:
                _axe_loc57 = local_of_model[_A]
                dimensions[:] = [d for d in dimensions if not (
                    d["kind"] == "overall" and d.get("axis") == _axe_loc57)]
                notes.append("Encombrement axial couvert par la chaîne de tronçons "
                             "tournés (§57) : pas de cote d'encombrement redondante "
                             "sur l'axe de révolution.")

        # Diamètres en profil (Ø entre génératrices opposées), un par valeur.
        _par_diam57: dict[float, list] = {}
        for f in _cyls_coax57:
            _par_diam57.setdefault(round(float(f["diameter_mm"]), 2), []).append(f)
        _non_cotes57 = 0
        def _couvert_filetage57(face, dval):
            # Interne (HoleWzd) : le perçage avant taraudage est couvert.
            # Externe : seul le cylindre fileté lui-même (Ø ≈ nominal) est
            # couvert — les autres tronçons du même groupe tourné ne le sont
            # pas (ils partagent tous le nom de la feature de révolution).
            for _info57 in threads_infos:
                _nom57 = _info57["nominal_mm"]
                _g57 = _info57.get("groupe")
                if _nom57 is None or _g57 is None:
                    continue
                if not any(_ff is face for _ff in _g57["faces"]):
                    continue
                if "HoleWzd" in _info57.get("parent_type", ""):
                    if dval <= _nom57 + _TOL_COVERTURE:
                        return True
                elif abs(dval - _nom57) <= _TOL_COVERTURE:
                    return True
            return False

        for _dval57, _faces_d57 in sorted(_par_diam57.items()):
            if any(_couvert_filetage57(f, _dval57) for f in _faces_d57):
                continue  # couvert par la cote de filetage (cf. §3)
            _r57 = _dval57 / 2.0
            _best57 = None
            for _runs57, _interne57 in ((_runs_out57, False), (_runs_in57, True)):
                for (_s0, _s1, _rr, _i0, _j0) in _runs57:
                    if abs(_rr - _r57) <= 0.01 and (
                            _best57 is None or (_s1 - _s0) > (_best57[1] - _best57[0])):
                        _best57 = (_s0, _s1, _interne57)
            if _best57 is None:
                _non_cotes57 += 1
                continue
            if not _best57[2]:
                # §64 : SURCOTATION INTERDITE (règle maison rappelée au
                # terrain) — si ce cylindre extérieur définit seul
                # l'encombrement radial (Ø == étendue bbox perpendi-
                # culaire atteinte par la face), l'encombrement
                # perpendiculaire le couvre déjà : pas de Ø séparé
                # (terrain test2 : Ø15 en double avec l'overall 15
                # en coupe ; simulation analyseur : couvert, aucun
                # manquant sans le Ø).
                _couvre_ext57 = False
                for _axr57 in [k for k in range(3) if k != _A]:
                    _et57 = float(max_mm[_axr57] or 0.0) - float(min_mm[_axr57] or 0.0)
                    if abs(_dval57 - _et57) > 0.05:
                        continue
                    for _ff57 in _faces_d57:
                        _oo57 = _ff57.get("origin_mm") or []
                        if len(_oo57) == 3 and (
                                abs(float(_oo57[_axr57]) + _r57 - float(max_mm[_axr57] or 0.0)) <= 0.05
                                or abs(float(_oo57[_axr57]) - _r57 - float(min_mm[_axr57] or 0.0)) <= 0.05):
                            _couvre_ext57 = True
                            break
                    if _couvre_ext57:
                        break
                if _couvre_ext57:
                    if _tourne57:
                        # §79 (terrain test2) : en tournage, l'encombrement
                        # radial qui couvre le Ø doit PORTER le « Ø »
                        # (un « 15 » muet se lit comme une largeur ;
                        # l'utilisateur réclame « Ø15 » explicite).
                        for _ov79 in dimensions:
                            # Axes RADIAUX seulement (jamais l'axial,
                            # qui peut valoir 15 en longueur par hasard).
                            if (_ov79.get("kind") == "overall"
                                    and _ov79.get("axis") != local_of_model[_A]
                                    and abs(float(_ov79.get("value_mm") or -1)
                                            - float(_dval57)) <= 0.01):
                                _ov79["texte_all"] = f"Ø{_fmt_cote(_dval57)}"
                                _ov79["label"] = f"Ø{_fmt_cote(_dval57)}"
                        notes.append(
                            f"Ø{_fmt_cote(_dval57)} porté par l'encombrement "
                            f"radial coté Ø{_fmt_cote(_dval57)} (§79 tournage, "
                            f"anti-surcotation §64 conservée).")
                    else:
                        notes.append(
                            f"Ø{_fmt_cote(_dval57)} couvert par l'encombrement "
                            f"perpendiculaire (anti-surcotation §64) : pas de Ø séparé.")
                    continue
            # Stations aux extrémités d'abord (coins sélectionnables
            # en vue de profil ; à mi-silhouette, aucun sommet — §59).
            _sts57 = [_best57[0], _best57[1], (_best57[0] + _best57[1]) / 2.0]
            _vars57 = []
            for _s57 in _sts57:
                _vars57.append([_pt_ax57(_s57, -_r57, _eB57), _pt_ax57(_s57, _r57, _eB57)])
                _vars57.append([_pt_ax57(_s57, -_r57, _eC57), _pt_ax57(_s57, _r57, _eC57)])
            _dim57 = {
                "kind": "diameter_profil", "axis": local_of_model[_A],
                "value_mm": round(float(_dval57), 4),
                "designation": f"Ø{_fmt(_dval57)}",
                "entities": [f.get("face_id") for f in _faces_d57],
                "label": f"Ø{_fmt_cote(_dval57)}",
                "points_mm": _vars57[0], "points_variantes_mm": _vars57,
                "measure_dir_mm": list(_eB57),
            }
            if _best57[2]:
                _dim57["section_only"] = True
            dimensions.append(_dim57)
        if _non_cotes57:
            notes.append(f"{_non_cotes57} diamètre(s) coaxial(aux) sans tronçon "
                         "apparié dans le profil : non cotés en profil (§57).")

        # Longueur de filetage extérieur : la boîte axiale de la face
        # filetée, quand aucun tronçon coté ne la donne déjà (l'analyseur
        # accepte cette valeur — THREAD_LENGTH_MISSING).
        for _dim in list(dimensions):
            if _dim["kind"] != "thread":
                continue
            if _dim.get("traversant"):
                continue  # §77 : filetage traversant — pas de longueur à coter
            _nom57 = _dim.get("nominal_mm")
            if not _nom57:
                continue
            _fc57 = None
            for f in _cyls_coax57:
                if abs(float(f["diameter_mm"]) - float(_nom57)) <= 0.05 and id(f) in _face_seg57:
                    _fc57 = f
                    break
            if _fc57 is None:
                continue
            _box57 = _fc57.get("face_box_size_mm") or []
            if len(_box57) != 3:
                continue
            _boxl57 = float(_box57[_A] or 0.0)
            _i57, _j57 = _face_seg57[id(_fc57)]
            _runl57 = _B57[_j57] - _B57[_i57]
            if _boxl57 <= 0.05:
                continue
            _blind57 = _dim.get("depth_mm")
            if _boxl57 > _runl57 + 0.05:
                # Face plus longue que le tronçon coté (§62 test2 M6 :
                # boîte 7.2, tronçon 2.0) : longueur filetée du modèle
                # (blind_depth) depuis le début du tronçon — l'analyseur
                # accepte cette valeur (THREAD_LENGTH : blind ou boîte).
                if not (isinstance(_blind57, (int, float)) and _blind57 > 0.05
                        and float(_blind57) <= _boxl57 + 0.05):
                    continue
                _val57 = float(_blind57)
                _sa57 = _B57[_j57] - _val57  # §127 (plan de référence test2 : le « 3 » part du haut du boss) : entrée = extrémité extérieure du tronçon, pas son début
            else:
                _val57 = _boxl57
                _sa57 = _B57[_j57] - _val57  # §127 : idem (boîte axiale ancrée à l'entrée)
            if any(abs(float(d.get("value_mm") or -1.0) - _val57) <= 0.05 for d in dimensions):
                continue
            _r57 = float(_fc57["diameter_mm"]) / 2.0
            _vars57 = _variantes_axe57(_sa57, _sa57 + _val57, _r57)
            # §132 (référence test2 : « M6x1.0 » nu, longueur filetée en cote axiale « 3 ») : la profondeur est portée par cette cote axiale — plus de « prof. » dans l'appel du filetage extérieur ni dans son libellé.
            _dim["profondeur_en_longueur"] = True
            _dim["label"] = _dim.get("designation") or _dim["label"]
            dimensions.append({
                "kind": "thread_length", "axis": local_of_model[_A],
                "value_mm": round(float(_val57), 4),
                "label": f"Longueur filetage {_dim.get('designation') or ''} {_fmt_cote(_val57)}",
                "entities": _dim.get("entities") or [_fc57.get("face_id")],
                "points_mm": _vars57[0], "points_variantes_mm": _vars57,
                "measure_dir_mm": list(_axe57),
                "pitch_mm": _dim.get("pitch_mm"),  # §144 : rayon cosmétique à la pose
                "cosmetic_diameter_mm": _dim.get("cosmetic_diameter_mm"),
                "nominal_mm": _dim.get("nominal_mm"),
            })

        # Perçages radiaux : position axiale + profondeur borgne éventuelle.
        for g in _radial57:
            _faces_g57 = [f for f in g["faces"]
                          if isinstance(f.get("diameter_mm"), (int, float))
                          and not _est_conge_cylindre(f)]
            if not _faces_g57:
                continue
            _u57 = g["axis"]
            _sh57 = float(g["point"][_A])
            _Rout_sh57 = _R_out_en57(_sh57)
            if _Rout_sh57 is None:
                continue
            _ids_g57 = [f.get("face_id") for f in g["faces"]]
            _sref57 = _smin57 if (_sh57 - _smin57) <= (_smax57 - _sh57) else _smax57
            _Rref57 = _R_out_en57(_sref57)
            if _Rref57 is not None and abs(_sh57 - _sref57) > 0.05:
                _vars57 = [[_pt_ax57(_sref57, _Rref57, _uu), _pt_ax57(_sh57, _Rout_sh57, _uu)]
                           for _uu in (_u57, _neg57(_u57))]
                dimensions.append({
                    "kind": "radial_hole_pos", "axis": local_of_model[_A],
                    "value_mm": round(abs(float(_sh57 - _sref57)), 4),
                    "label": f"Position perçage radial {_fmt_cote(abs(float(_sh57 - _sref57)))}",
                    "entities": _ids_g57,
                    "points_mm": _vars57[0], "points_variantes_mm": _vars57,
                    "measure_dir_mm": list(_axe57), "plane_dir_mm": list(_u57),
                })
            _r_min57 = min(float(f["diameter_mm"]) for f in _faces_g57) / 2.0
            _fmin57 = min(_faces_g57, key=lambda f: float(f["diameter_mm"]))
            _best57 = None
            for pl in planaires:
                _n57 = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
                if _n57 is None or abs(abs(_dot(_n57, _u57)) - 1.0) > 0.01:
                    continue
                _oo57 = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
                _w57 = [_oo57[k] - float(g["point"][k]) for k in range(3)]
                _t57 = _dot(_w57, _u57)
                _dist57 = math.sqrt(max(sum(x * x for x in _w57) - _t57 * _t57, 0.0))
                if _dist57 > _r_min57 + 0.5:
                    continue
                _ax0 = _sur_axe57(_sh57)
                _rho_b57 = _dot([_oo57[k] - float(_ax0[k]) for k in range(3)], _u57)
                if abs(_rho_b57) >= _Rout_sh57 - 0.05:
                    continue  # débouchant : pas de fond
                if _best57 is None or _dist57 < _best57[0]:
                    _best57 = (_dist57, _rho_b57)
            if _best57 is not None:
                _rho_b57 = _best57[1]
                _sgn57 = 1.0 if _rho_b57 >= 0 else -1.0
                _prof57 = abs(_sgn57 * _Rout_sh57 - _rho_b57)
                _boxu57 = _fmin57.get("face_box_size_mm") or []
                _ud57 = max(range(3), key=lambda k: abs(_u57[k]))
                _boxl57 = float(_boxu57[_ud57] or 0.0) if len(_boxu57) == 3 else 0.0
                if _boxl57 > 0 and abs(abs(-_sgn57 * _Rout_sh57 - _rho_b57) - _boxl57) < abs(_prof57 - _boxl57):
                    _sgn57 = -_sgn57
                    _prof57 = abs(_sgn57 * _Rout_sh57 - _rho_b57)
                if _prof57 > 0.05:
                    _vars57 = [
                        [_pt_ax57(_sh57, _sgn57 * _Rout_sh57, _u57), _pt_ax57(_sh57, _rho_b57, _u57)],
                        [_pt_ax57(_sh57, -_sgn57 * _Rout_sh57, _u57), _pt_ax57(_sh57, -_rho_b57, _u57)],
                    ]
                    dimensions.append({
                        "kind": "radial_hole_depth", "axis": local_of_model[_ud57],
                        "value_mm": round(float(_prof57), 4),
                        "label": f"Profondeur perçage radial {_fmt_cote(_prof57)}",
                        "entities": _ids_g57,
                        "points_mm": _vars57[0], "points_variantes_mm": _vars57,
                        "measure_dir_mm": list(_u57), "plane_dir_mm": list(_axe57),
                    })
        if _radial57:
            notes.append("Perçages radiaux (§57) : position axiale, Ø/taraudage et "
                         "profondeur borgne cotés ; positions angulaires non cotées "
                         "(à placer en coupe ou au rapporteur).")

        # Points de profil (Ø en coupe) pour les Ø/filetages des groupes
        # radiaux : Ø entre les deux génératrices du trou en vue de coupe.
        for _dim in dimensions:
            if _dim["kind"] not in ("diameter", "thread") or "points_mm" in _dim:
                continue
            _ents57 = set(_dim.get("entities") or [])
            _g57 = None
            for g in _radial57:
                if _ents57 & {f.get("face_id") for f in g["faces"]}:
                    _g57 = g
                    break
            if _g57 is None:
                continue
            _sh57 = float(_g57["point"][_A])
            _Rout_sh57 = _R_out_en57(_sh57)
            _rr57 = float(_dim.get("value_mm") or _dim.get("nominal_mm") or 0.0) / 2.0
            if _dim.get("kind") == "thread" and _dim.get("interne"):  # §138 : ancrage foret (faces réelles)
                _dr57b = _dim.get("drill_diameter_mm")
                _nom57b = _dim.get("nominal_mm")
                if isinstance(_dr57b, (int, float)) and isinstance(_nom57b, (int, float)) \
                        and 0 < float(_dr57b) < float(_nom57b):
                    _rr57 = float(_dr57b) / 2.0
            if _Rout_sh57 is None or _rr57 <= 0:
                continue
            _u57 = _g57["axis"]
            _ch57 = _sur_axe57(_sh57)

            def _rim57(_sgn_r, _sgn_u, _ch=_ch57, _rr=_rr57, _Rout=_Rout_sh57, _u=_u57):
                return [round(float(_ch[k] + _sgn_r * _rr * float(_axe57[k])
                                    + _sgn_u * _Rout * float(_u[k])), 4) for k in range(3)]

            _vars57 = [[_rim57(-1, 1), _rim57(1, 1)], [_rim57(-1, -1), _rim57(1, -1)]]
            _dim["points_mm"] = _vars57[0]
            _dim["points_variantes_mm"] = _vars57
            _dim["measure_dir_mm"] = list(_axe57)
            _dim["plane_dir_mm"] = list(_u57)

        # Points de profil pour un filetage extérieur coaxial : Ø nominal
        # entre génératrices au milieu du tronçon fileté (secours sans vue
        # de face, §57 pose).
        for _dim in dimensions:
            if _dim["kind"] != "thread" or "points_mm" in _dim:
                continue
            _nom57 = _dim.get("nominal_mm")
            if not _nom57:
                continue
            _ent57 = [f for f in _cyls_coax57
                      if f.get("face_id") in (_dim.get("entities") or [])]
            if not _ent57:
                _ent57 = list(_cyls_coax57)
            if not _ent57:
                continue
            # Même règle que la pose : perçage avant taraudage (plus
            # grand diamètre <= nominal) sinon face la plus proche.
            _sous57 = [f for f in _ent57 if float(f["diameter_mm"]) <= float(_nom57) + 0.05]
            _fc57 = (max(_sous57, key=lambda f: float(f["diameter_mm"])) if _sous57
                     else min(_ent57, key=lambda f: abs(float(f["diameter_mm"]) - float(_nom57))))
            _rr57 = float(_fc57["diameter_mm"]) / 2.0
            _run57 = None
            _interne57 = False
            for (_s0, _s1, _rr, _i0, _j0) in _runs_out57:
                if abs(_rr - _rr57) <= 0.01:
                    _run57 = (_s0, _s1)
                    break
            if _run57 is None:
                for (_s0, _s1, _rr, _i0, _j0) in _runs_in57:
                    if abs(_rr - _rr57) <= 0.01:
                        _run57 = (_s0, _s1)
                        _interne57 = True
                        break
            if _run57 is None:
                continue
            if _interne57:
                # §132 : taraudage interne coté au diamètre NOMINAL (génératrices au rayon nominal) — l'inscription « M4x0.7 » se décompose autour de 4,0 (§83) ; §138 (pivot débloqué) : si l'arbre donne le foret (drill_diameter_mm §136), points au rayon FORET — faces réelles sélectionnables en coupe, l'inscription part en littéral désignation à la pose (le nominal flottait : parois Ø4,4 relues 4,40 ≠ 4,00 rejetées, journal-19/20/21).
                _dr57 = _dim.get("drill_diameter_mm")
                if isinstance(_dr57, (int, float)) and 0 < float(_dr57) < float(_nom57):
                    _rr57 = float(_dr57) / 2.0
                else:
                    _rr57 = float(_nom57) / 2.0
            _sts57 = [_run57[0], _run57[1], (_run57[0] + _run57[1]) / 2.0]
            _vars57 = []
            for _s57 in _sts57:
                _vars57.append([_pt_ax57(_s57, -_rr57, _eB57), _pt_ax57(_s57, _rr57, _eB57)])
                _vars57.append([_pt_ax57(_s57, -_rr57, _eC57), _pt_ax57(_s57, _rr57, _eC57)])
            _dim["points_mm"] = _vars57[0]
            _dim["points_variantes_mm"] = _vars57
            _dim["measure_dir_mm"] = list(_eB57)
            if _interne57:
                _dim["section_only"] = True

        # Méplats : faces planes radiales coupant l'enveloppe cylindrique.
        _vus_meplat57: set = set()
        for pl in planaires:
            _n57 = _norme(_vec3(pl.get("normal")) or (0.0, 0.0, 0.0))
            if _n57 is None or abs(_dot(_n57, _axe57)) > 0.01:
                continue
            _oo57 = _vec3(pl.get("origin_mm")) or (0.0, 0.0, 0.0)
            _s057 = float(_oo57[_A])
            if not (_smin57 - 0.01 <= _s057 <= _smax57 + 0.01):
                continue
            _R57 = _R_out_en57(_s057)
            if _R57 is None:
                continue
            _ax057 = _sur_axe57(_s057)
            _off57 = [_oo57[k] - float(_ax057[k]) for k in range(3)]
            _d57 = _dot(_off57, _n57)
            if abs(_d57) >= _R57 - 0.02:
                continue
            _w57 = _norme((_axe57[1] * _n57[2] - _axe57[2] * _n57[1],
                            _axe57[2] * _n57[0] - _axe57[0] * _n57[2],
                            _axe57[0] * _n57[1] - _axe57[1] * _n57[0]))
            if _w57 is None or abs(_dot(_off57, _w57)) > 0.25 * _R57:
                continue  # paroi de rainure de clavette plutôt qu'un méplat
            _hw2_57 = _R57 * _R57 - _d57 * _d57
            if _hw2_57 <= 0:
                continue
            _hw57 = math.sqrt(_hw2_57)
            _aire57 = pl.get("area_m2")
            if not isinstance(_aire57, (int, float)) or float(_aire57) * 1e6 < 0.06 * (2.0 * _hw57) ** 2:
                continue  # face trop petite pour la corde : pas un méplat
            _fond_radial57 = False
            for _g57 in _radial57:
                if abs(abs(_dot(_g57["axis"], _n57)) - 1.0) > 0.01:
                    continue
                _wg57 = [_oo57[k] - float(_g57["point"][k]) for k in range(3)]
                _t57 = _dot(_wg57, _g57["axis"])
                _dist57 = math.sqrt(max(sum(x * x for x in _wg57) - _t57 * _t57, 0.0))
                _rmax57 = max(float(f.get("diameter_mm") or 0.0) for f in _g57["faces"]) / 2.0
                if _dist57 <= _rmax57 + 0.5:
                    _fond_radial57 = True
                    break
            if _fond_radial57:
                continue  # fond de perçage radial, pas un méplat
            _cle57 = (round(2.0 * _hw57, 2), round(_R57 + abs(_d57), 2))
            if _cle57 in _vus_meplat57:
                continue  # méplat opposé jumeau : mêmes cotes
            _vus_meplat57.add(_cle57)
            _base57 = [_ax057[k] + _d57 * float(_n57[k]) for k in range(3)]
            _pw57 = [[round(float(_base57[k] - _hw57 * float(_w57[k])), 4) for k in range(3)],
                     [round(float(_base57[k] + _hw57 * float(_w57[k])), 4) for k in range(3)]]
            dimensions.append({
                "kind": "flat_width", "axis": local_of_model[max(range(3), key=lambda k: abs(_w57[k]))],
                "value_mm": round(2.0 * _hw57, 4),
                "label": f"Méplat largeur {_fmt_cote(2.0 * _hw57)}",
                "entities": [pl.get("face_id")],
                "points_mm": _pw57,
                "points_variantes_mm": [_pw57, [_pw57[1], _pw57[0]]],
                "measure_dir_mm": list(_w57), "face_normal_mm": list(_n57),
            })
            _sgn57 = 1.0 if _d57 >= 0 else -1.0
            _ph57 = [[round(float(_base57[k]), 4) for k in range(3)],
                     [round(float(_ax057[k] - _sgn57 * _R57 * float(_n57[k])), 4) for k in range(3)]]
            dimensions.append({
                "kind": "flat_height", "axis": local_of_model[max(range(3), key=lambda k: abs(_n57[k]))],
                "value_mm": round(float(_R57 + abs(_d57)), 4),
                "label": f"Méplat hauteur {_fmt_cote(_R57 + abs(_d57))}",
                "entities": [pl.get("face_id")],
                "points_mm": _ph57,
                "points_variantes_mm": [_ph57],
                "measure_dir_mm": list(_n57), "plane_dir_mm": list(_axe57),
            })
        if _vus_meplat57:
            notes.append("Méplats (§57) : largeur (entre génératrices) et hauteur "
                         "(surface opposée au méplat) cotées ; longueur axiale du "
                         "méplat non cotée (extrémités fraisées non extraites).")

    # --- 7b) Profilé standard (§72) et tôlerie ----------------------------
    # Profilé standard (UPN/IPN/IPE/Bosch/Tube...) d'une pièce
    # mécano-soudée : on ne cote PAS la section du profilé — seulement
    # sa longueur (axe du profilé) et les usinages. La designation va
    # dans une bulle (propriete « Description ») posee par cotation_pose.
    _profil72 = None
    _profile_section_dims100 = []  # §100 : valeurs de section écartées (suppression natif)
    _desig_re72 = re.compile(
        r"(ipn|ipe|hea|heb|upe|upn|uap|bosch|tube|corni[èe]re|profil[ée]?)"
        r"\s*[\d][\dx×X./-]*", re.IGNORECASE)
    _sources72 = ([str(x) for x in (mg.get("profile_names") or [])]
                  + [str(x) for x in (mg.get("weldment_features") or [])])
    for _src72 in _sources72:
        _net72 = re.sub(r"^\s*(CutListFolder|WeldMemberFeat|WeldmentFeature)\s*:\s*", "", _src72)
        _net72 = re.sub(r"<[^>]+>\s*$", "", _net72).strip()
        _m72 = _desig_re72.search(_net72)
        if _m72 and mg.get("is_weldment"):
            _profil72 = re.sub(r"\s+", " ", _m72.group(0)).strip().upper()
            break
    _faces_map72 = {f.get("face_id"): f for f in (cylindres + planaires)}
    if _profil72:
        _axes72 = [_vec3(f.get("axis")) for f in cylindres
                   if f.get("is_from_profile_feature")]
        _axe_loc72 = (axe_local_dom(_axes72[0])
                      if _axes72 and _vec3(_axes72[0]) is not None else "X")

        def _du_profile72(d72):
            _ids72 = d72.get("entities") or []
            return bool(_ids72) and all(
                (_faces_map72.get(e72) or {}).get("is_from_profile_feature")
                for e72 in _ids72)

        _avant72 = len(dimensions)
        # §100 : valeurs des cotes de section écartées — cotation_pose les
        # supprime aussi quand elles viennent du natif (AutoDimension cote
        # tout, y compris la section du profilé : demande utilisateur).
        _profile_section_dims100 = [d for d in dimensions if (
            (d.get("kind") == "overall" and d.get("axis") != _axe_loc72)
            or (d.get("kind") in ("diameter", "diameter_profil", "radius")
                and _du_profile72(d))
            or (d.get("kind") == "shoulder_pos" and d.get("axis") != _axe_loc72))]
        # §102 : + positions des faces de section (cumulées natives)
        _profile_section_dims100 += _valeurs_section102(
            planaires, cylindres, local_of_model, min_mm, max_mm, _axe_loc72)
        dimensions = [d for d in dimensions if not (
            (d.get("kind") == "overall" and d.get("axis") != _axe_loc72)
            or (d.get("kind") in ("diameter", "diameter_profil", "radius")
                and _du_profile72(d))
            or (d.get("kind") == "shoulder_pos" and d.get("axis") != _axe_loc72))]
        _retirees72 = _avant72 - len(dimensions)
        # Texte de la bulle (§72) : propriété « Description » du modèle
        # si elle contient la désignation (workflow mécano-soudé), sinon
        # la désignation elle-même — l'analyseur retrouve le jeton dans
        # les deux cas (PROFILE_NAME_MISSING, notes normalisées).
        _texte_bulle72 = _profil72
        _cands_desc72: list[str] = []
        _props72 = ((mg.get("custom_properties") or {}).get("properties") or {})
        _dv72 = _props72.get("Description")
        if isinstance(_dv72, dict):
            _cands_desc72.append(str(_dv72.get("resolved") or _dv72.get("raw") or ""))
        elif isinstance(_dv72, str):
            _cands_desc72.append(_dv72)
        for _cfg72 in (mg.get("config_custom_properties") or {}).values():
            if not isinstance(_cfg72, dict):
                continue
            _pp72 = _cfg72.get("properties") if isinstance(_cfg72.get("properties"), dict) else _cfg72
            _dv72 = _pp72.get("Description") if isinstance(_pp72, dict) else None
            if isinstance(_dv72, dict):
                _cands_desc72.append(str(_dv72.get("resolved") or _dv72.get("raw") or ""))
            elif isinstance(_dv72, str):
                _cands_desc72.append(_dv72)
        for _cand72 in _cands_desc72:
            if _cand72 and _desig_re72.search(_cand72):
                _texte_bulle72 = re.sub(r"\s+", " ", _cand72).strip()
                break
        dimensions.append({
            "kind": "profile_note", "axis": _axe_loc72, "value_mm": 0.0,
            "view": None, "entities": [], "label": _profil72,
            "profile_designation": _profil72,
            "profile_note_text": _texte_bulle72,
        })
        notes.append(
            f"Profilé standard « {_profil72} » (§72) : section non cotée "
            f"({_retirees72} cote(s) du profilé retirée(s) anti-surcotation) — "
            f"bulle Description ; seule la longueur ({_axe_loc72}) et les "
            "usinages sont cotés.")
    # Tôlerie : les plis ne sont pas des poches — pas de cotes pocket_*.
    # Le reste (encombrements, perçages, découpes) suit le chemin normal.
    _noms_feat72 = " ".join(
        str(f.get("source_feature_name") or "") for f in (cylindres + planaires)).lower()
    _wf72 = " ".join(str(x) for x in (mg.get("weldment_features") or [])).lower()
    if "pli" in _noms_feat72 or "sheet" in _wf72:
        _avant72 = len(dimensions)
        dimensions = [d for d in dimensions
                      if d.get("kind") not in ("pocket_depth", "pocket_size", "pocket_gap")]
        if len(dimensions) < _avant72:
            notes.append(
                "Tôlerie détectée (§72) : cotes de « poche » non générées sur "
                "les plis (positions de plis au relevé manuel) ; "
                "encombrements, perçages et découpes cotés normalement.")
        # Faces de pli (SketchBend/OneBend) et coins brisés (BreakCorner) :
        # ce ne sont pas des alésages — leurs groupes Ø deviennent des
        # rayons intérieurs (min par fonction). Terrain test5 (§72) :
        # « Ø12/Ø6 » posés sur les plis au lieu de R3.
        def _face_pli72(_f72):
            _t72 = str((_f72 or {}).get("source_feature_type") or "")
            return (_t72 in ("SketchBend", "OneBend", "BreakCorner")
                    or "pli" in str((_f72 or {}).get("source_feature_name") or "").lower())

        def _rayon_face72(_f72):
            if isinstance((_f72 or {}).get("radius_mm"), (int, float)):
                return float(_f72["radius_mm"])
            if isinstance((_f72 or {}).get("diameter_mm"), (int, float)):
                return float(_f72["diameter_mm"]) / 2.0
            return None

        _rayons_pli72: dict[str, list] = {}
        _gardees72 = []
        for _d72 in dimensions:
            if _d72.get("kind") in ("diameter", "diameter_profil"):
                _ids72 = _d72.get("entities") or []
                _pli72 = [_e72 for _e72 in _ids72
                          if _face_pli72(_faces_map72.get(_e72))]
                if _pli72 and len(_pli72) == len(_ids72):
                    for _e72 in _pli72:
                        _f72 = _faces_map72.get(_e72) or {}
                        _rayons_pli72.setdefault(
                            str(_f72.get("source_feature_name") or ""), []).append(_f72)
                    continue
                if _pli72:
                    _d72 = dict(_d72)
                    _d72["entities"] = [_e72 for _e72 in _ids72 if _e72 not in _pli72]
            _gardees72.append(_d72)
        dimensions = _gardees72
        for _feat72, _faces72 in sorted(_rayons_pli72.items()):
            _rs72 = [r for r in (_rayon_face72(_f72) for _f72 in _faces72) if r]
            if not _rs72:
                continue
            _rmin72 = min(_rs72)
            _ids_min72 = [_f72.get("face_id") for _f72 in _faces72
                          if _rayon_face72(_f72) is not None
                          and abs(_rayon_face72(_f72) - _rmin72) <= 1e-6]
            dimensions.append({
                "kind": "radius",
                "axis": axe_local_dom(_vec3(_faces72[0].get("axis")) or (0, 0, 1)),
                "value_mm": round(_rmin72, 4), "count": len(_ids_min72),
                "designation": f"R{_fmt(_rmin72)}",
                "view": None, "entities": _ids_min72,
                "label": f"R{_fmt_cote(_rmin72)}" + (f" (×{len(_ids_min72)})" if len(_ids_min72) > 1 else ""),
            })
        if _rayons_pli72:
            notes.append(
                "Tôlerie (§72) : les faces de pli ne sont pas des alésages — "
                "leurs « Ø » sont convertis en rayons intérieurs (R) par pli.")

        # --- §77 : cotation tôlerie utilisable en fabrication -------------
        # Conventions (revue des pratiques, §77) : épaisseur constante
        # portée en NOTE (jamais cotée sur les vues), rayons intérieurs
        # de pli, angles de pli donnés, longueurs de bride mesurées
        # jusqu'à la TANGENTE du pli (référence atelier/première pression),
        # et suppression des positions sur axes de plis + épaulements
        # (références invisibles/illusoires sur une pièce pliée).
        def _unitaire77(_v77):
            _n77 = _vec3(_v77)
            if _n77 is None:
                return None
            _l77 = math.sqrt(sum(_x * _x for _x in _n77))
            return tuple(_x / _l77 for _x in _n77) if _l77 > 1e-12 else None

        _plis77: dict[str, list] = {}
        for _f77 in cylindres:
            # §77 : vrais plis uniquement (le Coin-brisé/BreakCorner est
            # un rayon de coin en plan, pas une bride — terrain test5).
            _tp77 = str(_f77.get("source_feature_type") or "")
            _np77 = str(_f77.get("source_feature_name") or "").lower()
            if _tp77 in ("SketchBend", "OneBend") or (
                    _tp77 != "BreakCorner" and "pli" in _np77):
                _plis77.setdefault(str(_f77.get("source_feature_name") or ""), []).append(_f77)
        _epaisseurs77 = []
        _angles77: list[float] = []
        _tangentes77: list[tuple] = []
        _brides77: list[tuple] = []
        _cles_bride77: set = set()
        _coins77 = [(float(min_mm[0]) if _s77 == 0 else float(max_mm[0]),
                     float(min_mm[1]) if _t77 == 0 else float(max_mm[1]),
                     float(min_mm[2]) if _u77 == 0 else float(max_mm[2]))
                    for _s77 in (0, 1) for _t77 in (0, 1) for _u77 in (0, 1)]
        for _faces_p77 in _plis77.values():
            _rs77 = [r for r in (_rayon_face72(_f) for _f in _faces_p77) if r]
            if _rs77 and max(_rs77) - min(_rs77) > 0.05:
                _epaisseurs77.append(max(_rs77) - min(_rs77))
        for _feat77, _faces_p77 in sorted(_plis77.items()):
            _fi77 = min(_faces_p77, key=lambda _f: (_rayon_face72(_f) or 1e18))
            _ri77 = _rayon_face72(_fi77)
            _a77 = _unitaire77(_fi77.get("axis"))
            _o77 = _vec3(_fi77.get("origin_mm"))
            if _ri77 is None or _a77 is None or _o77 is None:
                continue
            _box77 = _fi77.get("face_box_size_mm") or []
            _ax77 = max(range(3), key=lambda _k: abs(_a77[_k])) if len(_box77) == 3 else None
            _larg77 = float(_box77[_ax77] or 0.0) if _ax77 is not None else 0.0
            _vus77: dict[float, tuple] = {}
            for _pl77 in planaires:
                _n77 = _unitaire77(_pl77.get("normal"))
                _po77 = _vec3(_pl77.get("origin_mm"))
                if _n77 is None or _po77 is None:
                    continue
                if abs(_dot(_n77, _a77)) > 0.02:
                    continue
                _off77 = _dot(_n77, _po77)
                if abs(abs(_dot(_n77, _o77) - _off77) - _ri77) > max(0.05, 0.03 * _ri77):
                    continue
                _k77 = round(_off77, 2)
                if _k77 not in _vus77 or float(_pl77.get("area_m2") or 0) > float(_vus77[_k77][0].get("area_m2") or 0):
                    _vus77[_k77] = (_pl77, _n77, _off77)
            _plans77 = sorted(_vus77.values(),
                              key=lambda _t: -float(_t[0].get("area_m2") or 0))[:2]
            if len(_plans77) == 2:
                _ang77 = 180.0 - math.degrees(math.acos(min(1.0, abs(_dot(_plans77[0][1], _plans77[1][1])))))
                if 5.0 < _ang77 < 179.0:
                    _angles77.append(round(_ang77, 1))
            for (_pl77, _n77, _off77) in _plans77:
                _po77 = _vec3(_pl77.get("origin_mm"))
                if _po77 is None:
                    continue
                _sgn77 = 1.0 if (_off77 - _dot(_n77, _o77)) >= 0 else -1.0
                _np77 = tuple(_n77[_k] - _dot(_n77, _a77) * _a77[_k] for _k in range(3))
                _lnp77 = math.sqrt(sum(_x * _x for _x in _np77))
                if _lnp77 < 1e-9:
                    continue
                _np77 = tuple(_x / _lnp77 for _x in _np77)
                _axt77 = _dot(_a77, tuple(_po77[_k] - _o77[_k] for _k in range(3)))
                _O77 = tuple(_o77[_k] + _axt77 * _a77[_k] for _k in range(3))
                _T77 = tuple(_O77[_k] + _sgn77 * _ri77 * _np77[_k] for _k in range(3))
                # Sens de la bride : de la tangente vers l'intérieur de la
                # face plane (son origine est un point de la face).
                _v77 = tuple(_po77[_k] - _T77[_k] for _k in range(3))
                _u77 = tuple(_v77[_k] - _dot(_v77, _a77) * _a77[_k] for _k in range(3))
                _lu77 = math.sqrt(sum(_x * _x for _x in _u77))
                if _lu77 < 1e-9:
                    continue
                _u77 = tuple(_x / _lu77 for _x in _u77)
                _uf77 = _u77
                _sgnc77 = 1.0
                for _x77 in _n77:
                    if abs(_x77) > 1e-9:
                        _sgnc77 = 1.0 if _x77 > 0 else -1.0
                        break
                _cle_pl77 = (tuple(round(_sgnc77 * _x, 3) for _x in _n77),
                             round(_sgnc77 * _off77, 2))
                _tangentes77.append((_cle_pl77, _T77, _uf77, _fi77, _a77,
                                     float(_pl77.get("area_m2") or 0) * 1e6,
                                     _larg77, _po77))
        if not _epaisseurs77:
            # Repli : plus petite distance entre plans parallèles distincts.
            _par72: dict[tuple, list] = {}
            for _pl77 in planaires:
                _n77 = _unitaire77(_pl77.get("normal"))
                _po77 = _vec3(_pl77.get("origin_mm"))
                if _n77 is None or _po77 is None:
                    continue
                _sgn72 = 1.0
                for _x72 in _n77:
                    if abs(_x72) > 1e-9:
                        _sgn72 = 1.0 if _x72 > 0 else -1.0
                        break
                _nc77 = tuple(_sgn72 * _x for _x in _n77)
                _par72.setdefault(tuple(round(_x, 3) for _x in _nc77), []).append(_dot(_nc77, _po77))
            _gaps72 = []
            for _offs72 in _par72.values():
                _o72s = sorted(set(round(_o, 3) for _o in _offs72))
                _gaps72 += [_o72s[_i + 1] - _o72s[_i] for _i in range(len(_o72s) - 1)
                            if 0.1 < _o72s[_i + 1] - _o72s[_i] <= 8.0]
            if _gaps72:
                _epaisseurs77.append(min(_gaps72))
        # Longueur de bride : les faces planes n'ont ni centroïde ni
        # contour dans l'extraction (origin_mm = point de la surface
        # infinie) — on utilise la surface de la bride tangentée :
        # longueur = surface / étendue le long de l'axe du pli (boîte de
        # la face de pli), exacte pour une bride rectangulaire, moyenne
        # sinon. Direction = normale à la bride dans le plan du profil,
        # signe validé par inclusion dans la bbox modèle (repli : signe
        # vers le point de face). Le dézoom bbox (§77, 1re version :
        # rayons depuis les coins de la bbox) donnait des longueurs
        # fantômes hors pièce — abandonné.
        for (_cle_pl77, _T77, _uf77, _fi77, _a77, _aire77, _extent77,
             _vert77) in _tangentes77:
            if _extent77 < 1.0 or _aire77 <= 0:
                continue
            _L77 = _aire77 / _extent77
            if _L77 < 3.0:
                continue
            # _uf77 = direction tangent->point de face : on la projette
            # perpendiculairement à l'axe du pli pour la direction de bride.
            _u77 = tuple(_uf77[_k] - _dot(_uf77, _a77) * _a77[_k] for _k in range(3))
            _u77 = _unitaire77(_u77)
            if _u77 is None:
                continue
            _dans77 = []
            for _sgn77 in (1.0, -1.0):
                _E77 = tuple(_T77[_k] + _sgn77 * _L77 * _u77[_k] for _k in range(3))
                if all(float(min_mm[_k]) - 1.0 <= _E77[_k] <= float(max_mm[_k]) + 1.0
                       for _k in range(3)):
                    _dans77.append((_sgn77, _E77))
            if not _dans77:
                continue
            if len(_dans77) == 2:
                _sgn77 = 1.0 if _dot(_u77, tuple(_vert77[_k] - _T77[_k]
                                                  for _k in range(3))) >= 0 else -1.0
                _E77 = tuple(_T77[_k] + _sgn77 * _L77 * _u77[_k] for _k in range(3))
            else:
                _sgn77, _E77 = _dans77[0]
            _u77 = tuple(_sgn77 * _x for _x in _u77)
            if _cle_pl77 in _cles_bride77:
                continue
            _cles_bride77.add(_cle_pl77)
            _brides77.append((_L77, _T77, _E77, _u77, _fi77))
        # §77 : une même bride vue par ses deux surfaces (intérieure
        # tangentée à un pli, extérieure à l'autre) -> segments
        # parallèles, même longueur, distants de l'épaisseur : garder
        # un seul (la première occurrence).
        _t_ded77 = (sorted(_epaisseurs77)[len(_epaisseurs77) // 2]
                    if _epaisseurs77 else 0.0)
        _ded77: list = []
        for _b77 in _brides77:
            _L77, _T77, _E77, _u77, _fi77 = _b77
            _dup77 = False
            for (_L2_77, _T2_77, _E2_77, _u2_77, _f2_77) in _ded77:
                if abs(_L77 - _L2_77) > 0.6 or abs(abs(_dot(_u77, _u2_77)) - 1.0) > 0.01:
                    continue
                _w77 = tuple(_T77[_k] - _T2_77[_k] for _k in range(3))
                _dist77 = math.sqrt(max(
                    0.0, sum(_x * _x for _x in _w77) - _dot(_w77, _u2_77) ** 2))
                if _dist77 <= _t_ded77 + 0.6:
                    _dup77 = True
                    break
            if not _dup77:
                _ded77.append(_b77)
        _brides77 = _ded77
        for (_L77, _T77, _E77, _u77, _fi77) in _brides77:
            dimensions.append({
                "kind": "sheet_flange", "axis": axe_local_dom(_u77),
                "value_mm": round(_L77, 4),
                "label": f"Longueur de bride {_fmt_cote(_L77)}",
                "entities": [_fi77.get("face_id")],
                "points_mm": [list(_T77), list(_E77)],
                "points_variantes_mm": [[list(_T77), list(_E77)], [list(_E77), list(_T77)]],
                "measure_dir_mm": list(_u77),
            })

        def _que_pli77(_d77):
            _ids77 = _d77.get("entities") or []
            return bool(_ids77) and all(
                _face_pli72(_faces_map72.get(_e77)) for _e77 in _ids77)

        dimensions = [d for d in dimensions if not (
            (d.get("kind") in ("position", "spacing") and _que_pli77(d))
            or d.get("kind") == "shoulder_pos")]
        if _epaisseurs77:
            _epaisseurs77.sort()
            _ep77 = _epaisseurs77[len(_epaisseurs77) // 2]
            _txt77 = f"Tôlerie ép. {_fmt(_ep77)}"
            _ris77 = sorted({_rayon_face72(min(_fs77, key=lambda _f: (_rayon_face72(_f) or 1e18)))
                             for _fs77 in _plis77.values()})
            _ris77 = [_r for _r in _ris77 if _r]
            if _ris77:
                _txt77 += " — plis R" + "/R".join(_fmt(_r) for _r in _ris77)
            _angs77 = sorted(set(_angles77))
            if _angs77:
                _txt77 += " à " + "°/".join(_fmt(_a) for _a in _angs77) + "°"
            dimensions.append({
                "kind": "sheet_note", "axis": "X", "value_mm": 0.0,
                "view": None, "entities": [], "label": _txt77,
                "profile_note_text": _txt77,
            })
        notes.append(
            "Tôlerie (§77, conventions fabricant) : épaisseur + rayons/angles "
            "de pli en note sur le plan, longueurs de bride jusqu'à la "
            "tangente du pli ; positions sur axes de plis et épaulements "
            "retirés (références inutilisables en atelier).")

    # --- §81 : anti-redondances du plan (terrain test2/test4) ------------
    # Encombrements radiaux en tournage : deux étendues radiales égales
    # = le MÊME diamètre coté deux fois (« Ø15 » en Y et Z test2,
    # « 100 » en X et Y test4) — une seule cote (l'analyseur reconnaît
    # l'équivalence radiale, §81 analyseur).
    if _tourne57 and _A57 is not None:
        _ax_loc81 = local_of_model[_A57]
        _rad81: dict = {}
        _garde81 = []
        for _d81 in dimensions:
            if _d81.get("kind") == "overall" and _d81.get("axis") != _ax_loc81:
                _cle81 = round(float(_d81.get("value_mm") or 0.0), 2)
                if _cle81 in _rad81:
                    # §81 : le Ø (« Ø100 » tournage) est porté par la
                    # cote RETIRÉE -> le transférer à la cote gardée.
                    _gardee81 = _rad81[_cle81]
                    if _d81.get("texte_all") and not _gardee81.get("texte_all"):
                        _gardee81["texte_all"] = _d81["texte_all"]
                        _gardee81["label"] = _d81.get("label") or _gardee81.get("label")
                    notes.append(
                        f"Encombrement radial {_d81.get('axis')} "
                        f"{_fmt_cote(_cle81)} retiré (§81) : même diamètre "
                        f"que l'encombrement {_rad81[_cle81].get('axis')} en tournage "
                        "(anti-redondance).")
                    continue
                _rad81[_cle81] = _d81  # (dict gardé : transfert Ø §81)
            _garde81.append(_d81)
        dimensions = _garde81
    # Rainures de même largeur : une cote ×N (test4 : 8 rainures « 8 »).
    # Espacements identiques sur le même axe : une cote ×N (test4 :
    # « 12 » et « 12,749 » répétés sur le motif de perçages).
    for _kinds81, _par_axe81 in ((("slot_width",), False),
                                 (("spacing",), True)):
        _groupes81: dict = {}
        _garde81 = []
        for _d81 in dimensions:
            if _d81.get("kind") in _kinds81:
                _cle81 = ((round(float(_d81.get("value_mm") or 0.0), 3), _d81.get("axis"))
                          if _par_axe81 else
                          round(float(_d81.get("value_mm") or 0.0), 3))
                if _cle81 in _groupes81:
                    _t81 = _groupes81[_cle81]
                    _t81["count"] = int(_t81.get("count") or 1) + 1
                    for _e81 in (_d81.get("entities") or []):
                        if _e81 not in (_t81.get("entities") or []):
                            _t81.setdefault("entities", []).append(_e81)
                    continue
                _d81 = dict(_d81)
                _d81["count"] = 1
                _groupes81[_cle81] = _d81
            _garde81.append(_d81)
        for _t81 in _groupes81.values():
            if int(_t81.get("count") or 1) > 1:
                _t81["label"] = f"{_t81.get('label')} (×{_t81['count']})"
        dimensions = _garde81

    # §123 : schéma DimXpert maison — features tournées définies une
    # seule fois, doublons retirés, manques synthétisés ou signalés.
    _schema123_rapport = None
    try:
        import schema_dimxpert as _sd123
        _cyls123 = {f.get("face_id"): f for f in cylindres if f.get("face_id")}
        _rec123 = _sd123.reconcilie(dimensions, _cyls123)
        dimensions = _rec123["dimensions"]
        _schema123_rapport = _rec123["rapport"]
        notes.extend(_rec123["notes"])
    except Exception as _e123:  # jamais bloquer le plan pour le schéma
        notes.append(f"Schéma §123 non appliqué ({_e123}) : plan conservé tel quel.")

    # §137 Phase C : clôture des chaînes + encombrements parenthésés
    # (étapes 6-7), après le schéma §123. Jamais bloquant.
    try:
        _axe_diam137 = None
        for _d137 in dimensions:
            if _d137.get("kind") == "overall" and str(_d137.get("texte_all") or "").startswith("Ø"):
                _axe_diam137 = _d137.get("axis")
                break
        if _axe_diam137 is None and _tourne57 and _A57 is not None:
            _axloc137 = local_of_model.get(_A57)
            for _a137 in "XYZ":
                if _a137 != _axloc137:
                    _axe_diam137 = _a137
                    break
        dimensions, _notes137 = _cloture_chaines137(
            dimensions, sizes_local, _axe_diam137,
            sans_overall=bool(_profils79 or _profile_section_dims100))  # §137 : profilé §100
        notes.extend(_notes137)
    except Exception as _e137:
        notes.append(f"Clôture de chaînes §137 non appliquée ({_e137}) : plan conservé tel quel.")

    notes.append("Vue de pose de chaque cote : à déterminer en session "
                 "SolidWorks (matrices modèle→vue absentes des JSON d'extraction).")

    return {
        "schema": SCHEMA,
        "type_piece": _type_piece79,
        "source_drawing": data.get("drawing_file_name"),
        "model_file_name": mg.get("model_file_name"),
        "frame": {"sizes_local_mm": {a: round(sizes_local[a], 4) for a in "XYZ"},
                  "model_axes_for_local": {a: order["XYZ".index(a)] for a in "XYZ"}},
        "dimensions": dimensions,
        "schema_123": _schema123_rapport,  # §123 : rapport du schéma DimXpert maison
        "arbre_faits": _faits136 or None,  # §136 Phase B : faits arbre lus dans le JSON
        "profile_section_dims": [  # §100 : section du profilé non cotée (§72)
            {"kind": d.get("kind"), "axis": d.get("axis"),
             "value_mm": d.get("value_mm")}
            for d in _profile_section_dims100
            if isinstance(d.get("value_mm"), (int, float))],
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
    if plan.get("type_piece"):
        lignes.insert(2, f"Type de pièce : {plan['type_piece']}")

    def section(titre, kind):
        sel = [d for d in dims if d["kind"] == kind]
        if sel:
            lignes.append(titre + " : " + " · ".join(d["label"] for d in sel))

    section("Encombrements", "overall")
    section("Profilé (bulle)", "profile_note")
    section("Note tôlerie", "sheet_note")
    _diams = [d for d in dims if d["kind"] in ("diameter", "diameter_profil")]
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
    _formes = [d for d in dims if d["kind"] in (
        "sheet_flange",
        "slot_width", "pocket_depth", "pocket_size", "pocket_gap",
        "chamfer_flat", "shoulder_pos", "turned_segment", "thread_length",
        "radial_hole_pos", "radial_hole_depth", "flat_width", "flat_height")]
    if _formes:
        lignes.append("Rainure / poche / chanfrein plat / épaulements : "
                      + " · ".join(d["label"] for d in _formes))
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
