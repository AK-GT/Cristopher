"""Gafas CRIS v2: cámara con cable largo y XIAO tumbada contra la patilla.

Cambio frente a la v1: la cámara deja de ir montada en la XIAO. Va en una proa pequeña
al frente, unida por su cable FPC de 75 mm, y la XIAO va plana. El módulo pasa de
sobresalir 22,5 mm a ~13 mm de la patilla, a cambio de ser más largo.

Cámara prevista: OV3660, 24 pines paso 0,5 mm, cable de 75 mm (p. ej. Amazon B0FBGJFW3J).

Ejes (mm):  X a lo largo de la patilla (0 = bisagra, + hacia la oreja)
            Y vertical (+ arriba)
            Z hacia fuera (0 = cara exterior de la patilla; la patilla ocupa Z < 0)

Uso:  python gafas_cris_v2.py [carpeta_salida]
Todo lo marcado [MIDE] es una estimación a sustituir por la medida real.
"""
import json
import sys
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, FillRule, JoinType, Manifold

# ----------------------------------------------------------------- parámetros
PARED = 1.2          # pared del cuerpo
TAPA = 1.2           # grosor de la tapa (lado de la patilla)
HOLGURA = 0.3
LABIO = 0.8          # grosor del reborde de la tapa que entra en el cuerpo
LABIO_ALTO = 1.5     # cuánto entra
X0 = 2.0             # de la bisagra al frente del módulo

# Patilla de las gafas  [MIDE]
PAT_ALTO, PAT_GRUESO = 7.0, 4.0

# Cámara OV3660 con cable de 75 mm: soporte del objetivo ~9 x 9 mm, ~10 mm de fondo  [MIDE]
CAM_LADO, CAM_FONDO = 9.0, 10.0
CAM_OBJETIVO = 7.0   # diámetro del objetivo (soporte M7)  [MIDE]
FPC_ANCHO = 13.0     # ancho del cable plano (24 pines a 0,5 mm)  [MIDE]
FPC_HUECO = 1.2      # espacio para doblar el sobrante del cable sobre la XIAO

# XIAO ESP32S3 Sense SIN la cámara puesta: 17,8 (X) x 21 (Y) x ~8,5 (Z)  [MIDE el grosor]
XIAO_X, XIAO_Y, XIAO_Z = 17.8, 21.0, 8.5

# Batería EEMB LP502030: 31 x 20,5 x 5,3 mm
BAT_X, BAT_Y, BAT_Z = 31.0, 20.5, 5.3

# Interruptor SS12D00 (aprox.)  [MIDE]
INT_X, INT_Y, INT_Z = 8.7, 3.7, 3.5
ZONA_INT = 9.5

USB_X, USB_Z = 10.5, 4.6    # hueco del USB-C bajo la XIAO (enchufe incluido)  [MIDE]
R_ESQUINA, R_PROA = 4.0, 7.0
CHAFLAN = 0.8
GRABADO = 0.5

# ----------------------------------------------------------------- derivadas
Z_IN0 = TAPA                                                      # suelo interior
Z_IN1 = TAPA + HOLGURA + XIAO_Z + FPC_HUECO + HOLGURA             # techo interior
Z_EXT = Z_IN1 + PARED                                              # lo que sobresale
ZC = (Z_IN0 + Z_IN1) / 2                                           # centro (cámara)

bolsillo = dict(x=(X0 + PARED, X0 + PARED + CAM_FONDO + 2 * HOLGURA),
                y=(-(CAM_LADO / 2 + HOLGURA), CAM_LADO / 2 + HOLGURA))
X_PRINC0 = bolsillo["x"][1]
SEMI_IN = max(XIAO_Y, BAT_Y) / 2 + HOLGURA + LABIO                 # deja sitio al reborde
X_XIAO0 = X_PRINC0 + LABIO + HOLGURA + 0.4
X_BAT0 = X_XIAO0 + XIAO_X + HOLGURA + 1.0
X_INT0 = X_BAT0 + BAT_X + HOLGURA + 0.5
principal = dict(x=(X_PRINC0, X_INT0 + ZONA_INT + LABIO), y=(-SEMI_IN, SEMI_IN))
SEMI_EXT = SEMI_IN + PARED
X_FIN = principal["x"][1] + PARED
LARGO = X_FIN - X0


# ----------------------------------------------------------------- utilidades
def caja(x, y, z):
    return Manifold.cube([x[1] - x[0], y[1] - y[0], z[1] - z[0]]).translate([x[0], y[0], z[0]])


def rect_r(x, y, r):
    cs = CrossSection.square([x[1] - x[0], y[1] - y[0]]).translate([x[0], y[0]])
    return cs.offset(-r, JoinType.Round).offset(r, JoinType.Round) if r > 0 else cs


def prisma(perfil, z0, z1):
    return Manifold.extrude(perfil, z1 - z0).translate([0, 0, z0])


def perfil_ext(d=0.0):
    """Silueta del módulo vista de lado: proa redondeada y cola con esquinas suaves."""
    proa = rect_r((X0 + d, X0 + 2 * R_PROA + 4), (-SEMI_EXT + d, SEMI_EXT - d), max(R_PROA - d, 0.4))
    cola = rect_r((X0 + R_PROA, X_FIN - d), (-SEMI_EXT + d, SEMI_EXT - d), max(R_ESQUINA - d, 0.4))
    return proa + cola


def cilindro_x(x0, x1, y, z, d, d1=None):
    c = Manifold.cylinder(x1 - x0, d / 2, (d1 if d1 else d) / 2, 48)
    return c.rotate([0, 90, 0]).translate([x0, y, z])


def texto(cadena, alto, cx, cy):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    tp = TextPath((0, 0), cadena, size=alto, prop=FontProperties(family="DejaVu Sans", weight="bold"))
    cs = CrossSection([np.asarray(p, float) for p in tp.to_polygons() if len(p) >= 3], FillRule.EvenOdd)
    b = cs.bounds()
    return cs.translate([cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2])


# ----------------------------------------------------------------- cuerpo
def cuerpo():
    base = prisma(perfil_ext(), TAPA, Z_EXT - CHAFLAN)
    techo = prisma(perfil_ext(CHAFLAN), Z_EXT - 0.01, Z_EXT)
    c = Manifold.batch_hull([base, techo])
    hueco = caja(bolsillo["x"], bolsillo["y"], (ZC - CAM_LADO / 2 - HOLGURA, ZC + CAM_LADO / 2 + HOLGURA)) + \
        caja(principal["x"], principal["y"], (0, Z_IN1))
    # paso del cable de la cámara hacia la zona principal (por encima de la XIAO)
    hueco = hueco + caja((bolsillo["x"][1] - 2, X_PRINC0 + 2), (-FPC_ANCHO / 2 - HOLGURA, FPC_ANCHO / 2 + HOLGURA),
                         (ZC - CAM_LADO / 2, Z_IN1))
    c = c - hueco
    # ventana del objetivo con avellanado
    c = c - cilindro_x(X0 - 1, X0 + PARED + 0.5, 0, ZC, CAM_OBJETIVO + 0.5)
    c = c - cilindro_x(X0 - 0.01, X0 + 0.7, 0, ZC, CAM_OBJETIVO + 2.5, CAM_OBJETIVO + 0.5)
    # USB-C por debajo, en la placa principal (la capa de dentro, junto a la tapa)
    ux = X_XIAO0 + XIAO_X / 2
    c = c - caja((ux - USB_X / 2, ux + USB_X / 2), (-SEMI_EXT - 1, -SEMI_IN + 0.1),
                 (Z_IN0 + 0.2, Z_IN0 + 0.2 + USB_Z))
    # ranura del interruptor por debajo
    ix = X_INT0 + INT_X / 2
    c = c - caja((ix - 2.6, ix + 2.6), (-SEMI_EXT - 1, -SEMI_IN + 0.1), (Z_IN0 + 1.0, Z_IN0 + 3.2))
    # grabados: línea central y "CRIS"
    c = c - caja((X0 + 4, X_FIN - 4), (-0.45, 0.45), (Z_EXT - GRABADO, Z_EXT + 1))
    cris = texto("CRIS", 4.2, (X_BAT0 + X_FIN) / 2, -6.0)
    c = c - prisma(cris, Z_EXT - GRABADO, Z_EXT + 1)
    return c


# ----------------------------------------------------------------- tapa + ganchos
def tapa():
    placa = prisma(perfil_ext(), 0, TAPA)
    ajuste = 0.15
    def boca(d):
        return rect_r((principal["x"][0] + d, principal["x"][1] - d), (principal["y"][0] + d, principal["y"][1] - d), 0.6)
    anillo = boca(ajuste) - boca(ajuste + LABIO)
    # sin reborde en el borde de abajo: ahí van el USB-C y el interruptor
    anillo = anillo - rect_r((principal["x"][0] - 1, principal["x"][1] + 1), (-SEMI_IN - 1, -SEMI_IN + LABIO + 0.6), 0)
    reborde = prisma(anillo, TAPA, TAPA + LABIO_ALTO)
    t = placa + reborde
    g, lab, hol = 1.4, 1.5, 0.15
    zi = -(PAT_GRUESO + hol)
    for x0 in (X_XIAO0 + 4, X_BAT0 + 18):
        x = (x0, x0 + 6)
        for s in (1, -1):
            ya, yb = PAT_ALTO / 2 + hol, PAT_ALTO / 2 + hol + g
            t = t + caja(x, (min(s * ya, s * yb), max(s * ya, s * yb)), (zi - g, 0.01))
            t = t + caja(x, (min(s * (PAT_ALTO / 2 - lab), s * yb), max(s * (PAT_ALTO / 2 - lab), s * yb)), (zi - g, zi))
    return t


# ----------------------------------------------------------------- contexto (no se imprime)
def electronica():
    cx0 = bolsillo["x"][0] + HOLGURA
    camara = caja((cx0 + 2.5, cx0 + CAM_FONDO), (-CAM_LADO / 2, CAM_LADO / 2), (ZC - CAM_LADO / 2, ZC + CAM_LADO / 2)) + \
        cilindro_x(cx0, cx0 + 2.6, 0, ZC, CAM_OBJETIVO)
    zx0 = Z_IN0 + HOLGURA
    xiao = caja((X_XIAO0, X_XIAO0 + XIAO_X), (-XIAO_Y / 2, XIAO_Y / 2), (zx0, zx0 + XIAO_Z))
    ux = X_XIAO0 + XIAO_X / 2
    usb = caja((ux - 4.5, ux + 4.5), (-XIAO_Y / 2 - 0.4, -XIAO_Y / 2 + 7), (zx0, zx0 + 3.2))
    # cable: de la cámara al conector, con el sobrante doblado sobre la XIAO
    zf = Z_IN1 - HOLGURA - FPC_HUECO
    fpc = caja((cx0 + CAM_FONDO, X_XIAO0 + 14), (-FPC_ANCHO / 2, FPC_ANCHO / 2), (zf, zf + 0.35)) + \
        caja((X_XIAO0 + 2, X_XIAO0 + 14), (-FPC_ANCHO / 2, FPC_ANCHO / 2), (zf + 0.75, zf + 1.1))
    bateria = caja((X_BAT0, X_BAT0 + BAT_X), (-BAT_Y / 2, BAT_Y / 2), (zx0, zx0 + BAT_Z))
    za = Z_IN1 - 0.45
    antena = caja((X_BAT0 + 1, X_BAT0 + 28), (2.0, 8.0), (za, za + 0.3))
    yb = -SEMI_IN + 0.05
    interruptor = caja((X_INT0, X_INT0 + INT_X), (yb, yb + INT_Y), (zx0, zx0 + INT_Z)) + \
        caja((X_INT0 + INT_X / 2 - 0.75, X_INT0 + INT_X / 2 + 0.75), (yb - PARED - 0.6, yb), (zx0 + 0.9, zx0 + 2.5))
    return dict(camara=camara, fpc=fpc, xiao=xiao, usb=usb, bateria=bateria, antena=antena, interruptor=interruptor)


def gafas():
    pat_d = caja((-1.5, 125), (-PAT_ALTO / 2, PAT_ALTO / 2), (-PAT_GRUESO, 0))
    pat_i = caja((-1.5, 125), (-PAT_ALTO / 2, PAT_ALTO / 2), (-140, -140 + PAT_GRUESO))
    pieza_d = caja((-8, -1.5), (-6, 8), (-6, 2))
    pieza_i = caja((-8, -1.5), (-6, 8), (-142, -134))
    def aro(zc):
        ext, intr = rect_r((-26, 26), (-21, 19), 12), rect_r((-23, 23), (-18, 16), 9)
        return prisma(ext - intr, 0, 4).rotate([0, 90, 0]).translate([-8, 0, zc])
    def cristal(zc):
        return prisma(rect_r((-23, 23), (-18, 16), 9), 0, 1.2).rotate([0, 90, 0]).translate([-6.6, 0, zc])
    puente = caja((-8, -4), (3, 7), (-76, -64))
    return dict(montura=pat_d + pat_i + pieza_d + pieza_i + aro(-35) + aro(-105) + puente,
                cristales=cristal(-35) + cristal(-105))


# ----------------------------------------------------------------- comprobaciones
def vol(m):
    return m.volume() if not m.is_empty() else 0.0


def comprobar(c, t, elec, g):
    res = []
    for nombre, m in elec.items():
        res.append((f"{nombre} no choca con el cuerpo", vol(m ^ c) < 1e-3))
        res.append((f"{nombre} no choca con la tapa", vol(m ^ t) < 1e-3))
    nombres = list(elec)
    for i, a in enumerate(nombres):
        for b in nombres[i + 1:]:
            if {a, b} in ({"xiao", "usb"}, {"camara", "fpc"}):
                continue
            if vol(elec[a] ^ elec[b]) > 1e-3:
                res.append((f"{a} no choca con {b}", False))
    res.append(("cuerpo y tapa no se pisan", vol(c ^ t) < 1e-3))
    res.append(("la tapa no choca con la patilla", vol(t ^ g["montura"]) < 1e-3))
    res.append(("el cuerpo no choca con la montura", vol(c ^ g["montura"]) < 1e-3))
    vision = cilindro_x(X0 - 3, bolsillo["x"][0] + 0.2, 0, ZC, CAM_OBJETIVO - 1)
    res.append(("la cámara ve por la ventana", vol(vision ^ c) < 1e-3))
    return res


def main(salida):
    salida = Path(salida)
    (salida / "stl").mkdir(parents=True, exist_ok=True)
    c, t = cuerpo(), tapa()
    elec, g = electronica(), gafas()
    checks = comprobar(c, t, elec, g)

    def stl(m, ruta):
        import trimesh
        me = m.to_mesh()
        trimesh.Trimesh(np.asarray(me.vert_properties)[:, :3], np.asarray(me.tri_verts)).export(ruta)
    stl(c.translate([0, 0, -TAPA]), salida / "stl" / "gafas_v2_cuerpo.stl")
    stl(t.rotate([180, 0, 0]).translate([0, 0, TAPA + LABIO_ALTO]), salida / "stl" / "gafas_v2_tapa.stl")

    def bb(m):
        b = m.bounding_box()
        return [round(b[3] - b[0], 1), round(b[4] - b[1], 1), round(b[5] - b[2], 1)]
    PETG = 1.27e-3
    info = dict(
        largo_mm=round(LARGO, 1), alto_mm=round(2 * SEMI_EXT, 1),
        sobresale_de_la_patilla_mm=round(Z_EXT, 1),
        cuerpo=dict(caja=bb(c), gramos_macizo=round(vol(c) * PETG, 1)),
        tapa=dict(caja=bb(t), gramos_macizo=round(vol(t) * PETG, 1)),
        comprobaciones=[[n, ok] for n, ok in checks],
    )
    (salida / "medidas_v2.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info, dict(cuerpo=c, tapa=t, **elec, **g)


if __name__ == "__main__":
    info, _ = main(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(json.dumps({k: v for k, v in info.items() if k != "comprobaciones"}, ensure_ascii=False))
    malas = [n for n, ok in info["comprobaciones"] if not ok]
    print("TODO OK" if not malas else "FALLAN: " + "; ".join(malas))
