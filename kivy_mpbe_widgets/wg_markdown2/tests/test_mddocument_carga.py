#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless de carga de documentos (helpers_mpbe) — ítems B15/B16/B18 del
ledger.

Antes de estos fixes:
- B18: `MDDocument.separate_lines` abortaba con `ValueError` ante cualquier
  línea que empieza con ``` (bloque de código), y con `AttributeError` si
  '===' era la primera línea; `load_doc` atrapaba la excepción y devolvía
  `False` dejando `_md_lines` truncado.
- B15: el setter `MDLine.num_line` era recursivo; con documentos de más de
  ~1000 líneas, `RecursionError`.
- B16: `MDDocument.__init__` llamaba `self.load_doc()` y en la línea
  siguiente hacía `self._md_lines = list()`, borrando lo recién cargado
  cuando se construía con `doc_path`/`doc_name`.
"""

import os
import tempfile

os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_NO_CONSOLELOG"] = "1"
os.environ["KIVY_NO_FILELOG"] = "1"

from helpers_mpbe.markdown_document import MD_LINE_TYPE
from helpers_mpbe.markdown_document.md_document import MDDocument, MDLine


def _escribir_archivo(directorio, nombre, contenido):
    ruta = os.path.join(directorio, nombre)
    with open(ruta, 'w', encoding='utf-8') as archivo:
        archivo.write(contenido)
    return ruta


def test_carga_con_bloque_de_codigo():
    lineas_originales = [
        "linea1",
        "```python",
        "codigo1",
        "codigo2",
        "```",
        "linea2",
        "linea3",
    ]
    contenido = "\n".join(lineas_originales) + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        _escribir_archivo(tmp, "doc.md", contenido)
        documento = MDDocument()
        ok = documento.load_doc(tmp, "doc.md")
        assert ok is True
        assert len(documento.md_lines) == 7
        for md_line, texto in zip(documento.md_lines, lineas_originales):
            assert md_line.md_text == texto
        assert documento.md_lines[1].type == MD_LINE_TYPE.TEXT  # ```python
        assert documento.md_lines[4].type == MD_LINE_TYPE.TEXT  # ```


def test_carga_con_subrayado_en_primera_linea():
    lineas_originales = ["===", "resto"]
    contenido = "\n".join(lineas_originales) + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        _escribir_archivo(tmp, "doc.md", contenido)
        documento = MDDocument()
        ok = documento.load_doc(tmp, "doc.md")
        assert ok is True
        assert len(documento.md_lines) == 2
        assert documento.md_lines[0].type == MD_LINE_TYPE.TEXT


def test_carga_documento_grande():
    n = 3000
    lineas_originales = [f"linea {i}" for i in range(n)]
    contenido = "\n".join(lineas_originales) + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        _escribir_archivo(tmp, "doc.md", contenido)
        documento = MDDocument()
        ok = documento.load_doc(tmp, "doc.md")
        assert ok is True
        assert len(documento.md_lines) == n
        for i, md_line in enumerate(documento.md_lines):
            assert md_line.num_line == i + 1


def test_setter_num_line_sin_recursion():
    n = 3000
    lineas = [MDLine(f"linea {i}", None, None) for i in range(n)]
    for i in range(n - 1):
        lineas[i].next_line = lineas[i + 1]
        lineas[i + 1].prev_line = lineas[i]
    lineas[0].num_line = 1  # No debe lanzar RecursionError
    assert lineas[-1].num_line == n


def test_ida_y_vuelta_con_bloque_de_codigo():
    contenido = "linea1\n```python\ncodigo\n```\nlinea2\n"
    with tempfile.TemporaryDirectory() as tmp:
        _escribir_archivo(tmp, "doc.md", contenido)
        documento = MDDocument()
        ok = documento.load_doc(tmp, "doc.md")
        assert ok is True
        assert documento.join_lines() is True
        assert documento.document == contenido


def test_init_con_doc_path_y_doc_name_no_descarta_lineas():
    lineas_originales = ["uno", "dos", "tres"]
    contenido = "\n".join(lineas_originales) + "\n"
    with tempfile.TemporaryDirectory() as tmp:
        _escribir_archivo(tmp, "doc.md", contenido)
        documento = MDDocument(doc_path=tmp, doc_name="doc.md")
        assert len(documento.md_lines) == 3


if __name__ == "__main__":
    test_carga_con_bloque_de_codigo()
    test_carga_con_subrayado_en_primera_linea()
    test_carga_documento_grande()
    test_setter_num_line_sin_recursion()
    test_ida_y_vuelta_con_bloque_de_codigo()
    test_init_con_doc_path_y_doc_name_no_descarta_lineas()
    print("OK")
