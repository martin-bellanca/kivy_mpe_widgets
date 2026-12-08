#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Tests headless de la lógica pura de reciclado (T5 Etapa 3, ítem B).
No instancian widgets Kivy ni importan Kivy.
"""

import math

from kivy_mpbe_widgets.wg_markdown2.core.recycling import (
    plan_recycle, scroll_y_for_top, top_px_for_scroll,
    scroll_alignment, aligned_top, limitar_entradas,
)


def _invariantes(plan, realized, wanted, pinned):
    desde = {a for a, _ in plan.reuse}
    hacia = [b for _, b in plan.reuse]
    # un pineado nunca se reusa ni se libera
    assert not (desde & pinned)
    assert not (set(plan.release) & pinned)
    # lo reusado/liberado sale de realized y es disjunto
    assert desde <= realized and set(plan.release) <= realized
    assert not (desde & set(plan.release))
    # los destinos y creaciones no estaban realizados
    assert not (set(hacia) & realized) and not (set(plan.create) & realized)
    # todo wanted queda cubierto
    cubierto = plan.keep | set(hacia) | set(plan.create)
    assert wanted <= cubierto
    # un pineado no realizado fuera de wanted no se crea
    assert not (((pinned - realized) - wanted) & set(plan.create))
    assert len(set(hacia)) == len(hacia)


def test_rangos_disjuntos():
    r, w = set(range(0, 5)), set(range(10, 15))
    p = plan_recycle(r, w, set())
    assert p.keep == set()
    assert p.reuse == list(zip(range(0, 5), range(10, 15)))
    assert p.create == [] and p.release == []
    _invariantes(p, r, w, set())


def test_rangos_solapados():
    r, w = set(range(0, 10)), set(range(5, 15))
    p = plan_recycle(r, w, set())
    assert p.keep == set(range(5, 10))
    assert p.reuse == [(0, 10), (1, 11), (2, 12), (3, 13), (4, 14)]
    assert p.create == [] and p.release == []
    _invariantes(p, r, w, set())


def test_rangos_iguales_no_op():
    r = set(range(3, 9))
    p = plan_recycle(r, set(r), set())
    assert p.keep == r
    assert p.reuse == [] and p.create == [] and p.release == []


def test_mas_libres_que_necesarias_libera():
    r, w = set(range(0, 10)), {20, 21}
    p = plan_recycle(r, w, set())
    assert p.reuse == [(0, 20), (1, 21)]
    assert p.release == list(range(2, 10))
    assert p.create == []
    _invariantes(p, r, w, set())


def test_menos_libres_que_necesarias_crea():
    r, w = {0, 1}, set(range(10, 15))
    p = plan_recycle(r, w, set())
    assert p.reuse == [(0, 10), (1, 11)]
    assert p.create == [12, 13, 14]
    assert p.release == []
    _invariantes(p, r, w, set())


def test_pineado_fuera_de_rango_se_conserva():
    r, w, pin = {0, 1, 2}, {10, 11}, {1}
    p = plan_recycle(r, w, pin)
    assert 1 in p.keep
    assert p.reuse == [(0, 10), (2, 11)]
    assert 1 not in p.release
    _invariantes(p, r, w, pin)


def test_pineado_nunca_se_recicla():
    r, w, pin = {0, 1, 2}, {10, 11, 12}, {0, 1, 2}
    p = plan_recycle(r, w, pin)
    assert p.keep == {0, 1, 2}
    assert p.reuse == [] and p.release == []
    assert p.create == [10, 11, 12]
    _invariantes(p, r, w, pin)


def test_pineado_no_realizado_en_wanted_va_a_create():
    r, w, pin = {0, 1}, {10, 11}, {10}
    p = plan_recycle(r, w, pin)
    # 10 es pineado: no entra a reuse (rebind rechaza en edición); se crea
    assert 10 in p.create
    assert p.reuse == [(0, 11)]
    assert p.release == [1]
    _invariantes(p, r, w, pin)


def test_pineado_no_realizado_fuera_de_wanted_no_se_crea():
    r, w, pin = {0, 1}, {0, 1}, {50}
    p = plan_recycle(r, w, pin)
    assert p.create == [] and p.reuse == [] and p.release == []
    assert p.keep == {0, 1}


def test_vacios():
    p = plan_recycle(set(), set(), set())
    assert p.keep == set() and p.reuse == [] and p.create == [] and p.release == []
    p = plan_recycle(set(), {1, 2}, set())
    assert p.create == [1, 2] and p.reuse == [] and p.release == []
    p = plan_recycle({1, 2}, set(), set())
    assert p.release == [1, 2] and p.create == [] and p.reuse == []


def test_ancla_scroll_ida_y_vuelta():
    total, vp = 1000.0, 200.0
    for top in (0.0, 123.0, 400.0, 800.0):
        sy = scroll_y_for_top(top, total, vp)
        assert math.isclose(top_px_for_scroll(sy, total, vp), top)
    assert scroll_y_for_top(0.0, total, vp) == 1.0
    assert scroll_y_for_top(800.0, total, vp) == 0.0


def test_ancla_scroll_clamp():
    total, vp = 1000.0, 200.0
    assert scroll_y_for_top(-50.0, total, vp) == 1.0
    assert scroll_y_for_top(5000.0, total, vp) == 0.0
    assert top_px_for_scroll(2.0, total, vp) == 0.0
    assert top_px_for_scroll(-1.0, total, vp) == 800.0


def test_ancla_scroll_contenido_corto():
    assert scroll_y_for_top(30.0, 100.0, 200.0) == 1.0
    assert scroll_y_for_top(30.0, 200.0, 200.0) == 1.0
    assert top_px_for_scroll(0.3, 100.0, 200.0) == 0.0


def test_ancla_cambia_total_height():
    # La misma ancla (top=300) con otro alto total da otro scroll_y,
    # pero conserva el desplazamiento en px.
    vp = 200.0
    sy2 = scroll_y_for_top(300.0, 2000.0, vp)
    assert math.isclose(top_px_for_scroll(sy2, 2000.0, vp), 300.0)


# ------------------------------------------------ alineación del scroll a línea
def test_alineacion_abajo_arriba_visible():
    # viewport: top=100, alto=200 -> [100, 300]
    assert scroll_alignment(350.0, 20.0, 100.0, 200.0) == 'bottom'
    assert scroll_alignment(290.0, 20.0, 100.0, 200.0) == 'bottom'  # cruza el borde
    assert scroll_alignment(50.0, 20.0, 100.0, 200.0) == 'top'
    assert scroll_alignment(90.0, 20.0, 100.0, 200.0) == 'top'
    assert scroll_alignment(150.0, 20.0, 100.0, 200.0) is None
    assert scroll_alignment(100.0, 200.0, 100.0, 200.0) is None  # justo entera


def test_alineacion_abajo_gana_si_sobresale_por_ambos():
    # línea más alta que el viewport: se mira primero por abajo
    assert scroll_alignment(50.0, 500.0, 100.0, 200.0) == 'bottom'


def test_aligned_top_abajo_y_arriba():
    # abajo: line_top + line_h + pad - view_h
    assert aligned_top('bottom', 500.0, 20.0, 200.0, 10.0, 2000.0) == 330.0
    # arriba: line_top - pad
    assert aligned_top('top', 500.0, 20.0, 200.0, 10.0, 2000.0) == 490.0


def test_aligned_top_recortes():
    assert aligned_top('top', 5.0, 20.0, 200.0, 10.0, 2000.0) == 0.0
    assert aligned_top('bottom', 1990.0, 10.0, 200.0, 10.0, 2000.0) == 1800.0
    assert aligned_top('bottom', 0.0, 20.0, 200.0, 10.0, 2000.0) == 0.0


def test_aligned_top_contenido_corto():
    assert aligned_top('bottom', 50.0, 20.0, 200.0, 10.0, 100.0) == 0.0
    assert aligned_top('top', 50.0, 20.0, 200.0, 10.0, 100.0) == 0.0


# ---------------------------------------------------------- limitar_entradas

def test_limitar_entradas_bajo_el_cupo():
    realized = {10, 11}
    wanted = set(range(8, 20))
    ef, dif = limitar_entradas(realized, wanted, {10, 11}, set(), 100)
    assert ef == wanted and dif == set()


def test_limitar_entradas_sobre_el_cupo_ordena_por_cercania():
    # núcleo 50..52 y 49 pineada faltantes; margen a ambos lados
    nucleo = {50, 51, 52}
    wanted = set(range(40, 63))
    pinned = {45}
    ef, dif = limitar_entradas(set(), wanted, nucleo, pinned, 5)
    # obligatorias: 50, 51, 52 y 45 (4); queda 1 libre: la más cercana al
    # núcleo, con desempate por índice (49 y 53 a distancia 1 -> 49)
    assert {45, 50, 51, 52} <= ef
    assert 49 in ef and 53 not in ef
    assert len(ef) == 5
    assert dif == wanted - ef


def test_limitar_entradas_obligatorias_pasan_el_cupo():
    nucleo = set(range(10, 30))
    ef, dif = limitar_entradas(set(), nucleo | {5, 6}, nucleo, set(), 3)
    assert nucleo <= ef
    assert dif == {5, 6}


def test_limitar_entradas_cupo_cero_o_negativo():
    nucleo = {10, 11}
    wanted = set(range(0, 20))
    for cupo in (0, -4):
        ef, dif = limitar_entradas(set(), wanted, nucleo, {3}, cupo)
        assert ef == {3, 10, 11}
        assert dif == wanted - ef


def test_limitar_entradas_no_difiere_realizadas_y_conserva_keep():
    realized = {20, 21, 22, 40}
    wanted = set(range(18, 40))
    pinned = {40}
    nucleo = {20, 21, 22}
    ef, dif = limitar_entradas(realized, wanted, nucleo, pinned, 4)
    assert not (dif & realized)
    keep_ef = plan_recycle(realized, ef, pinned).keep
    keep = plan_recycle(realized, wanted, pinned).keep
    assert keep_ef == keep
    assert len(ef - realized) == 4


def test_limitar_entradas_nucleo_vacio():
    wanted = set(range(10))
    ef, dif = limitar_entradas(set(), wanted, set(), set(), 3)
    # distancia 0 para todas: gana el menor índice
    assert ef == {0, 1, 2}
    assert dif == set(range(3, 10))


def test_limitar_entradas_diferidas_invariantes():
    realized = {5, 6, 30}
    wanted = set(range(0, 25))
    ef, dif = limitar_entradas(realized, wanted, {5, 6}, {30}, 2)
    assert not (dif & realized)
    assert dif <= wanted
    assert ef == wanted - dif
