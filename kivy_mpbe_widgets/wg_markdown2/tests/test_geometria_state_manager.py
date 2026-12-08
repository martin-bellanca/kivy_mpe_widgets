#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless para la geometría de DocumentStateManager (T5 Etapa 1, ítem 1.6).

Cubren el recálculo coalescido de `update_line_height` / `set_visibility` vía
`flush_geometry()` (Clock trigger, no se dispara headless: los tests lo llaman
a mano, como indica el encargo). No instancian widgets Kivy.
"""

import os
import sys
import types

os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_NO_CONSOLELOG"] = "1"
os.environ["KIVY_NO_FILELOG"] = "1"


class _DummyLabel:
    pass


_md_labels_stub = types.ModuleType("kivy_mpbe_widgets.wg_markdown2.widgets.md_labels")
for _nombre in (
    "MDTextLabel", "MDSeparatorLabel", "MDHeadLabel", "MDTaskLabel",
    "MDToDoLabel", "MDTableLabel", "MDBlockQuoteLabel", "MDImageLabel",
    "MDCodeLabel",
):
    setattr(_md_labels_stub, _nombre, type(_nombre, (_DummyLabel,), {}))
sys.modules.setdefault(
    "kivy_mpbe_widgets.wg_markdown2.widgets.md_labels", _md_labels_stub)

from helpers_mpbe.markdown_document.md_document import MDDocument, MDLine
from kivy_mpbe_widgets.wg_markdown2.core.state_manager import DocumentStateManager


def _crear_state_manager(n):
    """StateManager con `n` líneas, todas visibles (mismo patrón que
    test_next_visible_index._crear_state_manager)."""
    textos = [f"linea {i}" for i in range(n)]
    documento = MDDocument(md_document="\n".join(textos))
    lineas = []
    previa = None
    for numero, texto in enumerate(textos, start=1):
        linea = MDLine(texto, previa, None, num_line=numero)
        linea.update_type()
        if previa is not None:
            previa.next_line = linea
        lineas.append(linea)
        previa = linea
    documento._md_lines = lineas
    sm = DocumentStateManager()
    sm.set_document(documento)
    return sm


def _contar_recalculos(sm):
    """
    Envuelve `sm._recalculate_geometry` para contar cuántas veces se llama.
    Devuelve la lista de "ticks" (len() da el conteo); restaurar no es
    necesario porque cada test crea su propio StateManager.
    """
    llamadas = []
    original = sm._recalculate_geometry

    def envoltura():
        llamadas.append(1)
        original()

    sm._recalculate_geometry = envoltura
    return llamadas


# ----------------------------------------------------------------- caso (a)
def test_update_height_no_recalcula_hasta_el_flush():
    sm = _crear_state_manager(5)
    total_antes = sm.total_height

    alturas = {0: 10.0, 1: 20.0, 2: 30.0, 3: 40.0, 4: 50.0}
    for i, h in alturas.items():
        sm.update_line_height(i, h)

    # Antes de flush_geometry(): total_height no cambió todavía.
    assert sm.total_height == total_antes

    sm.flush_geometry()

    # Tras el flush: y_position de cada visible es la suma de las alturas
    # previas, y total_height la suma total.
    esperado_y = 0.0
    for i in range(5):
        estado = sm.get_state(i)
        assert estado.y_position == esperado_y
        esperado_y += alturas[i]
    assert sm.total_height == esperado_y


# ----------------------------------------------------------------- caso (b)
def test_coalescido_una_sola_vez_por_flush():
    sm = _crear_state_manager(5)
    llamadas = _contar_recalculos(sm)

    for i in range(5):
        sm.update_line_height(i, 100.0 + i)
    assert len(llamadas) == 0  # N update_line_height -> 0 recálculos

    sm.flush_geometry()
    assert len(llamadas) == 1  # 1 recálculo en el flush

    sm.flush_geometry()
    assert len(llamadas) == 1  # segundo flush sin cambios: no recalcula


# ----------------------------------------------------------------- caso (c)
def test_misma_altura_no_marca_sucio():
    sm = _crear_state_manager(3)
    altura_actual = sm.get_state(0).height

    sm.update_line_height(0, altura_actual)  # misma altura exacta
    assert sm._geometry_dirty is False

    llamadas = _contar_recalculos(sm)
    sm.flush_geometry()
    assert len(llamadas) == 0  # no había nada sucio: el flush no recalcula


# ----------------------------------------------------------------- caso (d)
def test_set_visibility_excluye_y_restaura_total():
    sm = _crear_state_manager(4)
    for i in range(4):
        sm.update_line_height(i, 10.0 * (i + 1))  # 10, 20, 30, 40
    sm.flush_geometry()
    total_original = sm.total_height
    assert total_original == 100.0

    sm.set_visibility(1, False)
    sm.flush_geometry()
    assert sm.total_height == total_original - 20.0  # excluye la línea 1

    sm.set_visibility(1, True)
    sm.flush_geometry()
    assert sm.total_height == total_original  # vuelve al total original


# ----------------------------------------------------------------- caso (e)
def test_get_visible_in_viewport_hace_flush():
    sm = _crear_state_manager(3)
    sm.update_line_height(0, 123.0)
    assert sm._geometry_dirty is True

    # No se afirma nada sobre QUÉ índices devuelve (fórmula/buffer: Etapa 3).
    sm.get_visible_in_viewport(scroll_y=1.0, viewport_height=500.0)

    assert sm._geometry_dirty is False
    total_esperado = sum(sm.get_state(i).height for i in range(3))
    assert sm.total_height == total_esperado


if __name__ == "__main__":
    test_update_height_no_recalcula_hasta_el_flush()
    test_coalescido_una_sola_vez_por_flush()
    test_misma_altura_no_marca_sucio()
    test_set_visibility_excluye_y_restaura_total()
    test_get_visible_in_viewport_hace_flush()
    print("OK")


# ----------------------------------------------- evento on_geometry_changed
def test_on_geometry_changed_una_vez_por_recalculo_aunque_no_cambie_el_total():
    sm = _crear_state_manager(3)
    sm.flush_geometry()
    avisos = []
    sm.bind(on_geometry_changed=lambda *a: avisos.append(1))
    total = sm.total_height
    # línea 0 +5 px y línea 1 -5 px: el total no cambia
    sm.update_line_height(0, sm.get_state(0).height + 5)
    sm.update_line_height(1, sm.get_state(1).height - 5)
    assert avisos == []  # coalescido: todavía no recalculó
    sm.flush_geometry()
    assert sm.total_height == total
    assert len(avisos) == 1
    sm.flush_geometry()  # no está sucia: no avisa de nuevo
    assert len(avisos) == 1
