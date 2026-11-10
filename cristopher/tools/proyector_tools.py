"""Herramientas del HUD en el proyector.

Funciones finas sobre `cristopher.proyector`: devuelven texto legible (observación para el
bucle ReAct) y los fallos —sin segundo monitor, sin Chrome— se devuelven como texto, no se
ocultan. Ningún efecto externo: abre/cierra una ventana del propio HUD en este PC.
"""

from __future__ import annotations

from cristopher import proyector


def activar_proyector() -> str:
    """Abre el HUD a pantalla completa en el proyector (segundo monitor). Úsalo cuando
    el usuario quiera ver el HUD proyectado ('pon el HUD en el proyector', 'proyéctalo
    en la pared', 'saca el HUD al proyector'). No es un modo de pantalla del HUD: es la
    misma interfaz en otro monitor, y el HUD normal sigue como estaba."""
    return proyector.activar()


def desactivar_proyector() -> str:
    """Cierra el HUD del proyector. Úsalo cuando el usuario lo dé por terminado ('quita
    el HUD del proyector', 'apaga la proyección', 'ya no proyectes')."""
    return proyector.desactivar()
