"""Dev tool: renders an MLO from its real models in 4 views (top, front, side, 3D) to a PNG.
Needs Pillow and numpy (dev only; MLO Studio itself needs neither).
  python tools/render4.py v_int_66.ytyp.xml v_int_66_mesh.json out.png
The mesh JSON comes from tools/dumpmesh.ps1."""
import json, math, sys
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image, ImageDraw

ytyp, meshes, out = sys.argv[1:4]
mesh = json.load(open(meshes))
root = ET.parse(ytyp).getroot()
mlo = [a for a in root.iter("Item") if a.get("type") == "CMloArchetypeDef"][0]
ents = list(mlo.find("entities"))
rooms = list(mlo.find("rooms"))
room_of = {}
for ri, rm in enumerate(rooms):
    for v in (rm.findtext("attachedObjects") or "").split():
        room_of.setdefault(int(v), ri)
COL = {0: (150, 150, 150), 1: (90, 140, 255), 2: (80, 220, 120)}


def qrot(q, v):
    x, y, z, w = q
    u = np.array([x, y, z]);
    return v + 2 * np.cross(u, np.cross(u, v) + w * v)


segs = []  # (p1, p2, colour)
for i, e in enumerate(ents):
    name = e.findtext("archetypeName")
    if name not in mesh:
        continue
    m = mesh[name]
    V = np.array(m["v"], dtype=float).reshape(-1, 3)
    T = np.array(m["t"], dtype=int).reshape(-1, 3)
    r = e.find("rotation")
    q = (-float(r.get("x")), -float(r.get("y")), -float(r.get("z")), float(r.get("w")))  # stored inverted
    pos = np.array([float(e.find("position").get(k)) for k in "xyz"])
    W = np.array([qrot(q, v) for v in V]) + pos
    edges = set()
    for a, b, c in T:
        for p, s in ((a, b), (b, c), (c, a)):
            edges.add((min(p, s), max(p, s)))
    col = COL.get(room_of.get(i, 0), (200, 200, 200))
    for a, b in edges:
        segs.append((W[a], W[b], col))

P = np.array([p for s in segs for p in s[:2]])
lo, hi = P.min(0), P.max(0)
print("geometry extent", lo.round(2), hi.round(2), len(segs), "edges")

S = 520
img = Image.new("RGB", (2 * S, 2 * S), (24, 26, 32))
d = ImageDraw.Draw(img)


def panel(ox, oy, proj, title):
    pts = [proj(p) for p in P]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    mnx, mxx, mny, mxy = min(xs), max(xs), min(ys), max(ys)
    sc = (S - 40) / max(mxx - mnx, mxy - mny)
    def t(p):
        u, v = proj(p)
        return ox + 20 + (u - mnx) * sc, oy + S - 20 - (v - mny) * sc
    for a, b, col in segs:
        d.line([t(a), t(b)], fill=col, width=1)
    d.rectangle([ox, oy, ox + S - 1, oy + S - 1], outline=(70, 70, 80))
    d.text((ox + 8, oy + 6), title, fill=(230, 230, 230))


panel(0, 0, lambda p: (p[0], p[1]), "TOP (X right, Y up)  - blue shop, green stockroom")
panel(S, 0, lambda p: (p[0], p[2]), "FRONT (looking north from the street)")
panel(0, S, lambda p: (p[1], p[2]), "SIDE (looking west)")
yaw, pitch = math.radians(-35), math.radians(30)
def iso(p):
    x = p[0] * math.cos(yaw) - p[1] * math.sin(yaw)
    y = p[0] * math.sin(yaw) + p[1] * math.cos(yaw)
    return x, p[2] * math.cos(pitch) + y * math.sin(pitch)
panel(S, S, iso, "3D")
img.save(out)
