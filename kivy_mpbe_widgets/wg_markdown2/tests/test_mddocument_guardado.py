#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless de guardado de documentos (helpers_mpbe) — ítem B19 del ledger.

Antes del fix, `MDDocument.save_doc` devolvía None tanto al guardar como al
fallar (imprimía el error), y `save_as_doc` no devolvía nada: el llamador
no podía enterarse de que el guardado había fallado.
"""

import os
import tempfile

os.environ["KIVY_NO_ARGS"] = "1"
os.environ["KIVY_NO_CONSOLELOG"] = "1"
os.environ["KIVY_NO_FILELOG"] = "1"

from helpers_mpbe.markdown_document.md_document import MDDocument


def _leer(ruta):
    with open(ruta, 'r', encoding='utf-8') as archivo:
        return archivo.read()


def test_save_doc_exitoso_escribe_y_devuelve_true():
    with tempfile.TemporaryDirectory() as tmp:
        documento = MDDocument()
        documento.document = "linea1\nlinea2\n"
        documento.doc_path = tmp + '/'
        documento.doc_name = "doc.md"
        assert documento.save_doc() is True
        assert _leer(os.path.join(tmp, "doc.md")) == "linea1\nlinea2\n"


def test_save_doc_carpeta_inexistente_devuelve_false():
    with tempfile.TemporaryDirectory() as tmp:
        documento = MDDocument()
        documento.document = "x\n"
        documento.doc_path = os.path.join(tmp, "no_existe") + '/'
        documento.doc_name = "doc.md"
        assert documento.save_doc() is False


def test_save_as_doc_devuelve_true_y_escribe_en_ruta_nueva():
    with tempfile.TemporaryDirectory() as tmp:
        documento = MDDocument()
        documento.document = "contenido\n"
        assert documento.save_as_doc(tmp, "nuevo.md") is True
        assert _leer(os.path.join(tmp, "nuevo.md")) == "contenido\n"


def test_save_as_doc_carpeta_inexistente_devuelve_false():
    with tempfile.TemporaryDirectory() as tmp:
        documento = MDDocument()
        documento.document = "contenido\n"
        assert documento.save_as_doc(os.path.join(tmp, "no_existe"), "nuevo.md") is False


if __name__ == "__main__":
    test_save_doc_exitoso_escribe_y_devuelve_true()
    test_save_doc_carpeta_inexistente_devuelve_false()
    test_save_as_doc_devuelve_true_y_escribe_en_ruta_nueva()
    test_save_as_doc_carpeta_inexistente_devuelve_false()
    print("OK")
