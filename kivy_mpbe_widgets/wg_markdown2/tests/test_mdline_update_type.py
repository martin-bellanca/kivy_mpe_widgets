#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless de `MDLine.update_type()` (helpers_mpbe) — ítem B17 del ledger.

`update_type` es el detector de tipo que corre en cada tecla durante la
edición (StateManager.update_line_text → LineState.update_type). Antes de B17,
una línea de sólo espacios o un '===' en la primera línea lanzaban excepción y
la app se cerraba; una línea vaciada conservaba el tipo viejo.
"""

import os

os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_NO_CONSOLELOG"] = "1"
os.environ["KIVY_NO_FILELOG"] = "1"

from helpers_mpbe.markdown_document import MD_LINE_TYPE
from helpers_mpbe.markdown_document.md_document import MDLine


def _tipo(texto, prev_line=None):
    """Tipo que `update_type` asigna a una línea con `texto`."""
    linea = MDLine(texto, prev_line, None)
    linea.update_type()
    return linea.type


def test_solo_espacios_es_texto():
    for texto in (" ", "   ", "\t", " \t "):
        assert _tipo(texto) == MD_LINE_TYPE.TEXT, repr(texto)


def test_vacia_es_texto():
    assert _tipo("") == MD_LINE_TYPE.TEXT


def test_linea_vaciada_vuelve_a_texto():
    linea = MDLine("- a", None, None)
    linea.update_type()
    assert linea.type == MD_LINE_TYPE.LIST
    linea.md_text = ""
    assert linea.update_type() == MD_LINE_TYPE.LIST  # devuelve el tipo anterior
    assert linea.type == MD_LINE_TYPE.TEXT


def test_subrayado_en_primera_linea_no_rompe():
    assert _tipo("===", prev_line=None) == MD_LINE_TYPE.TEXT


def test_tipos_normales_sin_cambios():
    assert _tipo("hola") == MD_LINE_TYPE.TEXT
    assert _tipo("  hola") == MD_LINE_TYPE.TEXT
    assert _tipo("- a") == MD_LINE_TYPE.LIST
    assert _tipo("  - a") == MD_LINE_TYPE.LIST
    assert _tipo("# Titulo") == MD_LINE_TYPE.TITLE
    assert _tipo("---") == MD_LINE_TYPE.SEPARATOR
    assert _tipo("- [ ] tarea") == MD_LINE_TYPE.TASK


if __name__ == "__main__":
    test_solo_espacios_es_texto()
    test_vacia_es_texto()
    test_linea_vaciada_vuelve_a_texto()
    test_subrayado_en_primera_linea_no_rompe()
    test_tipos_normales_sin_cambios()
    print("OK")
