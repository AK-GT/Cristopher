"""Gafas CRIS v1: módulo de cámara para la patilla derecha.

Modelo paramétrico (manifold3d). Genera las dos piezas impresas (cuerpo y tapa con
ganchos), las piezas de contexto (electrónica y gafas) y comprueba que todo cabe.

Ejes (mm):  X a lo largo de la patilla (0 = bisagra, + hacia la oreja)
            Y vertical (+ arriba)
            Z hacia fuera (0 = cara exterior de la patilla; la patilla ocupa Z < 0)

Uso:  python gafas_cris_v1.py [carpeta_salida]
Todo lo marcado [MIDE] es una estimación a sustituir por la medida real.
"""
import json
import sys
from pathlib import Path

import numpy as np
from manifold3d import CrossSection, FillRule, JoinType, Manifold

# ----------------------------------------------------------------- parámetros
PARED = 1.6          # grosor de pared
HOLGURA = 0.3        # holgura alrededor de cada componente
X0 = 2.0             # distancia de la bisagra al frente del módulo

# Patilla de las gafas  [MIDE]
PAT_ALTO = 7.0       # alto (Y)
PAT_GRUESO = 4.0     # grueso (Z)

# XIAO ESP32S3 Sense con su placa de cámara, de canto mirando al frente
XIAO_X, XIAO_Y, XIAO_Z = 15.0, 21.0, 17.5   # 21 x 17,5 x 15 mm (ficha); orientación [MIDE]
CAM_Y = 2.0          # altura del objetivo sobre el centro de la placa [MIDE]
CAM_DIAM_VENTANA = 8.0

# Batería EEMB LP502030: 31 x 20,5 x 5,3 mm
BAT_X, BAT_Y, BAT_Z = 31.0, 20.5, 5.3
ANTENA_HUECO = 0.6   # espacio extra para la antena FPC de la XIAO [MIDE]

# Interruptor deslizante SS12D00 (cuerpo aprox.)  [MIDE]
INT_X, INT_Y, INT_Z = 8.7, 3.7, 3.5
ZONA_INT = 10.0      # zona detrás de la batería para el interruptor y los cables

# USB-C (hueco para el enchufe, bajo el bloque)  [MIDE]
USB_X, USB_Z = 5.0, 10.5

R_ESQUINA = 3.0
CHAFLAN = 1.0
GRABADO = 0.5        # profundidad de la línea y de "CRIS"
LABIO = 1.2          # reborde de la tapa que entra en el cuerpo

# ----------------------------------------------------------------- derivadas
cav_bloque = dict(x=(X0 + PARED, X0 + PARED + XIAO_X + 2 * HOLGURA),
                  y=(-(XIAO_Y / 2 + HOLGURA), XIAO_Y / 2 + HOLGURA),
                  z=(PARED, PARED + LABIO + XIAO_Z + 2 * HOLGURA))
X_COLA0 = cav_bloque["x"][1]
cav_cola = dict(x=(X_COLA0, X_COLA0 + BAT_X + 2 * HOLGURA + ZONA_INT),
                y=(-(BAT_Y / 2 + HOLGURA), BAT_Y / 2 + HOLGURA),
                z=(PARED, PARED + LABIO + BAT_Z + 2 * HOLGURA + ANTENA_HUECO))
Z_XIAO = PARED + LABIO + HOLGURA + XIAO_Z / 2   # centro de la XIAO (y de la cámara)
ALTO_EXT = max(cav_bloque["y"][1], cav_cola["y"][1]) + PARED       # semialto
bloque_ext = dict(x=(X0, cav_bloque["x"][1] + PARED), z=(0.0, cav_bloque["z"][1] + PARED))
cola_ext = dict(x=(X_COLA0 - PARED, cav_cola["x"][1] + PARED), z=(0.0, cav_cola["z"][1] + PARED))
LARGO = cola_ext["x"][1] - X0


# ----------------------------------------------------------------- utilidades
def caja(x, y, z):
    return Manifold.cube([x[1] - x[0], y[1] - y[0], z[1] - z[0]]).translate([x[0], y[0], z[0]])


def rect_redondeado(x, y, r):
    cs = CrossSection.square([x[1] - x[0], y[1] - y[0]]).translate([x[0], y[0]])
    if r <= 0:
        return cs
    return cs.offset(-r, JoinType.Round).offset(r, JoinType.Round)


def prisma(perfil, z0, z1):
    """Extruye un perfil XY entre z0 y z1."""
    return Manifold.extrude(perfil, z1 - z0).translate([0, 0, z0])


def caja_achaflanada(x, y, z, r, ch):
    """Caja de esquinas redondeadas en XY con la cara de fuera (z1) achaflanada."""
    base = prisma(rect_redondeado(x, y, r), z[0], z[1] - ch)
    tapa = prisma(rect_redondeado((x[0] + ch, x[1] - ch), (y[0] + ch, y[1] - ch), max(r - ch, 0.5)),
                  z[1] - 0.01, z[1])
    return Manifold.batch_hull([base, tapa])


def cilindro_x(x0, x1, y, z, d, d1=None):
    c = Manifold.cylinder(x1 - x0, d / 2, (d1 if d1 else d) / 2, 48)
    return c.rotate([0, 90, 0]).translate([x0, y, z])


def texto(cadena, alto, cx, cy):
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextPath
    tp = TextPath((0, 0), cadena, size=alto, prop=FontProperties(family="DejaVu Sans", weight="bold"))
    polys = [p for p in tp.to_polygons() if len(p) >= 3]
    cs = CrossSection([np.asarray(p, dtype=float) for p in polys], FillRule.EvenOdd)
    b = cs.bounds()
    return cs.translate([cx - (b[0] + b[2]) / 2, cy - (b[1] + b[3]) / 2])


# ----------------------------------------------------------------- cuerpo
def cuerpo():
    y_ext = (-ALTO_EXT, ALTO_EXT)
    exterior = caja_achaflanada(bloque_ext["x"], y_ext, bloque_ext["z"], R_ESQUINA, CHAFLAN) + \
        caja_achaflanada(cola_ext["x"], y_ext, cola_ext["z"], R_ESQUINA, CHAFLAN)
    hueco = caja(cav_bloque["x"], cav_bloque["y"], (-1, cav_bloque["z"][1])) + \
        caja(cav_cola["x"], cav_cola["y"], (-1, cav_cola["z"][1]))
    c = exterior - hueco
    # la tapa ocupa z < PARED: el cuerpo empieza ahí
    c = c - caja((X0 - 5, cola_ext["x"][1] + 5), (-50, 50), (-5, PARED))

    zc = Z_XIAO
    # ventana de la cámara, con avellanado por fuera
    c = c - cilindro_x(X0 - 1, X0 + PARED + 1, CAM_Y, zc, CAM_DIAM_VENTANA)
    c = c - cilindro_x(X0 - 0.01, X0 + 0.9, CAM_Y, zc, CAM_DIAM_VENTANA + 2.4, CAM_DIAM_VENTANA)
    # USB-C, por debajo del bloque, en la placa principal (atrás de la pila)
    ux = cav_bloque["x"][1] - USB_X / 2 - 0.5
    c = c - caja((ux - USB_X / 2, ux + USB_X / 2), (-ALTO_EXT - 1, cav_bloque["y"][0] + 0.1),
                 (zc - USB_Z / 2, zc + USB_Z / 2))
    # ranura del interruptor, por debajo de la cola
    ix = cav_cola["x"][1] - ZONA_INT / 2
    c = c - caja((ix - 2.6, ix + 2.6), (-ALTO_EXT - 1, cav_cola["y"][0] + 0.1),
                 (PARED + LABIO + HOLGURA + 0.6, PARED + LABIO + HOLGURA + 2.8))
    # grabados: línea central (bloque y cola) y "CRIS" en la cola
    zb, zt = bloque_ext["z"][1], cola_ext["z"][1]
    c = c - caja((X0 + 3, bloque_ext["x"][1] - 1.5), (-0.5, 0.5), (zb - GRABADO, zb + 1))
    c = c - caja((cola_ext["x"][0] + 3.5, cola_ext["x"][1] - 3), (-0.5, 0.5), (zt - GRABADO, zt + 1))
    cris = texto("CRIS", 4.2, (cola_ext["x"][0] + cola_ext["x"][1]) / 2 + 2, -5.2)
    c = c - prisma(cris, zt - GRABADO, zt + 1)
    return c


# ----------------------------------------------------------------- tapa + ganchos
def tapa():
    y_ext = (-ALTO_EXT, ALTO_EXT)
    placa = prisma(rect_redondeado(bloque_ext["x"], y_ext, R_ESQUINA), 0, PARED) + \
        prisma(rect_redondeado(cola_ext["x"], y_ext, R_ESQUINA), 0, PARED)
    # reborde que encaja a presión en la boca del cuerpo
    ajuste = 0.15
    def boca(d):
        return rect_redondeado((cav_bloque["x"][0] + d, cav_bloque["x"][1] + 0.2), (cav_bloque["y"][0] + d, cav_bloque["y"][1] - d), 0.6) + \
            rect_redondeado((cav_cola["x"][0] - 0.2, cav_cola["x"][1] - d), (cav_cola["y"][0] + d, cav_cola["y"][1] - d), 0.6)
    reborde = prisma(boca(ajuste) - boca(ajuste + 1.2), PARED, PARED + LABIO)
    t = placa + reborde
    # dos ganchos en C que abrazan la patilla por dentro
    g, lab, hol = 1.4, 1.5, 0.15
    zi = -(PAT_GRUESO + hol)
    for x0 in (X0 + 6, cola_ext["x"][1] - 16):
        x = (x0, x0 + 6)
        for s in (1, -1):
            ya, yb = PAT_ALTO / 2 + hol, PAT_ALTO / 2 + hol + g
            brazo = caja(x, (min(s * ya, s * yb), max(s * ya, s * yb)), (zi - g, 0.01))
            ul = (min(s * (PAT_ALTO / 2 - lab), s * yb), max(s * (PAT_ALTO / 2 - lab), s * yb))
            labio = caja(x, ul, (zi - g, zi))
            t = t + brazo + labio
    return t


# ----------------------------------------------------------------- contexto (no se imprime)
def electronica():
    zc = Z_XIAO
    xa = cav_bloque["x"][0] + HOLGURA
    xiao = caja((xa + 4.0, xa + XIAO_X), (-XIAO_Y / 2, XIAO_Y / 2), (zc - XIAO_Z / 2, zc + XIAO_Z / 2))
    camara = caja((xa + 1.2, xa + 4.0), (CAM_Y - 4.5, CAM_Y + 4.5), (zc - 4.5, zc + 4.5))
    objetivo = cilindro_x(xa - 0.4, xa + 1.2, CAM_Y, zc, 6.0)
    usb = caja((cav_bloque["x"][1] - USB_X / 2 - 2.1, cav_bloque["x"][1] - USB_X / 2 + 1.1),
               (-XIAO_Y / 2 - 0.3, -XIAO_Y / 2 + 6.0), (zc - 4.5, zc + 4.5))
    bx = cav_cola["x"][0] + HOLGURA
    zb0 = PARED + LABIO + HOLGURA
    bateria = caja((bx, bx + BAT_X), (-BAT_Y / 2, BAT_Y / 2), (zb0, zb0 + BAT_Z))
    za = cav_cola["z"][1] - 0.45
    antena = caja((bx + 1, bx + 28), (2.0, 8.0), (za, za + 0.3))
    ix = cav_cola["x"][1] - ZONA_INT / 2
    yb = cav_cola["y"][0] + 0.05
    interruptor = caja((ix - INT_X / 2, ix + INT_X / 2), (yb, yb + INT_Y), (zb0, zb0 + INT_Z)) + \
        caja((ix - 0.75, ix + 0.75), (yb - PARED - 0.6, yb), (zb0 + 1.0, zb0 + 2.6))
    return dict(xiao=xiao, camara=camara + objetivo, usb=usb, bateria=bateria, antena=antena,
                interruptor=interruptor)


def gafas():
    pat_d = caja((-1.5, 125), (-PAT_ALTO / 2, PAT_ALTO / 2), (-PAT_GRUESO, 0))
    pat_i = caja((-1.5, 125), (-PAT_ALTO / 2, PAT_ALTO / 2), (-140, -140 + PAT_GRUESO))
    pieza_d = caja((-8, -1.5), (-6, 8), (-6, 2))
    pieza_i = caja((-8, -1.5), (-6, 8), (-142, -134))
    def aro(zc):
        ext = rect_redondeado((-26, 26), (-21, 19), 12)
        intr = rect_redondeado((-23, 23), (-18, 16), 9)
        return prisma(ext - intr, 0, 4).rotate([0, 90, 0]).translate([-8, 0, zc])
    def cristal(zc):
        return prisma(rect_redondeado((-23, 23), (-18, 16), 9), 0, 1.2).rotate([0, 90, 0]).translate([-6.6, 0, zc])
    puente = caja((-8, -4), (3, 7), (-76, -64))
    montura = pat_d + pat_i + pieza_d + pieza_i + aro(-35) + aro(-105) + puente
    return dict(montura=montura, cristales=cristal(-35) + cristal(-105))


# ----------------------------------------------------------------- comprobaciones
def vol(m):
    return m.volume() if not m.is_empty() else 0.0


def comprobar(c, t, elec, g):
    res = []
    for nombre, m in elec.items():
        if nombre == "camara":
            continue
        res.append((f"{nombre} no choca con el cuerpo", vol(m ^ c) < 1e-3))
        res.append((f"{nombre} no choca con la tapa", vol(m ^ t) < 1e-3))
    res.append(("cuerpo y tapa no se pisan", vol(c ^ t) < 1e-3))
    res.append(("la tapa no choca con la patilla", vol(t ^ g["montura"]) < 1e-3))
    res.append(("el cuerpo no choca con la montura", vol(c ^ g["montura"]) < 1e-3))
    # el objetivo ve por la ventana: un cilindro de visión no toca el cuerpo
    zc = Z_XIAO
    vision = cilindro_x(X0 - 3, cav_bloque["x"][0] + 0.5, CAM_Y, zc, 6.0)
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

    # cuerpo impreso con la boca hacia abajo; tapa con los ganchos hacia arriba
    stl(c.translate([0, 0, -PARED]), salida / "stl" / "gafas_cuerpo.stl")
    stl(t.rotate([180, 0, 0]).translate([0, 0, PARED + LABIO]), salida / "stl" / "gafas_tapa.stl")

    def bb(m):
        b = m.bounding_box()
        return [round(b[3] - b[0], 1), round(b[4] - b[1], 1), round(b[5] - b[2], 1)]
    PETG = 1.27e-3  # g/mm3 (macizo; con relleno real pesa menos)
    info = dict(
        largo_mm=round(LARGO, 1),
        bloque_mm=[round(bloque_ext["x"][1] - X0, 1), round(2 * ALTO_EXT, 1), round(bloque_ext["z"][1], 1)],
        cola_mm=[round(cola_ext["x"][1] - cola_ext["x"][0], 1), round(2 * ALTO_EXT, 1), round(cola_ext["z"][1], 1)],
        sobresale_de_la_patilla_mm=round(bloque_ext["z"][1], 1),
        cuerpo=dict(caja=bb(c), gramos_macizo=round(vol(c) * PETG, 1)),
        tapa=dict(caja=bb(t), gramos_macizo=round(vol(t) * PETG, 1)),
        comprobaciones=[[n, ok] for n, ok in checks],
    )
    (salida / "medidas.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")

    piezas = dict(cuerpo=c, tapa=t, **elec, **g)
    return info, piezas


if __name__ == "__main__":
    info, _ = main(sys.argv[1] if len(sys.argv) > 1 else ".")
    print(json.dumps(info, ensure_ascii=False, indent=1))
