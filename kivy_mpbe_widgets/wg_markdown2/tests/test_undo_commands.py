#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless para los comandos de undo/redo del editor Markdown V2.
"""

import os
import sys
import types

os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_NO_CONSOLELOG"] = "1"
os.environ["KIVY_NO_FILELOG"] = "1"


class _DummyLabel:
    """Clase minima para evitar imports graficos de widgets en tests headless."""

    pass


_md_labels_stub = types.ModuleType("kivy_mpbe_widgets.wg_markdown2.widgets.md_labels")
for _nombre in (
    "MDTextLabel",
    "MDSeparatorLabel",
    "MDHeadLabel",
    "MDTaskLabel",
    "MDToDoLabel",
    "MDTableLabel",
    "MDBlockQuoteLabel",
    "MDImageLabel",
    "MDCodeLabel",
):
    setattr(_md_labels_stub, _nombre, type(_nombre, (_DummyLabel,), {}))

sys.modules.setdefault("kivy_mpbe_widgets.wg_markdown2.widgets.md_labels", _md_labels_stub)

from helpers_mpbe.markdown_document.md_document import MDDocument, MDLine
from kivy_mpbe_widgets.wg_markdown2.core.state_manager import DocumentStateManager
from kivy_mpbe_widgets.wg_markdown2.core.undo_commands import (
    InsertLinesCommand,
    MacroCommand,
    MoveLinesCommand,
    RemoveLinesCommand,
    TextModifiedCommand,
)


def _crear_state_manager(textos):
    """Crea un DocumentStateManager con lineas enlazadas de prueba."""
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


def _textos(sm):
    """Devuelve los textos actuales del documento en orden."""
    return [sm.get_state(i).md_line.md_text for i in range(sm.get_total_lines())]


def test_text_modified_command_ida_y_vuelta():
    """Modifica una linea y luego restaura el documento exacto."""
    inicial = ["linea 0", "linea 1", "linea 2"]
    sm = _crear_state_manager(inicial)

    cmd = TextModifiedCommand(sm, 1, "linea 1", "# titulo nuevo")
    cmd.execute()

    assert _textos(sm) == ["linea 0", "# titulo nuevo", "linea 2"]
    assert sm.get_total_lines() == len(inicial)

    cmd.undo()

    assert sm.get_total_lines() == len(inicial)
    assert _textos(sm) == inicial


def test_insert_lines_command_ida_y_vuelta():
    """Inserta varias lineas consecutivas y luego las elimina."""
    inicial = ["linea 0", "linea 1", "linea 2"]
    sm = _crear_state_manager(inicial)

    cmd = InsertLinesCommand(sm, 1, ["insertada A", "- insertada B"])
    cmd.execute()

    assert _textos(sm) == ["linea 0", "insertada A", "- insertada B", "linea 1", "linea 2"]
    assert sm.get_total_lines() == 5

    cmd.undo()

    assert sm.get_total_lines() == len(inicial)
    assert _textos(sm) == inicial


def test_remove_lines_command_ida_y_vuelta():
    """Elimina lineas no contiguas y luego las reinserta en su posicion."""
    inicial = ["linea 0", "# titulo", "linea 2", "- item", "linea 4"]
    sm = _crear_state_manager(inicial)

    cmd = RemoveLinesCommand(sm, [1, 3])
    cmd.execute()

    assert _textos(sm) == ["linea 0", "linea 2", "linea 4"]
    assert sm.get_total_lines() == 3

    cmd.undo()

    assert sm.get_total_lines() == len(inicial)
    assert _textos(sm) == inicial


def test_move_lines_command_ida_y_vuelta():
    """Mueve una linea y luego la devuelve a su indice original."""
    inicial = ["linea 0", "linea 1", "linea 2", "linea 3"]
    sm = _crear_state_manager(inicial)

    cmd = MoveLinesCommand(sm, 1, 3)
    cmd.execute()

    assert _textos(sm) == ["linea 0", "linea 2", "linea 3", "linea 1"]
    assert sm.get_total_lines() == len(inicial)

    cmd.undo()

    assert sm.get_total_lines() == len(inicial)
    assert _textos(sm) == inicial


def test_macro_command_ida_y_vuelta():
    """Ejecuta una modificacion y una insercion, y revierte ambas."""
    inicial = ["linea 0", "linea 1", "linea 2"]
    sm = _crear_state_manager(inicial)

    cmd = MacroCommand([
        TextModifiedCommand(sm, 0, "linea 0", "linea 0 modificada"),
        InsertLinesCommand(sm, 2, ["linea insertada"]),
    ])
    cmd.execute()

    assert _textos(sm) == ["linea 0 modificada", "linea 1", "linea insertada", "linea 2"]
    assert sm.get_total_lines() == 4

    cmd.undo()

    assert sm.get_total_lines() == len(inicial)
    assert _textos(sm) == inicial
