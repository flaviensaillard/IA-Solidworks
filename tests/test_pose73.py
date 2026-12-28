# §73 — crash terrain : OSError [Errno 22] dans _affiche_journal quand le
# pipe stdout casse (lecteur Alice arrêté sur timeout). La cascade
# append -> pose() -> echec() tuait la pose en pleine cotation.
# Correctif : impression infaillible (_print_sur), append blindé.
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class BrokenOut:
    """stdout dont chaque écriture lève OSError(22) — le pipe cassé terrain."""
    def write(self, s):
        raise OSError(22, "Invalid argument")

    def flush(self):
        raise OSError(22, "Invalid argument")


class JournalMimic(list):
    """Copie du _Journal de main() : append -> _affiche_journal, jamais fatal."""
    def append(self, item):
        super().append(item)
        try:
            cp._affiche_journal([item])
        except Exception:
            pass
        try:
            sys.stdout.flush()
        except Exception:
            pass


_vrai_stdout = sys.stdout
try:
    sys.stdout = BrokenOut()
    j = JournalMimic()
    j.append("[posée] Ø10 × 45° dans « Vue test »")   # ne doit pas lever
    cp._affiche_journal(["[non posée] R1 : sélection impossible"])
    cp._print_sur("[appel] dialogue ouvert…")
    assert len(j) == 1 and "Ø10" in j[0]  # le journal mémoire survit
    print("stdout cassée (OSError 22) : append + affichage + _print_sur muets OK",
          file=_vrai_stdout)
finally:
    sys.stdout = _vrai_stdout


# Chemin nominal : le texte part bien sur la sortie.
_capture = io.StringIO()
_vrai_stdout = sys.stdout
try:
    sys.stdout = _capture
    cp._affiche_journal(["[posée] test nominal"])
finally:
    sys.stdout = _vrai_stdout
assert "[posée] test nominal" in _capture.getvalue(), _capture.getvalue()
print("stdout nominale : journal émis OK")


# Garde-fou source : aucun print() nu hors _print_sur dans cotation_pose.
_src = open(os.path.join(ROOT, "cotation_pose.py"), encoding="utf-8").read()
_nus = re.findall(r"(?<![_\w])print\(", _src)
assert len(_nus) == 1, f"{len(_nus)} print() nus — seul celui de _print_sur est permis"
print("source : print() nu unique (dans _print_sur) OK")

print("OK")
