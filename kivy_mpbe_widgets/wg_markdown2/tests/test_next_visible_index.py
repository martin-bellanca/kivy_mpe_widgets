#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless para DocumentStateManager.next_visible_index (Inc 4 B3).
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


def _crear_state_manager(n, visibles):
    """StateManager con `n` líneas; visibles = iterable de índices visibles."""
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
    visibles = set(visibles)
    for i in range(n):
        sm.set_visibility(i, i in visibles)
    return sm


def test_saltea_ocultas_hacia_adelante():
    sm = _crear_state_manager(5, [0, 2, 4])   # ocultos 1 y 3
    assert sm.next_visible_index(0, +1) == 2
    assert sm.next_visible_index(2, +1) == 4


def test_saltea_ocultas_hacia_atras():
    sm = _crear_state_manager(5, [0, 2, 4])
    assert sm.next_visible_index(4, -1) == 2
    assert sm.next_visible_index(2, -1) == 0


def test_clamp_en_los_bordes():
    sm = _crear_state_manager(5, [0, 2, 4])
    assert sm.next_visible_index(4, +1) == 4   # ya en la última visible
    assert sm.next_visible_index(0, -1) == 0   # ya en la primera visible


def test_count_multiple_y_clamp():
    sm = _crear_state_manager(5, [0, 2, 4])
    assert sm.next_visible_index(0, +1, count=2) == 4
    assert sm.next_visible_index(0, +1, count=5) == 4   # clamp


def test_from_none_arranca_en_el_borde():
    sm = _crear_state_manager(5, [0, 2, 4])
    assert sm.next_visible_index(None, +1) == 0   # primera visible
    assert sm.next_visible_index(None, -1) == 4   # última visible


def test_desde_una_oculta():
    sm = _crear_state_manager(5, [0, 2, 4])
    assert sm.next_visible_index(1, +1) == 2
    assert sm.next_visible_index(1, -1) == 0


def test_todas_ocultas_devuelve_none():
    sm = _crear_state_manager(5, [])
    assert sm.next_visible_index(0, +1) is None
    assert sm.next_visible_index(None, +1) is None


def test_todas_visibles_navega_normal():
    sm = _crear_state_manager(5, range(5))
    assert sm.next_visible_index(0, +1) == 1
    assert sm.next_visible_index(2, -1) == 1
    assert sm.next_visible_index(4, +1) == 4
