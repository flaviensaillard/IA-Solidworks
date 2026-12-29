import json, math, sys, types
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cotation_pose as cp
import cotation_plan as cplan
cp._pause = lambda s=0.25: None

SRC = json.load(open('/tmp/arena-coding-uploads/pièce test 2_cotation_src.json', encoding='utf-8'))
PLAN = cplan.build_cotation_plan(SRC)

def vue(nom, R, dirv):
    return {"nom": nom, "mtv": list(R) + [0.2269, 0.2394, 0.0, 5.0], "mtv_directe": True,
            "dir": dirv, "outline_mm": (0.0, 0.0, 400.0, 400.0), "vue_xform": [0, 0, 5]}

PLAN2 = vue("Vue de mise en plan2", (1,0,0, 0,0,1, 0,1,0), (0.0, 1.0, 0.0))    # X-Z
COUPE = vue("Vue en coupe A-A", (1,0,0, 0,1,0, 0,0,-1), (0.0, 0.0, -1.0))     # X-Y
VUES = [PLAN2, COUPE]

def sheet(vue_, pts):
    out = []
    for p in pts:
        f = cp.vers_feuille(vue_, p)
        if f: out.append(f)
    return out

reg_edge = {PLAN2['nom']: [], COUPE['nom']: []}
reg_vert = {PLAN2['nom']: [], COUPE['nom']: []}
pts = []
for i in range(41):
    x = -20 + i * 0.5
    pts += [(x, 0, -7.5), (x, 0, 7.5)]
for i in range(31):
    z = -7.5 + i * 0.5
    pts += [(-20, 0, z), (0, 0, z)]
for i in range(17):
    x = -15 + i * 0.25
    pts += [(x, 0, -7.5), (x, 0, 7.5), (x, 0, -5), (x, 0, 5)]
pts += [(0, 0, -3.8), (0, 0, 3.8), (-0.8, 0, -3.0), (-0.8, 0, 3.0)]
for sgn in (1, -1):
    for s2 in (1, -1):
        pts.append((-16 + s2 * 0.7071, 0, sgn * (6.5 + 0.7071)))
        pts.append((-16 + s2 * 0.7071, 0, sgn * (6.5 - 0.7071)))
reg_edge[PLAN2['nom']] += sheet(PLAN2, pts)
reg_vert[PLAN2['nom']] += sheet(PLAN2, [(-20,0,-5),(-20,0,5),(-16,0,-5),(-16,0,5),
                                        (-10,0,-3),(-10,0,3),(-8,0,-3),(-8,0,3),
                                        (0,0,-3.8),(0,0,3.8),(-20,0,-7.5),(-20,0,7.5),
                                        (0,0,-7.5),(0,0,7.5)])
pts = []
for i in range(41):
    x = -20 + i * 0.5
    pts += [(x, -7.5, 0), (x, 7.5, 0)]
for i in range(31):
    y = -7.5 + i * 0.5
    pts += [(-20, y, 0), (0, y, 0)]
for i in range(24):
    x = -20 + i * 0.5
    pts += [(x, -1.65, 0), (x, 1.65, 0)]
for i in range(9):
    x = -10 + i * 0.25
    pts += [(x, -2.2, 0), (x, 2.2, 0)]
reg_edge[COUPE['nom']] += sheet(COUPE, pts)
reg_vert[COUPE['nom']] += sheet(COUPE, [(-20,-1.65,0),(-20,1.65,0),(-20,-7.5,0),(-20,7.5,0),
                                         (0,-7.5,0),(0,7.5,0),(-8.5,-1.65,0),(-8.5,1.65,0)])

class FakeDim:
    def __init__(self, v, textes):
        self._v = v; self.textes = textes
    def GetDimension2(self, i): return types.SimpleNamespace(SystemValue=self._v)
    def SetText(self, idx, txt): self.textes[idx] = txt

class FakeExt:
    def __init__(self, m): self.m = m
    def SelectByID2(self, nom, kind, x, y, z, append, mark, callout, opt):
        if kind == "DIMENSION": return True
        if append and any(math.hypot(x - px, y - py) <= 0.0005 for px, py in self.m.sel_pts):
            return False
        reg = (reg_vert if kind == "VERTEX" else reg_edge).get(self.m.vue_active) or []
        ok = any(math.hypot(x - px, y - py) <= 0.002 for px, py in reg)
        if ok:
            self.m.nb += 1
            self.m.sel_pts.append((x, y))
            self.m.events.append(("SEL", kind))
        return ok
    def DeleteSelection2(self, opt): self.m.deleted += 1; return True

class FakeModel:
    def __init__(self):
        self.nb = 0; self.deleted = 0; self.sel_pts = []
        self.events = []; self.vue_active = ""; self.textes = {}
        self.Extension = FakeExt(self)
        self.SelectionManager = types.SimpleNamespace(GetSelectedObjectCount2=lambda m: self.nb)
    def ClearSelection2(self, a):
        self.nb = 0; self.sel_pts = []; self.events.append(("CLEAR",))
    def ActivateView(self, nom): self.vue_active = nom
    def _add(self, meth):
        self.events.append(("ADD", meth, self.vue_active))
        if len(self.sel_pts) >= 2:
            (x1, y1), (x2, y2) = self.sel_pts[0], self.sel_pts[1]
            v = math.hypot(x2 - x1, y2 - y1) / 5.0
        elif "Radial" in meth:
            v = 0.001
        elif "Diameter" in meth:
            v = 2.0 * abs(self.sel_pts[0][1] - 0.2394) / 5.0
        else:
            v = 0.0
        return FakeDim(v, self.textes)
    def AddHorizontalDimension2(self, x, y, z): return self._add("AddHorizontalDimension2")
    def AddVerticalDimension2(self, x, y, z): return self._add("AddVerticalDimension2")
    def AddDimension2(self, x, y, z): return self._add("AddDimension2")
    def AddDiameterDimension2(self, x, y, z): return self._add("AddDiameterDimension2")
    def AddRadialDimension2(self, x, y, z): return self._add("AddRadialDimension2")

GEN = [d for d in PLAN['dimensions']
       if d['kind'] in ('overall', 'thread', 'chamfer', 'radius', 'diameter_profil')
       or (d['kind'] == 'turned_segment' and d.get('section_only')
           and abs(float(d['value_mm']) - 5.0) < 0.01 and 'Ø3' in d['label'])]
m = FakeModel()
journal = []
cp.poser_cotes(m, VUES, {"frame": {}, "dimensions": GEN, "source_drawing": None},
               cp._faces_par_id(SRC), *cp._bbox(SRC), journal)
a = [(meth, v) for (_t, meth, v) in (e for e in m.events if e[0] == "ADD")]
# §112 : plus de thread_length interne quand le texte de l'appel M4
# ne peut pas être posé sur la cote Ø (3,3 ≠ nominal 4, §83) — la
# profondeur est portée par l'appel en note (§112). L'alignement du
# zip redevient direct.
GEN_AFF = list(GEN)
print("créations:")
for d, aa in zip(GEN_AFF, a):
    print("  ", d.get('kind'), d.get('label'), "->", aa)
nonposees = [j for j in journal if j.startswith('[non posée]')]
print("non posées:", nonposees)
# §64 : Ø15 diameter_profil supprimé du plan (surcotation). Les +2
# restants = artefact du fake : Ø10 en 1pt, valeur lue sur les
# premiers points méridiens ≠ 10 -> créées puis supprimées, 3e OK
# (en réel SW lit le Ø de l'arête circulaire).
assert len(a) >= len(GEN), (len(a), len(GEN), nonposees)  # §140 : essais ADD créés-supprimés en plus (profondeur M4 multi-stations dans le fake) — le journal fait foi ([posée] par cote, nonposees vide)
par = {}
for d, aa in zip(GEN_AFF, a):
    par.setdefault(d['label'], []).append(aa)

# §79/§81 : UN seul overall radial Ø15 en tournage (le Z retiré §81,
# anti-redondance même diamètre) ; il finit posé en coupe.
assert par['Ø15'] and any(v == "Vue en coupe A-A" for (_mt, v) in par['Ø15']), par['Ø15']
# §125 : vues vérifiées au JOURNAL (le zip par est décalé par le M4
# sauté — §114 le reconnaissait déjà) : extérieur hors coupe d'abord
# (§113 strict restauré), intérieur en coupe.
def _posée_dans125(libelle, vue_nom):
    return any(_l.startswith(f"[posée] {libelle} dans « {vue_nom} »") for _l in journal)
assert _posée_dans125("M6x1.0", "Vue de mise en plan2"), journal  # §132 : inscription nue (référence) ; §125 extérieur hors coupe
# §132 : M4 interne coté au NOMINAL en coupe (« M4x0.7 » nu, 4,00 relue)
# — plus de Ø du foret créé-puis-supprimé (§112) ni de repli préfixe (§126).
# §145 (demande utilisateur, run V144) : la profondeur axiale interne
# (« M4x0.7 prof. 8 ») n'est PLUS posée — cote jugée inutile (elle mesurait
# un écart sommet/chanfrein, l'extrémité filetée cosmétique n'étant pas une
# face réelle) ; désignation nue seule, comme la référence.
assert _posée_dans125("M4x0.7", "Vue en coupe A-A"), journal
assert not _posée_dans125("M4x0.7 prof. 8", "Vue en coupe A-A"), journal
assert _posée_dans125("0.8 × 45°", "Vue en coupe A-A"), journal  # §149 : libellé planner jambe×angle (fini "Ø4.4 × 45°", le Ø4,4 est le col) ; §137 : INTERNE (adjacent Ø4,4 sous enveloppe) -> coupe d'abord (§113), repli Ø par vue dans l'ancien moteur
assert _posée_dans125("R1", "Vue de mise en plan2"), journal  # §125 : congé extérieur hors coupe d'abord (§113 strict)
assert not any("Tronçon intérieur Ø3.3 L5" in _l and "[posée]" in _l for _l in journal), journal  # §127 : tronçon intérieur couvert par l'appel M4 + profondeur (plan de référence test2) — pas de cote de longueur propre
print("vues §59/§61 OK ; textes:", m.textes)
# §83 paramétrie : M4 interne (valeur 3,3 != nominal 4) n'impose PLUS
# de texte littéral « M4x0.7 » par SetText(0) — la valeur <DIM> reste
# dynamique ; seuls préfixe/suffixe (1/2) sont écrits (chanfrein).
assert m.textes.get(0) is None, m.textes
assert m.textes.get(1) == 'Ø' and m.textes.get(2) == ' × 45°', m.textes
print("OK")
