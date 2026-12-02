# Gafas CRIS v2 — cámara con cable largo

La cámara va sola en una proa pequeña, unida a la XIAO por su cable de 75 mm, y la XIAO
va tumbada contra la patilla. Frente a la v1:

| | v1 | v2 |
| --- | --- | --- |
| Sobresale de la patilla | 22,5 mm | **12,7 mm** |
| Largo | 60,4 mm | 75,7 mm |
| Alto | 24,8 mm | 25,6 mm |
| Cuerpo + tapa (macizo) | ~10,7 g | ~10,6 g |

## Cámara
OV3660 de 3 MP, 24 pines a paso 0,5 mm, cable de 75 mm, **con filtro IR** (no la versión
de visión nocturna 850 nm). Ángulo recomendado: 68° (poca distorsión) u 80°.
Enlace de compra: https://www.amazon.com/dp/B0FBGJFW3J (Amazon US). Medidas usadas en el modelo `[MIDE]`: soporte del
objetivo ~9 × 9 mm, ~10 mm de fondo, objetivo de ~7 mm, cable de ~13 mm de ancho.

## Archivos
- `gafas_cris_v2.py` — modelo paramétrico (mismo método que la v1).
- `stl/gafas_v2_cuerpo.stl`, `stl/gafas_v2_tapa.stl` — ya orientados para imprimir.
- `medidas_v2.json` — medidas y comprobaciones (todas pasan).
- `visor.html` — visor con v1 y v2 para comparar.

## Antes de imprimir
1. Comprueba que la cámara nueva entra en el conector de tu XIAO y da imagen.
2. Mide el grosor de la XIAO **sin** la cámara puesta (`XIAO_Z`, ahora 8,5 mm): es lo que
   más manda en lo que sobresale.
3. Mide la cámara (`CAM_LADO`, `CAM_FONDO`, `CAM_OBJETIVO`) y el ancho del cable (`FPC_ANCHO`).
4. La tapa ya no lleva reborde en el borde de abajo (ahí van el USB-C y el interruptor).

## Para acortarla
La batería es lo que la alarga. En la patilla izquierda (dos cables por el frontal) el
módulo derecho bajaría a unos 43 mm de largo.
