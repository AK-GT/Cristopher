# Gafas CRIS v1 — carcasa

Módulo de cámara para la patilla derecha. Especificación completa en el doc
"Gafas CRIS — Especificación completa"; diseño y fases en el plan de las gafas (local, no versionado).

## Archivos
- `gafas_cris_v1.py` — modelo paramétrico (manifold3d + trimesh). Cambia los parámetros
  de arriba y vuelve a ejecutarlo: regenera los STL y `medidas.json`.
  `pip install manifold3d trimesh matplotlib` y luego `python gafas_cris_v1.py .`
- `stl/gafas_cuerpo.stl` — ya orientado: boca hacia abajo, cara grabada arriba.
- `stl/gafas_tapa.stl` — ya orientada: ganchos hacia arriba.
- `medidas.json` — medidas, peso y comprobaciones de la última ejecución.
- `visor.html` — visor 3D (necesita internet para cargar three.js).

## Medidas (v1)
- Largo 60,4 mm · alto 24,8 mm · sobresale 22,5 mm de la patilla en el bloque de la cámara
  y 10,9 mm en la cola.
- Cuerpo ~7,1 g y tapa ~3,6 g en macizo (con relleno real pesan menos).

## Imprimir
PETG negro mate, capa de 0,2 mm, 3 perímetros. El cuerpo lleva un puente de ~18 mm sobre
el hueco de la XIAO: sin soportes debería salir; si cuelga, activar soportes solo ahí.
La tapa entra a presión (0,15 mm de holgura por lado); una gota de pegamento si baila.

## Comprobaciones (todas pasan en la v1)
Ni la XIAO, ni la batería, ni la antena, ni el interruptor chocan con el cuerpo ni con la
tapa; los ganchos no pisan la patilla; la cámara ve por la ventana sin rozar.

## [MIDE] antes de imprimir de verdad
1. Patilla de tus gafas: `PAT_ALTO` y `PAT_GRUESO` (los ganchos dependen de esto).
2. XIAO Sense real: orientación, altura del objetivo (`CAM_Y`) y dónde cae el USB-C.
3. Interruptor y antena FPC de la XIAO.
Imprime primero solo la tapa (~30 min) para probar los ganchos en tu patilla.

## Lo que se sabe que mejorar
El bloque de la cámara sobresale 22,5 mm porque la XIAO Sense va de canto (21 × 17,5 mm
de placa). Es lo que más se nota. Bajarlo exige otra placa de cámara con el objetivo en
un cable (módulo con flex largo); queda para una v2.
