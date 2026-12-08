#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless de `DocumentStateManager.get_visible_in_viewport` (T5 Etapa 3,
ítem A): rango por viewport + margen en pantallas. No instancian widgets Kivy.
"""

import math

from test_geometria_state_manager import _crear_state_manager

ALTO = 20.0   # alto de cada línea en estos tests
VP = 100.0    # alto del viewport (5 líneas)


def _sm(n):
    """StateManager con `n` líneas de alto ALTO (geometría al día)."""
    sm = _crear_state_manager(n)
    for i in range(n):
        sm.update_line_height(i, ALTO)
    sm.flush_geometry()
    return sm


def test_scroll_arriba_empieza_en_cero():
    sm = _sm(100)
    r = sm.get_visible_in_viewport(1.0, VP, 0.0)
    assert r[0] == 0
    # viewport [0,100]: líneas 0..5 (la 5 empieza en 100, borde inclusivo)
    assert r == list(range(0, 6))


def test_scroll_abajo_incluye_ultima_pantalla():
    sm = _sm(100)
    r = sm.get_visible_in_viewport(0.0, VP, 0.0)
    assert r[-1] == 99
    # top = 2000-100 = 1900 -> líneas desde la 94 (94*20+20=1900, inclusivo)
    assert r == list(range(94, 100))


def test_margen_en_pantallas_amplia_el_rango():
    sm = _sm(100)
    sin = sm.get_visible_in_viewport(0.5, VP, 0.0)
    con1 = sm.get_visible_in_viewport(0.5, VP, 1.0)
    con2 = sm.get_visible_in_viewport(0.5, VP, 2.0)
    assert set(sin) < set(con1) < set(con2)
    # 1 pantalla = 5 líneas más por lado
    assert con1[0] == sin[0] - 5 and con1[-1] == sin[-1] + 5
    assert con2[0] == sin[0] - 10 and con2[-1] == sin[-1] + 10


def test_margen_se_acota_en_los_bordes():
    sm = _sm(100)
    r = sm.get_visible_in_viewport(1.0, VP, 3.0)
    assert r[0] == 0
    r = sm.get_visible_in_viewport(0.0, VP, 3.0)
    assert r[-1] == 99


def test_scroll_fuera_de_rango_se_acota():
    sm = _sm(100)
    assert sm.get_visible_in_viewport(5.0, VP, 0.0) == \
        sm.get_visible_in_viewport(1.0, VP, 0.0)
    assert sm.get_visible_in_viewport(-3.0, VP, 0.0) == \
        sm.get_visible_in_viewport(0.0, VP, 0.0)


def test_margen_infinito_devuelve_todas():
    sm = _sm(100)
    assert sm.get_visible_in_viewport(0.3, VP, math.inf) == list(range(100))
    # también con viewport de alto 0 (inf * 0 = nan si no se cuidara)
    assert sm.get_visible_in_viewport(0.3, 0.0, math.inf) == list(range(100))


def test_lineas_filtradas_nunca_aparecen():
    sm = _sm(100)
    for i in range(0, 100, 2):
        sm.set_visibility(i, False)
    sm.flush_geometry()
    for sy in (1.0, 0.5, 0.0):
        r = sm.get_visible_in_viewport(sy, VP, 1.0)
        assert r and all(i % 2 == 1 for i in r)
    todas = sm.get_visible_in_viewport(0.5, VP, math.inf)
    assert todas == list(range(1, 100, 2))


def test_contenido_mas_corto_que_el_viewport_devuelve_todas():
    sm = _sm(3)  # 60 px < 100
    for sy in (1.0, 0.5, 0.0):
        assert sm.get_visible_in_viewport(sy, VP, 0.0) == [0, 1, 2]


def test_sin_lineas_visibles():
    sm = _sm(5)
    for i in range(5):
        sm.set_visibility(i, False)
    assert sm.get_visible_in_viewport(1.0, VP, 1.0) == []
