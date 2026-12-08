#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Lógica pura del reciclado de filas (T5 Etapa 3). SIN imports de Kivy.

El editor mantiene sólo las filas (`MDDocumentLine`) dentro del viewport más un
margen; el resto de las líneas no tienen widget (el contenedor sólo tiene filas
reales, ubicadas por la geometría). Acá viven
las decisiones que no dependen de widgets:

- `plan_recycle`: qué filas conservar, reusar (rebind), crear o liberar.
- `limitar_entradas`: cupo de filas que entran al rango por frame (llenado
  progresivo del margen).
- `scroll_y_for_top` / `top_px_for_scroll`: conversión entre `scroll_y` del
  ScrollView y el desplazamiento en px desde arriba (ancla de scroll).
- `scroll_alignment` / `aligned_top`: a dónde scrollear para mostrar una línea
  (misma regla que `ScrollView.scroll_to` de Kivy), calculado con la geometría.

Todo opera con índices de línea (enteros) y sets/listas, así que se prueba
headless.

Autor: Martin Pablo Bellanca
"""

from dataclasses import dataclass, field
from typing import List, Set, Tuple


@dataclass
class RecyclePlan:
    """
    Resultado de `plan_recycle`.

    Attributes:
        keep: filas realizadas que se conservan (en `wanted` o pineadas).
        reuse: pares (desde, hacia): la fila de la línea `desde` se rebindea a
            la línea `hacia`.
        create: líneas que necesitan una fila nueva.
        release: filas que sobran (se liberan).
    """
    keep: Set[int] = field(default_factory=set)
    reuse: List[Tuple[int, int]] = field(default_factory=list)
    create: List[int] = field(default_factory=list)
    release: List[int] = field(default_factory=list)


def plan_recycle(realized: Set[int], wanted: Set[int],
                 pinned: Set[int]) -> RecyclePlan:
    """
    Planifica el reciclado de filas.

    Args:
        realized: índices de las líneas que hoy tienen fila real.
        wanted: índices que deben tener fila (viewport + margen).
        pinned: índices que NUNCA se reciclan (activa, en edición): conservan
            su fila si la tienen; si no la tienen y están en `wanted`, se crea
            (el rebind rechaza líneas en edición, por eso no se reusa una fila
            para ellas). Un pineado no realizado fuera de `wanted` no se crea.

    Returns:
        RecyclePlan con keep / reuse / create / release.
    """
    realized = set(realized)
    wanted = set(wanted)
    pinned = set(pinned)

    keep = realized & (wanted | pinned)
    libres = sorted(realized - wanted - pinned)
    necesarias = sorted(wanted - realized - pinned)
    pineadas_nuevas = (wanted & pinned) - realized

    reuse = list(zip(libres, necesarias))
    n = len(reuse)
    create = sorted(set(necesarias[n:]) | pineadas_nuevas)
    release = libres[n:]
    return RecyclePlan(keep=keep, reuse=reuse, create=create, release=release)


def limitar_entradas(realized: Set[int], wanted: Set[int], nucleo: Set[int],
                     pinned: Set[int], cupo: int) -> Tuple[Set[int], Set[int]]:
    """
    Limita cuántas filas nuevas entran al rango en un frame (llenado progresivo
    del margen, T5 ítem 3.13).

    Args:
        realized: índices de las líneas que hoy tienen fila real.
        wanted: índices que deben tener fila (viewport + margen).
        nucleo: índices del viewport (sin margen): entran siempre.
        pinned: índices pineados: entran siempre.
        cupo: cuántas filas pueden entrar en este frame. Las obligatorias
            (núcleo y pineadas faltantes) se descuentan del cupo pero entran
            aunque lo pasen.

    Las opcionales (las del margen) entran mientras quede cupo, las más
    cercanas al rango del núcleo primero (desempate por índice). Las líneas ya
    realizadas nunca se difieren, así que `plan_recycle` conserva las mismas
    filas con el wanted efectivo que con el completo.

    Returns:
        (wanted_efectivo, diferidas): `diferidas` son las líneas que quedan
        para los frames siguientes; `wanted_efectivo = wanted - diferidas`.
    """
    realized = set(realized)
    wanted = set(wanted)
    faltan = wanted - realized
    obligatorias = faltan & (set(nucleo) | set(pinned))
    opcionales = faltan - obligatorias
    libres = max(0, cupo - len(obligatorias))
    if len(opcionales) <= libres:
        return set(wanted), set()

    if nucleo:
        n_min, n_max = min(nucleo), max(nucleo)

        def distancia(i):
            if i < n_min:
                return n_min - i
            if i > n_max:
                return i - n_max
            return 0
    else:
        def distancia(i):
            return 0

    ordenadas = sorted(opcionales, key=lambda i: (distancia(i), i))
    diferidas = set(ordenadas[libres:])
    return wanted - diferidas, diferidas


def scroll_y_for_top(top_px: float, total_height: float,
                     viewport_height: float) -> float:
    """
    `scroll_y` del ScrollView (1.0 = arriba) que deja el borde superior del
    viewport a `top_px` px desde el comienzo del contenido. Acotado a [0, 1];
    con contenido más corto que el viewport no hay desplazamiento (1.0).
    """
    desplazable = total_height - viewport_height
    if desplazable <= 0:
        return 1.0
    return max(0.0, min(1.0, 1.0 - top_px / desplazable))


def top_px_for_scroll(scroll_y: float, total_height: float,
                      viewport_height: float) -> float:
    """
    Desplazamiento en px desde arriba del contenido para un `scroll_y` dado
    (inverso de `scroll_y_for_top`). 0 con contenido más corto que el viewport.
    """
    desplazable = max(0.0, total_height - viewport_height)
    return (1.0 - max(0.0, min(1.0, scroll_y))) * desplazable


def scroll_alignment(line_top: float, line_h: float, view_top: float,
                     view_h: float):
    """
    Alineación necesaria para mostrar entera una línea (regla de
    `ScrollView.scroll_to`: primero mira si sobresale por ABAJO, después por
    ARRIBA). Todo en px medidos desde arriba del contenido.

    Returns:
        'bottom' si la línea sobresale por abajo del viewport; 'top' si
        sobresale por arriba; None si ya está entera a la vista.
    """
    if line_top + line_h > view_top + view_h:
        return 'bottom'
    if line_top < view_top:
        return 'top'
    return None


def aligned_top(mode: str, line_top: float, line_h: float, view_h: float,
                pad: float, content_h: float) -> float:
    """
    Borde superior del viewport (px desde arriba del contenido) que muestra la
    línea alineada según `mode` ('bottom' o 'top'), con `pad` px de margen.
    Recortado a [0, max(0, content_h - view_h)].
    """
    if mode == 'bottom':
        top = line_top + line_h + pad - view_h
    else:
        top = line_top - pad
    return max(0.0, min(top, max(0.0, content_h - view_h)))
