# -*- coding: utf-8 -*-
"""§130 : version réelle affichée au sommet d'Alice.

L'utilisateur : « au sommet de alice au lieu de laisser 122, tu peux
pas me mettre plutot la version ? genre V129 ? comme ça je sais
directement si j'utilise bien ta dernière construction ».

Le titre disait « pose §122 » codé en dur (§119) — figé dès le §123 :
c'est une des raisons pour lesquelles des runs §§127-128 ont été
testés/jugés sans savoir quel exe tournait. Désormais :
- exe gelé : alice.spec génère « alice_version.txt » depuis le HEAD
  git du build et l'embarque ; cotation_pose le lit via _MEIPASS ;
- source : sujet du HEAD git (« §129 » -> « V129 ») ;
- titre : « Alice SolidWorks Assistante — V129 ».
Aucune constante à recopier à chaque section.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src = open(os.path.join(_rac, "cotation_pose.py"), encoding="utf-8").read()
_app = open(os.path.join(_rac, "alice_app.py"), encoding="utf-8").read()
_spec = open(os.path.join(_rac, "alice.spec"), encoding="utf-8").read()

# Parsing pur du sujet de commit
assert cp._version_depuis_sujet("§129 : plafonds de budget par vue") == "V129"
assert cp._version_depuis_sujet("§ 57 : variantes") == "V57"
assert cp._version_depuis_sujet("correctif divers") is None
assert cp._version_depuis_sujet("") is None
assert cp._version_depuis_sujet(None) is None

# Résolution runtime : format « V<numéro> », jamais l'ancien « §122 »
assert cp._ALICE_POSE_VERSION.startswith("V") and cp._ALICE_POSE_VERSION[1:].isdigit(), cp._ALICE_POSE_VERSION
assert "_MEIPASS" in _src and "alice_version.txt" in _src  # voie exe gelé
assert '"log", "-1", "--format=%s"' in _src  # voie source (HEAD git)

# Titre de la fenêtre : la version, plus « pose §122 »
assert "Alice SolidWorks Assistante — {_ALICE_POSE_VERSION}" in _app
assert "pose {_ALICE_POSE_VERSION}" not in _app

# Build : alice.spec tamponne la version depuis git et l'embarque
assert '"alice_version.txt"' in _spec and "_ALICE_VERSION" in _spec
assert "alice_version.txt" in _spec.split("_datas")[1].split("_binaries")[0]

# Journal de pose : même version résolue en tête
assert "[version Alice {_ALICE_POSE_VERSION}]" in _src

print(f"version §130 : titre V{cp._ALICE_POSE_VERSION[1:]} résolu (exe via _MEIPASS, source via git HEAD) OK")
print("OK")
