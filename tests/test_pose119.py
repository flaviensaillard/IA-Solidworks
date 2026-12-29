# -*- coding: utf-8 -*-
"""§119 : version de pose visible partout. Terrain journals-8/9 :
les runs censés tester les §§117-118 ont tourné l'ancien exe
(journal `[spike autodim §88]` + `[suppression §92/natif seul]`
alors que Cotation 1 devait être planner-seul) — l'exe du poste
n'avait pas été reconstruit après git pull. Désormais :
- le titre de la fenêtre Alice affiche « pose §119 » ;
- chaque journal de pose s'ouvre sur le démarrage versionné et
  la ligne `[version pose §119]` rappelant le symptôme d'un exe
  ancien. Impossible de juger un run sans voir son code.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

_rac119 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_src119 = open(os.path.join(_rac119, "cotation_pose.py"), encoding="utf-8").read()
_app119 = open(os.path.join(_rac119, "alice_app.py"), encoding="utf-8").read()

assert cp._ALICE_POSE_VERSION.startswith("V"), cp._ALICE_POSE_VERSION  # §130 : « V129 » résolu, plus de « §122 » figé
assert f"[version Alice {{_ALICE_POSE_VERSION}}]" in _src119 or "[version Alice {_ALICE_POSE_VERSION}]" in _src119
assert "Alice {_ALICE_POSE_VERSION}" in _src119
assert "from cotation_pose import _ALICE_POSE_VERSION" in _app119
assert "— {_ALICE_POSE_VERSION}" in _app119  # §130 : titre « Alice … — V129 »
print(f"version pose {cp._ALICE_POSE_VERSION} visible titre + journal OK")
print("OK")
