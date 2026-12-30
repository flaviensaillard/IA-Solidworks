"""Garde-fou d'affichage du texte rédigé par le modèle (Ollama).

Chantier AFFICHAGE uniquement : ce module ne produit ni ne modifie AUCUN
constat du moteur déterministe. Il vérifie que le texte du modèle ne cite
que des éléments présents dans le rapport dont il est issu — valeurs
dimensionnelles, filetages (M6, M6x1.0, TR20x4...), lettres de datum,
noms de vues, codes de règle. Au moindre élément absent, le texte du
modèle est écarté et remplacé par la liste déterministe des findings.

Le contrôle va dans les deux sens (échec fermé ; un faux positif ne coûte
que le texte du modèle, la liste déterministe s'affiche à la place) :
- COUVERTURE : chaque finding error/warning doit être couvert — au moins
  un de ses éléments distinctifs (valeur, vue, code, filetage, datum)
  doit apparaître dans le texte, sinon rejet avec la liste des non-couverts.
- POLARITÉ : si le finding exprime un manque, le texte doit contenir un
  marqueur de manque dans le même segment que l'élément ; à l'inverse, un
  segment affirmant un manque ou une fausseté sur un élément dont le
  finding ne dit rien est rejeté.

Le modèle ne reçoit plus le JSON du rapport : il reçoit les lignes déjà
rédigées par le code (une par finding, triées par sévérité) et ne fait que
les reformuler. La consigne au modèle n'est PAS le contrôle — le rejet
ci-dessous, dans le code, l'est.

Python pur : aucun import tkinter ni customtkinter, pour être testable
sans écran.
"""

from __future__ import annotations

import re
from collections import Counter

ERREUR = "error"
AVERTISSEMENT = "warning"
_INFO = "info"

_ORDRE_SEVERITE = {ERREUR: 0, AVERTISSEMENT: 1, _INFO: 2}
_LIBELLES = {ERREUR: "Erreur", AVERTISSEMENT: "Avertissement", _INFO: "Info"}

MESSAGE_AUCUNE_ERREUR = "Aucune erreur détectée, tu peux envoyer en fabrication !"

# Valeurs dimensionnelles côté texte du modèle : « 12,5 mm », « Ø12.5 »,
# décimales nues (« C0,8 »), angles (« 45° »).
_RE_DIM_MM = re.compile(r"(\d+(?:[.,]\d+)?)\s*mm\b", re.IGNORECASE)
_RE_DIM_O = re.compile(r"[Øø]\s*(\d+(?:[.,]\d+)?)")
_RE_DECIMAL = re.compile(r"(\d+[.,]\d+)")
_RE_DEGRE = re.compile(r"(\d+(?:[.,]\d+)?)\s*°")
# Filetages : M6, M6x1.0, TR20x4, G1/2...
_RE_FILETAGE = re.compile(
    r"\b(?:M|TR)\d+(?:\s*(?:x|×)\s*\d+(?:[.,]\d+)?)?\b|\bG\d+(?:/\d+)?\b",
    re.IGNORECASE,
)
_RE_CODE = re.compile(r"\b[A-Z][A-Z0-9]+(?:_[A-Z0-9]+)+\b")
_RE_DATUM = re.compile(r"(?i:\bdatum\b|\bréférence\b)\s*[:#]?\s*([A-Z])\b")
_RE_VUE_COUPE = re.compile(r"\bvue en coupe\s+([A-Z]-[A-Z])\b", re.IGNORECASE)
_RE_GUILLEMETS = re.compile(r"[«\"“]([^«»\"”]{1,80})[»\"”]")
_RE_NOMBRE = re.compile(r"\d+(?:[.,]\d+)?")
# Marqueurs de manque (« il manque », « n'est pas cotée », « absent »...),
# côté finding comme côté texte. _RE_FAUX : affirmations de fausseté.
_RE_MANQUE = re.compile(
    r"manque|absent|non[-\s]?cot|pas cot|n['’]est pas|n['’]a pas|"
    r"ne figure pas|n['’]appara[iî]t pas|aucun|aucune|"
    # « sans » seul compte (sans déclaration...), mais pas devant
    # problème/défaut/difficulté/souci/erreur (« coté sans problème »).
    r"\bsans\b(?!\s+(?:problèmes?|problemes?|défauts?|defauts?|"
    r"difficultés?|difficultes?|soucis?|erreurs?)\b)|"
    r"omis|oubli",
    re.IGNORECASE,
)
_RE_FAUX = re.compile(r"\bfaux\b|\bfausse\b|incorrect|erroné|errone", re.IGNORECASE)

# Affirmations « tout va bien » — à ne jamais laisser passer sur des erreurs.
_RE_TOUT_VA_BIEN = re.compile(
    r"aucune erreur|aucun[e]? (?:problème|probleme|défaut|defaut)|"
    r"tout va bien|tout est (?:conforme|parfait|correct)|zéro erreur|zero erreur",
    re.IGNORECASE,
)


def _findings(rapport: object) -> list[dict]:
    if not isinstance(rapport, dict):
        return []
    return [f for f in (rapport.get("findings") or []) if isinstance(f, dict)]


def _norm_nombre(txt: str) -> str:
    """Nombre normalisé : virgule décimale -> point, zéros finaux retirés."""
    t = txt.replace(",", ".").strip()
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    if t.isdigit():
        t = str(int(t))
    return t or "0"


def _norm_filetage(txt: str) -> str:
    """Désignation normalisée : casse, « × » -> x, espaces retirés, 1.0 -> 1."""
    t = txt.casefold().replace("×", "x").replace(",", ".")
    t = re.sub(r"\s+", "", t)
    return re.sub(
        r"(x)(\d+(?:\.\d+)?)",
        lambda m: m.group(1) + _norm_nombre(m.group(2)),
        t,
    )


def _norm_nom(txt: str) -> str:
    """Nom normalisé : espaces (insécables comprises) resserrés, casse pliée."""
    return re.sub(r"\s+", " ", txt).strip().casefold()


def _univers(rapport: dict) -> tuple[set, set, set, set, set]:
    """Éléments citables présents dans le rapport.

    Nombres : toutes les valeurs chiffrées des messages, plus les compteurs
    dérivables (nombre d'erreurs, d'avertissements, total) pour que « 2
    erreurs » ne soit pas suspect. Filetages/codes/datums/vues : extraits
    des mêmes messages avec les mêmes motifs que côté texte.
    """
    findings = _findings(rapport)
    blob = "\n".join(str(f.get("message") or "") for f in findings)

    nombres = {_norm_nombre(m.group(0)) for m in _RE_NOMBRE.finditer(blob)}
    compteurs = Counter(
        str(f.get("severity") or "").casefold() for f in findings)
    for n in (compteurs.get(ERREUR, 0), compteurs.get(AVERTISSEMENT, 0),
              compteurs.get(_INFO, 0), len(findings)):
        nombres.add(str(n))

    filetages = {_norm_filetage(m.group(0)) for m in _RE_FILETAGE.finditer(blob)}
    codes = {str(f.get("rule") or "") for f in findings if f.get("rule")}
    datums = {m.group(1) for m in _RE_DATUM.finditer(blob)}
    vues = set()
    for m in _RE_GUILLEMETS.finditer(blob):
        if "vue" in m.group(1).casefold():
            vues.add(_norm_nom(m.group(1)))
    for m in _RE_VUE_COUPE.finditer(blob):
        vues.add(f"vue en coupe {m.group(1).casefold()}")
    return nombres, filetages, codes, datums, vues


def _vues_du_texte(txt: str) -> set:
    """Noms de vues cités dans un texte : entre guillemets (« Vue… ») ou
    coupes nommées (« vue en coupe A-A »), normalisés."""
    vues = set()
    for m in _RE_GUILLEMETS.finditer(txt):
        if "vue" in m.group(1).casefold():
            vues.add(_norm_nom(m.group(1)))
    for m in _RE_VUE_COUPE.finditer(txt):
        vues.add(f"vue en coupe {m.group(1).casefold()}")
    return vues


def _elements_distinctifs(finding: dict) -> set:
    """Éléments distinctifs d'un finding : son code de règle, ses valeurs
    dimensionnelles, ses filetages, ses datums et ses noms de vues."""
    msg = str(finding.get("message") or "")
    elements = set()
    if finding.get("rule"):
        elements.add(("code", str(finding["rule"])))
    for motif in (_RE_DIM_MM, _RE_DIM_O, _RE_DECIMAL, _RE_DEGRE):
        for m in motif.finditer(msg):
            elements.add(("valeur", _norm_nombre(m.group(1))))
    for m in _RE_FILETAGE.finditer(msg):
        elements.add(("filetage", _norm_filetage(m.group(0))))
    for m in _RE_DATUM.finditer(msg):
        elements.add(("datum", m.group(1)))
    for vue in _vues_du_texte(msg):
        elements.add(("vue", vue))
    return elements


def _segments(texte: str) -> list[str]:
    """Segments de phrase pour la polarité : coupure après . ! ? suivi
    d'espace, ou retour ligne — jamais sur le point d'une décimale
    (« M6x1.0 », « C0.8 » restent entiers)."""
    return [s for s in re.split(r"(?<=[.!?])\s+|\n+", texte) if s.strip()]


def _segment_a_element(segment: str, element: tuple) -> bool:
    genre, cle = element
    if genre == "code":
        return cle in segment
    if genre == "valeur":
        return any(_norm_nombre(m.group(1)) == cle
                   for motif in (_RE_DIM_MM, _RE_DIM_O, _RE_DECIMAL, _RE_DEGRE)
                   for m in motif.finditer(segment))
    if genre == "filetage":
        return any(_norm_filetage(m.group(0)) == cle
                   for m in _RE_FILETAGE.finditer(segment))
    if genre == "datum":
        return any(m.group(1) == cle for m in _RE_DATUM.finditer(segment))
    if genre == "vue":
        return cle in _norm_nom(segment)
    return False


def validate_llm_reply(
    texte: str, rapport: dict
) -> tuple[bool, list[str], list[str]]:
    """Vérifie le texte du modèle contre le rapport dont il est issu.

    Retourne (ok, problèmes, éléments suspects). ok est False dès qu'un seul
    élément cité est absent du rapport (ou que le texte affirme qu'il n'y a
    pas d'erreur alors que le rapport en contient).
    """
    if not isinstance(texte, str) or not texte.strip():
        return False, ["texte du modèle vide"], []

    findings = _findings(rapport)
    nombres, filetages, codes, datums, vues = _univers(rapport)
    suspects: list[str] = []
    problemes: list[str] = []

    def _ajoute(element: str) -> None:
        if element not in suspects:
            suspects.append(element)

    # Valeurs dimensionnelles (mm, Ø, décimales nues, degrés).
    for motif in (_RE_DIM_MM, _RE_DIM_O, _RE_DECIMAL, _RE_DEGRE):
        for m in motif.finditer(texte):
            if _norm_nombre(m.group(1)) not in nombres:
                _ajoute(m.group(0).strip())

    # Filetages (M6, M6x1.0, TR20x4...).
    for m in _RE_FILETAGE.finditer(texte):
        if _norm_filetage(m.group(0)) not in filetages:
            _ajoute(m.group(0).strip())

    # Codes de règle (forme SCREAMING_SNAKE exigée : les acronymes courants
    # sans tiret bas ne sont pas des codes et restent hors contrôle).
    for m in _RE_CODE.finditer(texte):
        if m.group(0) not in codes:
            _ajoute(m.group(0))

    # Lettres de datum.
    for m in _RE_DATUM.finditer(texte):
        if m.group(1) not in datums:
            _ajoute(m.group(0).strip())

    # Noms de vues : coupes nommées et vues citées entre guillemets.
    for m in _RE_VUE_COUPE.finditer(texte):
        if f"vue en coupe {m.group(1).casefold()}" not in vues:
            _ajoute(m.group(0).strip())
    for m in _RE_GUILLEMETS.finditer(texte):
        if "vue" in m.group(1).casefold() and _norm_nom(m.group(1)) not in vues:
            _ajoute(m.group(0).strip())

    # « Tout va bien » alors que le rapport contient des erreurs : rejet.
    if any(str(f.get("severity") or "").casefold() == ERREUR for f in findings):
        if _RE_TOUT_VA_BIEN.search(texte):
            problemes.append(
                "le texte affirme qu'il n'y a pas d'erreur alors que le "
                "rapport contient des erreurs")

    # COUVERTURE + POLARITÉ, pour chaque finding error/warning.
    if texte.strip():
        ens_vues = _vues_du_texte(texte)
        segments = _segments(texte)

        def _present(element: tuple) -> bool:
            genre, cle = element
            if genre == "vue":
                return cle in ens_vues
            if genre == "code":
                return cle in texte
            return _segment_a_element(texte, element)

        for f in findings:
            sev = str(f.get("severity") or "").casefold()
            if sev not in (ERREUR, AVERTISSEMENT):
                continue
            regle = str(f.get("rule") or "?")
            message = " ".join(str(f.get("message") or "").split())
            elements = _elements_distinctifs(f)
            couverts = [e for e in elements if _present(e)]
            if not couverts:
                problemes.append(
                    f"finding non couvert : {regle} — {message[:70]}")
                continue
            # Polarité : le segment mentionnant l'élément doit signaler le
            # manque si le finding l'exprime, et ne doit rien affirmer de
            # tel (manque ou fausseté) dans le cas inverse.
            msg = str(f.get("message") or "")
            segs = [s for s in segments
                    if any(_segment_a_element(s, e) for e in couverts)]
            nom_elem = ", ".join(sorted({c for _g, c in couverts}))
            if _RE_MANQUE.search(msg):
                if not any(_RE_MANQUE.search(s) for s in segs):
                    problemes.append(
                        f"polarité : le manque n'est pas signalé près de "
                        f"{nom_elem} alors que {regle} l'exprime")
            else:
                if any(_RE_MANQUE.search(s) or _RE_FAUX.search(s) for s in segs):
                    problemes.append(
                        f"polarité inversée pour {regle} : le texte affirme "
                        f"un manque ou une fausseté près de {nom_elem} "
                        f"que le finding ne dit pas")

    return (not suspects and not problemes), problemes, suspects


def lignes_deterministes(rapport: dict) -> list[str]:
    """Les findings rédigés par le code : un par ligne, triés par sévérité.

    C'est ce texte — jamais le JSON brut — qui est donné au modèle à
    reformuler, et qui est affiché tel quel quand la relecture automatique
    est écartée ou en mode « sans IA ».
    """
    def _cle(f: dict) -> tuple:
        sev = str(f.get("severity") or "").casefold()
        return (_ORDRE_SEVERITE.get(sev, 3),
                str(f.get("rule") or ""), str(f.get("message") or ""))

    lignes = []
    for f in sorted(_findings(rapport), key=_cle):
        sev = str(f.get("severity") or _INFO).casefold()
        libelle = _LIBELLES.get(sev, "Info")
        regle = str(f.get("rule") or "?")
        message = " ".join(str(f.get("message") or "").split())
        lignes.append(f"{libelle} — {regle} : {message}")
    return lignes


def rediger_avis(rapport: dict, appel_modele=None) -> str:
    """Texte à afficher pour un rapport : reformulation validée ou repli.

    - Aucune erreur ni avertissement : message déterministe, modèle non appelé.
    - appel_modele None (mode « sans IA ») : liste déterministe.
    - Modèle injoignable ou en erreur : liste déterministe, jamais d'exception.
    - Texte du modèle validé : il est affiché ; sinon il est écarté et la
      liste déterministe est affichée à la place, précédée d'un message court.
    """
    findings = _findings(rapport)
    if not any(str(f.get("severity") or "").casefold() in (ERREUR, AVERTISSEMENT)
               for f in findings):
        return MESSAGE_AUCUNE_ERREUR

    lignes = lignes_deterministes(rapport)
    liste = "\n".join(lignes)

    if appel_modele is None:
        return liste

    try:
        texte = appel_modele(lignes)
    except Exception:
        return ("Relecture IA indisponible (Ollama injoignable). "
                "Liste déterministe des constats :\n\n" + liste)

    ok, problemes, suspects = validate_llm_reply(texte, rapport)
    if ok:
        return str(texte).strip()

    details = []
    if suspects:
        details.append("éléments cités absents du rapport : "
                        + ", ".join(suspects))
    details.extend(problemes)
    return ("La relecture automatique a été écartée ("
            + "; ".join(details)
            + "). Liste déterministe des constats :\n\n" + liste)
