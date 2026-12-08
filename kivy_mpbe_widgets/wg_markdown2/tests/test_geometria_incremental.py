#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless del recálculo incremental de geometría de DocumentStateManager
(T5 Etapa 3, ítem 3.12): listas planas alineadas, recálculo desde una línea,
equivalencia de `get_visible_in_viewport` (bisect) con la versión lineal.
No instancian widgets Kivy.
"""

import math
import random

from test_geometria_state_manager import _crear_state_manager
from helpers_mpbe.markdown_document.md_document import MDLine


def _nueva_linea(texto="nueva"):
    linea = MDLine(texto, None, None, num_line=1)
    linea.update_type()
    return linea


def _sm_aleatorio(rng, n):
    """StateManager con alturas aleatorias (incluye 0) y algunas filtradas."""
    sm = _crear_state_manager(n)
    for i in range(n):
        sm.update_line_height(i, float(rng.choice([0, 10, 20, 35, 50])))
    for i in range(n):
        if rng.random() < 0.25:
            sm.set_visibility(i, False)
    sm.flush_geometry()
    return sm


def _referencia(sm):
    """(ys, total) calculados desde cero: acumulado de altos visibles; las
    filtradas toman el acumulado sin sumar su alto."""
    ys = []
    y = 0.0
    for i, st in enumerate(sm._line_states):
        ys.append(y)
        if i in sm._visible_indices:
            y += st.height
    return ys, y


def _verificar(sm):
    sm.flush_geometry()
    n = len(sm._line_states)
    assert len(sm._line_heights) == n and len(sm._line_y_positions) == n
    ys, total = _referencia(sm)
    for i, st in enumerate(sm._line_states):
        assert sm._line_heights[i] == st.height
        assert sm._line_y_positions[i] == st.y_position
        assert st.y_position == ys[i], (i, st.y_position, ys[i])
    assert sm.total_height == total
    assert sm._line_y_positions == sorted(sm._line_y_positions)


# ----------------------------------------------------------------- caso (a)
def test_secuencias_aleatorias_mantienen_invariante_y_referencia():
    rng = random.Random(12345)
    for _ in range(30):
        sm = _sm_aleatorio(rng, rng.randint(1, 25))
        _verificar(sm)
        for _ in range(60):
            n = len(sm._line_states)
            op = rng.choice(["alto", "vis", "ins", "del", "mov", "flush"])
            if op == "alto" and n:
                sm.update_line_height(rng.randrange(n), float(rng.choice([0, 5, 20, 40])))
            elif op == "vis" and n:
                sm.set_visibility(rng.randrange(n), rng.random() < 0.6)
            elif op == "ins":
                sm.insert_line(rng.randint(0, n), _nueva_linea())
            elif op == "del" and n > 1:
                sm.remove_line(rng.randrange(n))
            elif op == "mov" and n > 1:
                sm.move_line(rng.randrange(n), rng.randrange(n))
            elif op == "flush":
                sm.flush_geometry()
            _verificar(sm)


# ----------------------------------------------------------------- caso (b)
def test_geometry_desde_acumula_el_minimo_y_se_limpia():
    sm = _crear_state_manager(10)
    sm.flush_geometry()
    assert sm._geometry_desde is None and not sm.geometry_dirty
    sm.update_line_height(6, 99.0)
    assert sm._geometry_desde == 6 and sm.geometry_dirty
    sm.update_line_height(8, 99.0)
    assert sm._geometry_desde == 6
    sm.set_visibility(3, False)
    assert sm._geometry_desde == 3
    sm.update_line_height(5, 77.0)
    assert sm._geometry_desde == 3
    sm.flush_geometry()
    assert sm._geometry_desde is None and not sm.geometry_dirty
    _verificar(sm)


# ----------------------------------------------------------------- caso (c)
def _viewport_lineal(sm, scroll_y, viewport_height, buffer_screens=1.0):
    """COPIA de la implementación lineal previa a 3.12 (referencia)."""
    sm.flush_geometry()
    if not sm._visible_indices:
        return []
    visibles = sorted(sm._visible_indices)
    if math.isinf(buffer_screens):
        return visibles
    scroll_y = max(0.0, min(1.0, scroll_y))
    desplazable = max(0.0, sm.total_height - viewport_height)
    top = (1.0 - scroll_y) * desplazable
    margen = buffer_screens * viewport_height
    rango_ini = top - margen
    rango_fin = top + viewport_height + margen
    resultado = []
    for index in visibles:
        state = sm._line_states[index]
        line_top = state.y_position
        line_bottom = state.y_position + state.height
        if line_top > rango_fin:
            break
        if line_bottom >= rango_ini:
            resultado.append(index)
    return resultado


def test_viewport_equivale_a_la_version_lineal():
    rng = random.Random(777)
    for _ in range(25):
        sm = _sm_aleatorio(rng, rng.randint(1, 60))
        for vp in (30.0, 100.0, 250.0, sm.total_height + 500.0):
            for scroll_y in (0.0, 1.0, 0.25, 0.5, 0.9, -0.5, 1.7):
                for margen in (0.0, 0.5, 1.0, 3.0, math.inf):
                    esperado = _viewport_lineal(sm, scroll_y, vp, margen)
                    obtenido = sm.get_visible_in_viewport(scroll_y, vp, margen)
                    assert obtenido == esperado, (scroll_y, vp, margen)


def test_viewport_borde_inclusivo_y_alto_cero():
    sm = _crear_state_manager(6)
    for i, h in enumerate([20, 0, 20, 0, 0, 20]):
        sm.update_line_height(i, float(h))
    sm.flush_geometry()
    # top=20, margen 0: la línea 0 termina justo en 20 (incluida) y las de alto 0
    for scroll_y in (1.0, 0.5, 0.0):
        for vp in (10.0, 20.0):
            assert (sm.get_visible_in_viewport(scroll_y, vp, 0.0)
                    == _viewport_lineal(sm, scroll_y, vp, 0.0))


# ----------------------------------------------------------------- caso (d)
class _EspiaLista(list):
    """Lista que registra los índices que se escriben."""
    def __init__(self, datos):
        super().__init__(datos)
        self.escritos = []

    def __setitem__(self, i, v):
        self.escritos.append(i)
        super().__setitem__(i, v)


def test_recalculo_desde_k_no_escribe_lineas_anteriores():
    sm = _crear_state_manager(20)
    sm.flush_geometry()
    sm._line_y_positions = _EspiaLista(sm._line_y_positions)
    k = 12
    # Alterar alturas a mano en las listas planas y recalcular desde k
    for i in range(k, 20):
        sm._line_heights[i] += 7.0
        sm._line_states[i].height = sm._line_heights[i]
    sm._recalculate_geometry(k)
    escritos = sm._line_y_positions.escritos
    assert escritos and min(escritos) >= k + 1  # la línea k mantiene su y
    assert all(i >= k for i in escritos)
    _verificar(sm)
