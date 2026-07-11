#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Comandos de undo/redo para el editor Markdown V2.

Cada comando trabaja contra el DocumentStateManager y usa solamente sus
primitivas publicas de mutacion. El UndoManager se encarga de almacenar y
re-ejecutar estos comandos.
"""

from typing import List, Tuple

from helpers_mpbe.markdown_document.md_document import MDLine
from kivy_mpbe_widgets.wg_undo.undo_manager import Command


class TextModifiedCommand(Command):
    """Comando para modificar el texto de una linea existente."""

    def __init__(self, sm, index: int, old_text: str, new_text: str):
        self.sm = sm
        self.index = index
        self.old_text = old_text
        self.new_text = new_text

    def execute(self):
        """Aplica el nuevo texto en la linea indicada."""
        self.sm.update_line_text(self.index, self.new_text)

    def undo(self):
        """Restaura el texto anterior en la linea indicada."""
        self.sm.update_line_text(self.index, self.old_text)


class InsertLinesCommand(Command):
    """Comando para insertar una o mas lineas consecutivas."""

    def __init__(self, sm, index: int, texts: List[str]):
        self.sm = sm
        self.index = index
        self.texts = list(texts)

    def execute(self):
        """Inserta las lineas en el mismo orden recibido, derivando el tipo."""
        for offset, text in enumerate(self.texts):
            md_line = MDLine(text, None, None)
            md_line.update_type()  # deriva el tipo del texto (titulo, lista, etc.)
            self.sm.insert_line(self.index + offset, md_line)

    def undo(self):
        """Elimina las lineas insertadas desde el indice mayor al menor."""
        for index in range(self.index + len(self.texts) - 1, self.index - 1, -1):
            self.sm.remove_line(index)


class RemoveLinesCommand(Command):
    """Comando para eliminar lineas y conservar datos para restaurarlas."""

    def __init__(self, sm, indices: List[int]):
        self.sm = sm
        self.indices = list(indices)
        self._removed_lines: List[Tuple[int, str, object]] = []

    def execute(self):
        """Captura las lineas indicadas y luego las elimina de mayor a menor."""
        self._removed_lines = []
        for index in self.indices:
            state = self.sm.get_state(index)
            md_line = state.md_line
            self._removed_lines.append((index, md_line.md_text, md_line.type))

        for index in sorted(self.indices, reverse=True):
            self.sm.remove_line(index)

    def undo(self):
        """Reinserta las lineas capturadas en sus indices originales."""
        for index, text, _line_type in sorted(self._removed_lines, key=lambda item: item[0]):
            self.sm.insert_line(index, MDLine(text, None, None))
            self.sm.update_line_text(index, text)


class MoveLinesCommand(Command):
    """Comando para mover una linea entre dos indices."""

    def __init__(self, sm, from_index: int, to_index: int):
        self.sm = sm
        self.from_index = from_index
        self.to_index = to_index

    def execute(self):
        """Mueve la linea desde el origen al destino."""
        self.sm.move_line(self.from_index, self.to_index)

    def undo(self):
        """Devuelve la linea movida a su indice original."""
        self.sm.move_line(self.to_index, self.from_index)


class MacroCommand(Command):
    """Comando compuesto que agrupa varios comandos simples."""

    def __init__(self, commands: List[Command]):
        self.commands = list(commands)

    def execute(self):
        """Ejecuta los comandos internos en orden."""
        for command in self.commands:
            command.execute()

    def undo(self):
        """Deshace los comandos internos en orden inverso."""
        for command in reversed(self.commands):
            command.undo()
