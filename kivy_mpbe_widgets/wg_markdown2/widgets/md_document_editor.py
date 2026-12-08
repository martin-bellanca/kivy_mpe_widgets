#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
MDDocumentEditor - Widget principal del editor de Markdown

Este es el widget coordinador principal que integra todos los componentes:
- ScrollView para navegación
- FocusBehavior para eventos de teclado
- ThemableBehavior para temas visuales
- StateManager para lógica
- RecycleBoxLayout para rendering

Responsabilidades:
1. Coordinar StateManager y RecycleBoxLayout
2. Manejar eventos de usuario (scroll, teclado, mouse)
3. Cargar y mostrar documentos
4. Activar/desactivar líneas (Etapa I: básico)

Fecha: 2026-01-12
Autor: Martin Pablo Bellanca
"""

import math
import os  # T5DBG
import re
import time  # T5DBG
from bisect import bisect_right
from contextlib import contextmanager
from typing import Optional
from kivy.uix.scrollview import ScrollView
from kivy.uix.behaviors import FocusBehavior
from kivy.core.window import Window
from kivy.properties import ObjectProperty, NumericProperty
from kivy.animation import Animation
from kivy.logger import Logger
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.widget import Widget
from kivy.graphics import Color, Line

# Importar ThemableBehavior
from kivy_mpbe_widgets.theming import ThemableBehavior
from kivy_mpbe_widgets.wg_markdown2.widgets.md_labels import MDTextLabel
from kivy_mpbe_widgets.wg_markdown2.widgets.md_document_line import (
    MDDocumentLine, EDITOR_PLACEMENT_OVERLAY, EDITOR_PLACEMENT_BELOW,
)

# Importar componentes core
from ..core.state_manager import DocumentStateManager as StateManager
from ..core.recycling import (
    plan_recycle, limitar_entradas, scroll_y_for_top, top_px_for_scroll,
    scroll_alignment, aligned_top,
)
from ..core.recycle_box_layout import RecycleBoxLayout  # Version a Futuro
# from ..core.list_box_layout import ListBoxLayout  # Voy a usar BoxLayout por ahora para simplificar (Etapa I)
from ..core.undo_commands import (
    TextModifiedCommand, InsertLinesCommand, RemoveLinesCommand,
    MoveLinesCommand, MacroCommand,
)

# Undo/Redo (Inc 4): pila de comandos deshacer/rehacer
from kivy_mpbe_widgets.wg_undo.undo_manager import UndoManager

# Importar MDDocument
from helpers_mpbe.markdown_document.md_document import MDDocument, MDLine


def _t5dbg_float_env(nombre):  # T5DBG
    """Lee una variable de entorno como float (acepta 'inf'); None si falta o es inválida."""  # T5DBG
    valor = os.environ.get(nombre)  # T5DBG
    if not valor:  # T5DBG
        return None  # T5DBG
    try:  # T5DBG
        return float(valor)  # T5DBG
    except ValueError:  # T5DBG
        Logger.warning(f"T5DBG: {nombre}={valor!r} inválido, se ignora")  # T5DBG
        return None  # T5DBG


class MDDocumentEditor(FocusBehavior, ScrollView, ThemableBehavior):
    """
    Editor de documento Markdown con reciclaje inteligente.

    Este es el widget principal que el usuario instancia en su app.
    Coordina todos los componentes internos.

    Attributes:
        state_manager (StateManager): Gestor de estados
        recycle_layout (RecycleBoxLayout): Layout con reciclaje
        active_line_widget (MDDocumentLineEditor): Widget activo actual
        md_document (MDDocument): Documento cargado

    Properties:
        theme (ObjectProperty): Tema visual (de ThemableBehavior)

    Example:
        >>> editor = MDDocumentEditor()
        >>> editor.load_document(md_document)
        >>> # Usuario puede scrollear, click en líneas, etc.

    Note:
        Etapa I implementa funcionalidad básica:
        - Cargar documento
        - Mostrar con reciclaje
        - Scroll fluido
        - Click para activar (sin edición todavía)
    """

    # Kivy properties
    theme = ObjectProperty(None)
    # Progreso (0..1) de la animación del scroll a una línea (`_scroll_to_line`).
    _anim_scroll_t = NumericProperty(0.0)
    # Padding efectivo del scroll a una línea: es el de la llamada anterior
    # `scroll_to(widget, padding=dp(10))`, porque Kivy aplica `dp()` otra vez
    # dentro de `scroll_to` (de ahí el dp(dp(10))).
    _SCROLL_PAD = dp(dp(10))
    # Máximo de filas del margen que entran al rango por frame (T5 ítem 3.13,
    # llenado progresivo). Las del viewport y las pineadas no esperan: entran
    # siempre, aunque pasen el cupo. Mientras hay un salto animado el cupo del
    # margen es 0: el ancla no corrige durante la animación y una fila del
    # margen que entra en un frame sin paso de scroll movería lo que se ve.
    _CUPO_FILAS_POR_FRAME = 16

    def __init__(self, **kwargs):
        """
        Inicializa el MDDocumentEditor.

        Crea todos los componentes necesarios y los conecta.
        """
        # ====================================================================
        # Referencias (inicializar ANTES de super para evitar errores)
        # ====================================================================
        self.state_manager = StateManager()
        self.doc_lines_layout = None
        self.active_line_widget = None
        # Config: ubicación del editor en modo edición ('overlay' | 'below').
        # Honrada como kwarg: MDDocumentEditor(editor_placement='below'|'overlay').
        #   'overlay' (default) = input translúcido SOBRE el label: sin reflow y
        #       deslizamiento suave entre líneas en ambos sentidos.
        #   'below' = input opaco DEBAJO del label: funcional, pero al saltar de
        #       línea editando parpadea (el gráfico de selección no acompaña al
        #       widget cuando la fila reflowea). Queda como opción.
        # Debe fijarse antes de populate_md_lines (cada fila lo toma al crearse).
        self.editor_placement = kwargs.pop('editor_placement',
                                           EDITOR_PLACEMENT_OVERLAY)
        # Config (T5 Etapa 3): margen del rango de filas reales, en pantallas
        # (múltiplos del alto del viewport) por arriba y por abajo. Sólo las
        # líneas dentro de viewport ± margen son filas reales; el resto no tiene
        # widget (el contenedor sólo tiene filas reales). Honrada como kwarg:
        # MDDocumentEditor(viewport_buffer_screens=1.0).
        # Default `math.inf` = SIN límite (todas las filas reales, como antes del
        # reciclado) hasta cerrar la Etapa 4 de T5: entrar a editar una línea no
        # realizada necesita el ítem 4.3 (Hallazgo 10). Decisión de MB 2026-12-06.
        self.viewport_buffer_screens = kwargs.pop('viewport_buffer_screens',
                                                  math.inf)
        _dbg = _t5dbg_float_env('T5DBG_BUFFER')  # T5DBG
        if _dbg is not None:  # T5DBG
            self.viewport_buffer_screens = _dbg  # T5DBG
        if os.environ.get('T5DBG_PLACEMENT') == EDITOR_PLACEMENT_BELOW:  # T5DBG
            self.editor_placement = EDITOR_PLACEMENT_BELOW  # T5DBG
        # Búsqueda vigente (T5): las filas reciclables la consultan al rebindear.
        self._search_needle = None
        self._search_case = False
        # self.md_document: Optional[MDDocument] = None  md_document esta en state_manager?
        self.last_scroll_y = 1.0
        # Columna objetivo del cursor en edición (goal column): se mantiene al
        # saltar ↑/↓ por líneas cortas y se reubica al moverse horizontal.
        # _edit_last_placed = columna real donde quedó el cursor (para detectar
        # movimiento horizontal del usuario entre saltos verticales).
        self._edit_goal_col = None
        self._edit_last_placed = None
        # Selección múltiple contigua (Inc 3e): índices con verde y ancla del
        # rango (donde arrancó la selección con Shift).
        self._selected_set = set()
        self._selection_anchor = None
        # Clipboard interno estructurado (Inc 3e.4): lista de md_text por línea
        # (preserva líneas multilínea a futuro: tablas/mermaid). _clipboard_sig
        # = firma de lo puesto en el clipboard del sistema, para detectar si el
        # contenido lo cambió otra app.
        self._clipboard_lines = None
        self._clipboard_sig = None
        # Undo/Redo (Inc 4 A2): pila de comandos a nivel documento. Se limpia al
        # cargar un documento nuevo (populate_md_lines).
        self.undo_manager = UndoManager()
        # Supresión del auto-commit de texto (A2.2): durante una op estructural
        # (partir/unir líneas) la línea que sale de edición NO debe apilar su
        # propio TextModifiedCommand — el cambio ya va dentro del MacroCommand.
        self._suppress_edit_commit = False

        # ====================================================================
        # Configuración de ScrollView (ANTES de super().__init__)
        # ====================================================================
        kwargs.setdefault('do_scroll_x', False)
        kwargs.setdefault('do_scroll_y', True)
        kwargs.setdefault('scroll_type', ['bars', 'content'])
        kwargs.setdefault('bar_width', 10)

        # Inicializar ScrollView y behaviors
        super().__init__(**kwargs)

        # ====================================================================
        # Inicialización diferida (después de que ScrollView esté listo)
        # ====================================================================
        # Clock.schedule_once(self._init_components, 0)
        self._init_components(0)


    def _init_components(self, dt):
        """
        Inicializa componentes después de que ScrollView esté completamente listo.

        Se llama con Clock.schedule_once para evitar problemas de inicialización
        con herencia múltiple (FocusBehavior, ThemableBehavior, ScrollView).
        """
        # ====================================================================
        # StateManager (lógica)
        # ====================================================================
        # self.state_manager = StateManager()

        # ====================================================================
        # RecycleBoxLayout (rendering)
        # ====================================================================
        # self.doc_lines_layout = RecycleBoxLayout(  # Versión Futura
        #     state_manager=self.state_manager
        # )

        # self.doc_lines_layout = ListBoxLayout(  # Versión Actual
        #     state_manager=self.state_manager
        # )
        # Contenedor de filas reales (T5 Etapa 3, ítem 3.9): un Widget SIN layout,
        # hijo directo del ScrollView, con SÓLO las filas reales. Cada fila se
        # ubica a mano donde dice la geometría del StateManager (`_ubicar_filas`).
        # Su alto es max(alto total, alto del viewport): con contenido más corto
        # que la pantalla las líneas quedan arriba. El ScrollView deja el
        # viewport en (0, 0) y scrollea con una traslación, así que las
        # coordenadas de las filas son relativas a (0, 0) del contenedor.
        self.doc_lines_layout = Widget(size_hint_y=None, height=self.height)
        # El ancho lo pone el ScrollView (size_hint_x=1); cada fila lo copia.
        self.doc_lines_layout.bind(width=self._on_ancho_contenedor)

        # Filas reales: LineState -> MDDocumentLine (T5 Etapa 3). LineState no
        # define __eq__: hashea por identidad, sirve de clave. Una fila es
        # HUÉRFANA si su estado ya no está en el StateManager (línea borrada, o
        # documento nuevo cuya geometría se recalcula mientras `_filas` todavía
        # tiene las filas del viejo): los recorridos que usan la geometría la
        # saltean.
        self._filas = {}
        # Refresco coalescido (uno por frame) de las filas realizadas.
        self._refresh_trigger = Clock.create_trigger(self._do_refresh, -1)
        # Filas sobrantes del frame (T5 ítem 3.11): las que un refresco sacó de
        # `_filas` pero siguen en el contenedor (sin ubicar y con el hover
        # vivo), para que un refresco posterior del mismo frame las rebindee en
        # vez de crear otras. Se liberan al terminar los refrescos del frame;
        # si hay llenado pendiente (ítem 3.13) no se liberan: se sacan del
        # contenedor (sin `release()`, fuera de pantalla) y quedan acá para
        # rebindearse en los frames siguientes.
        self._sobrantes = []
        self._sobrantes_trigger = Clock.create_trigger(self._liberar_sobrantes, -1)
        # Llenado progresivo del margen (T5 ítem 3.13): hay líneas del rango
        # deseado diferidas por el cupo de entradas por frame.
        self._llenado_pendiente = False
        # Filas que entraron al rango en el frame `_frame_entradas`
        # (`Clock.frames`); el contador se resetea cuando cambia el frame.
        self._entradas_frame = 0
        self._frame_entradas = -1
        # Timeout 0: armado durante las rondas -1, corre en el frame SIGUIENTE.
        self._llenado_trigger = Clock.create_trigger(self._continuar_llenado, 0)
        # Ancla de scroll (sólo con margen finito): (LineState, offset en px) de
        # la línea que cruza el borde superior del viewport.
        self._ancla = None
        self._corrigiendo_ancla = False   # el cambio de scroll_y es una corrección
        self._scroll_animando = False     # hay un salto animado en curso
        # Salto animado (px) hacia una línea: (LineState destino, modo, top inicial)
        self._scroll_anim = None

        self.add_widget(self.doc_lines_layout)

        # ====================================================================
        # Bind eventos
        # ====================================================================
        self.bind(scroll_y=self._on_scroll)
        self.bind(size=self._on_size_changed)
        self.bind(_anim_scroll_t=self._on_anim_scroll_t)

        # Eventos estructurales del StateManager: el editor mantiene sus filas
        # y el layout en sync con inserciones/borrados/movimientos (Inc 3c).
        self.state_manager.bind(
            on_line_added=self._on_line_added,
            on_line_removed=self._on_line_removed,
            on_line_moved=self._on_line_moved,
            # Reciclado (T5 Etapa 3): se recalculó la geometría (reubicar filas,
            # ancla de scroll y rango) y cambia la activa / la edición (pineadas).
            on_geometry_changed=self._on_geometry_changed,
            on_line_state_changed=self._on_line_state_changed,
        )
        self._t5dbg_init()  # T5DBG

        # Teclado a nivel Window (enfoque robusto, como el editor viejo): así la
        # navegación no depende de que el widget tenga el foco de Kivy (evita que
        # se rompa al salir de edición con Escape/Enter). Gateado por _kbd_active
        # (documento en uso) y por NO estar editando.
        self._kbd_active = False
        Window.bind(on_key_down=self._on_window_key_down)

        # Foco (Inc 5 F1): el editor comparte FocusBehavior de Kivy con los paneles
        # (un solo foco a la vez). Al GANAR foco (click en una línea / Tab) activa
        # su teclado y muestra el marco de foco. NO se apaga al PERDER foco: editar
        # pasa el foco al input inline y Escape no re-enfoca el editor, y el teclado
        # a nivel Window debe seguir vivo. El apagado lo dispara el coordinador de
        # la app (`deactivate_keyboard`) cuando otro panel toma el foco.
        self.bind(focus=self._on_focus_gained)
        with self.canvas.after:
            self._focus_color = Color(rgba=(0, 0, 0, 0))
            self._focus_frame = Line(
                width=1.5,
                rectangle=(self.x, self.y, self.width, self.height))
        self.bind(pos=self._update_focus_frame, size=self._update_focus_frame)

        Logger.info("MDDocumentEditor: Initialized")


        # ==========================================================================
    
    # ==========================================================================
    # CORE: Gestión de Documento
    # ==========================================================================

    # ========================================================================
    # FOCO (Inc 5 F1)
    # ========================================================================

    # Color del marco de foco del editor (naranja acento).
    _FOCUS_RGBA = (0.8, 0.4, 0.2, 1)

    def _on_focus_gained(self, instance, value):
        """
        El editor ganó/perdió el foco de Kivy. Sólo reacciona al GANARLO: activa el
        teclado y muestra el marco. Al perderlo NO se apaga (editar pasa el foco al
        input inline y el teclado a nivel Window debe seguir vivo); el apagado lo
        hace `deactivate_keyboard` desde el coordinador de la app.
        """
        if value and hasattr(self, '_focus_color'):
            self._kbd_active = True
            self._focus_color.rgba = self._FOCUS_RGBA

    def deactivate_keyboard(self):
        """
        Apaga el teclado del editor y oculta su marco de foco. Lo llama el
        coordinador de foco de la app cuando otro panel toma el foco (Inc 5 F1).
        """
        self._kbd_active = False
        if hasattr(self, '_focus_color'):
            self._focus_color.rgba = (0, 0, 0, 0)

    def _update_focus_frame(self, *args):
        """Reubica el marco de foco al mover/redimensionar el editor."""
        if hasattr(self, '_focus_frame'):
            self._focus_frame.rectangle = (self.x, self.y, self.width, self.height)

    def _alto_contenedor(self) -> float:
        """Alto que corresponde al contenedor: max(alto total, alto del viewport)."""
        return max(self.state_manager.total_height, self.height)

    def _on_ancho_contenedor(self, contenedor, ancho):
        """El ScrollView cambió el ancho del contenedor: las filas lo copian."""
        self._ubicar_filas()

    def _es_huerfana(self, estado) -> bool:
        """True si `estado` ya no es el LineState de su índice en el StateManager."""
        sm = self.state_manager
        return not (0 <= estado.index < sm.get_total_lines()
                    and sm.get_state(estado.index) is estado)

    def _ubicar_filas(self):
        """
        Ubica cada fila real donde dice la geometría del StateManager: ancho del
        contenedor y borde superior = alto del contenedor - `y_position`. Recorre
        sólo las filas reales (nunca todas las líneas) y saltea las huérfanas.
        Una fila filtrada ya tiene alto 0 y opacity 0: queda donde esté.
        """
        contenedor = self.doc_lines_layout
        if contenedor is None:
            return
        alto = contenedor.height
        ancho = contenedor.width
        for estado, fila in self._filas.items():
            if self._es_huerfana(estado):
                continue
            fila.x = 0
            fila.width = ancho
            if estado.visible:
                fila.top = alto - estado.y_position

    def _agregar_fila(self, estado):
        """
        Crea la fila de `estado` (ya con el ancho del contenedor, para que el
        label no envuelva primero a 100 px), la agrega al contenedor y a
        `_filas`. NO la ubica (lo hace `_ubicar_filas` en el mismo refresco).
        """
        fila = self._create_line_widget(estado)
        self._filas[estado] = fila
        self.doc_lines_layout.add_widget(fila)
        return fila

    def _soltar_fila(self, fila):
        """Libera una fila (desbindea eventos globales) y la saca del contenedor."""
        fila.release()
        self.doc_lines_layout.remove_widget(fila)
        if self.active_line_widget is fila:
            self.active_line_widget = None

    def _cancelar_scroll_animado(self):
        """Cancela un scroll animado en curso a una línea (sin mover nada más)."""
        Animation.cancel_all(self, '_anim_scroll_t')
        self._scroll_anim = None
        self._scroll_animando = False

    def _release_line_widgets(self):
        """
        Descarta todas las filas de línea: desbindea los eventos globales de las
        filas (Window.mouse_pos del hover, Window.on_key_down de la edición) y
        limpia el contenedor, `_filas`, el scroll animado en curso y la
        referencia a la fila activa.
        Evita fugas de binds al repoblar el documento.
        """
        for fila in self._filas.values():
            fila.release()
        for fila in self._sobrantes:
            fila.release()
        self._sobrantes = []
        self._sobrantes_trigger.cancel()
        self._llenado_trigger.cancel()
        self._llenado_pendiente = False
        if self.doc_lines_layout:
            self.doc_lines_layout.clear_widgets()
        self._filas = {}
        self._cancelar_scroll_animado()
        self._ancla = None
        self.active_line_widget = None
        self._selected_set = set()
        self._selection_anchor = None

    def initialize_document(self):
        """
        Inicializa/resetea el documento a estado vacío.

        Limpia:
        - Filas de líneas (widgets) y su mapa (desbindeando eventos globales)
        - StateManager
        - Referencia a la línea activa
        """
        # Limpiar widgets de línea (desbindea eventos globales)
        self._release_line_widgets()

        # Limpiar estado
        if self.state_manager:
            self.state_manager._clear_all()

        Logger.info("MDDocumentEditorV2: Document initialized")

    def populate_md_lines(self, md_document:MDDocument):  # md_lines: list[MDLine]
        """
        Carga el documento desde un MDDocument.

        Esta es la función principal para cargar contenido en el editor.

        Args:
            md_lines: Lista de líneas del documento markdown

        Side Effects:
            - Inicializa estados en StateManager
            - Crea services
            - Popula RecycleView.data con estados
        """
        if not md_document:
            Logger.warning("MDDocumentEditorV2: populate_from_md_lines with empty list")
            self.initialize_document()
            return

        md_lines = md_document.md_lines

        t0 = time.perf_counter()  # T5DBG
        # FASE 1: Inicializar estados en el StateManager (crea un LineState por línea)
        self.state_manager.set_document(md_document)
        Logger.info(f"MDDocumentEditorV2: Initialized {len(md_lines)} line states")

        # FASE 2: Construir las filas UNA sola vez, atadas a su LineState.
        # Descartar lo anterior (desbindea eventos globales; no duplicar, Inc 0).
        t_lib = time.perf_counter()  # T5DBG
        self._release_line_widgets()
        t_lib = time.perf_counter() - t_lib  # T5DBG
        # El teclado del documento se re-activa al activar una línea del nuevo doc
        self._kbd_active = False
        # El historial de undo/redo es por documento: empezar limpio (como V1)
        self.undo_manager.clear_stack()
        # Documento nuevo: la búsqueda anterior ya no rige
        self._search_needle = None
        self._search_case = False

        # T5 Etapa 3: fila real sólo para las líneas del rango inicial (viewport
        # ± margen); el resto no tiene widget. Con margen infinito el rango son
        # TODAS las líneas y no hay que consultar la geometría.
        if self._margen_finito():
            rango = set(self.state_manager.get_visible_in_viewport(
                self.scroll_y, self.height, self.viewport_buffer_screens))
        else:
            rango = None
        for line_state in self.state_manager.get_line_states():
            if rango is None or line_state.index in rango:
                self._agregar_fila(line_state)

        # Alto del contenedor y ubicación de las filas por la geometría. Con
        # margen finito, además, el ancla del scroll actual (para que realizar
        # filas no desplace lo que se ve) y un refresco (la geometría real de
        # las filas recién creadas pudo correr el rango).
        self.doc_lines_layout.height = self._alto_contenedor()
        self._ubicar_filas()
        if self._margen_finito():
            self._registrar_ancla(self.scroll_y)
        self._refresh_visible_widgets()
        self._t5dbg_load(t0, t_lib, len(md_lines))  # T5DBG

        Logger.info(f"MDDocumentEditorV2: Document populated with {len(md_lines)} lines")

    def _create_line_widget(self, line_state):
        """
        Crea una fila MDDocumentLine para `line_state` y le cablea los callbacks
        del coordinador (navegación entre líneas en edición y tipeo en vivo).
        No la agrega al contenedor ni a `_filas` (eso lo hace quien llama).
        Al final la pinta desde el estado (selección, coincidencia de búsqueda,
        filtro), igual que una fila rebindeada (T5 Etapa 3).
        """
        line_widget = MDDocumentLine(
            line_state, placement=self.editor_placement,
            width=self.doc_lines_layout.width)
        self._t5dbg_cont['creadas'] += 1  # T5DBG
        line_widget.on_edit_nav = self._on_line_edit_nav
        line_widget.on_edit_text = self._on_line_edit_text
        line_widget.on_edit_split = self._on_line_edit_split
        line_widget.on_edit_merge = self._on_line_edit_merge
        line_widget.on_edit_move_line = self._on_line_edit_move_line
        line_widget.on_edit_insert_above = self._on_line_edit_insert_above
        line_widget.on_edit_title_nav = self._on_line_edit_title_nav
        line_widget.on_edit_select = self._on_line_edit_select
        line_widget.on_edit_commit = self._on_line_edit_commit
        line_widget.on_edit_undo = self._on_edit_undo
        line_widget.on_row_height = self._on_line_row_height
        line_widget.search_highlighter = self._apply_cached_search_highlight
        # Ancho real YA: sin esto el label nace a 100 px, envuelve de más y
        # reporta un alto inflado hasta que corren los layouts del frame siguiente.
        line_widget.do_layout()
        line_widget._cell.do_layout()
        if hasattr(line_widget.label, 'texture_update'):  # el separador no es Label
            line_widget.label.texture_update()
        line_widget.paint_from_state()
        if line_state.visible:
            # El label pudo nacer ya con su alto final (sin disparar un
            # cambio de altura que active el callback): reportarlo una vez
            # ahora que el callback ya está cableado (T5).
            self._on_line_row_height(line_state.index, line_widget.height)
        return line_widget

    def _apply_cached_search_highlight(self, markup_text):
        """Aplica a `markup_text` el resaltado de la búsqueda vigente (cacheada)."""
        return self._highlight_matches(markup_text, self._search_needle,
                                       self._search_case)

    def _on_line_row_height(self, index, height):
        """La fila `index` (visible) reportó su alto real: lo delega al StateManager."""
        self.state_manager.update_line_height(index, height)

    def _on_edit_undo(self, redo: bool):
        """
        Ctrl+Shift+Z/Y desde edición (Inc 4 A2): sale de edición confirmando (el
        commit apila el comando de la línea vía _on_editing) y aplica undo/redo
        global. Diferido desde el input, así que aquí ya es seguro tocar el foco.
        """
        idx = self.state_manager.get_active_index()
        if idx is not None:
            self.state_manager.update_state(idx, editing=False)  # sale + commit
        self._apply_undo(redo)

    def _on_line_edit_commit(self, index: int, old_text: str, new_text: str):
        """
        Una sesión de edición confirmó (Inc 4 A2.1). Si el texto cambió respecto
        del que tenía al entrar a editar, apila un TextModifiedCommand para poder
        deshacer/rehacer la línea completa con un solo Ctrl+Z/Y.

        Se usa `add()` (no `execute()`): el cambio ya ocurrió en vivo por el
        embudo del StateManager mientras se tipeaba. Escape NO llega acá (restaura
        y sale sin pasar por _commit), así que un cancelado no genera comando.

        Durante una op estructural (A2.2) queda suprimido: el cambio de texto de
        la línea afectada ya va dentro del MacroCommand de la op.
        """
        if self._suppress_edit_commit:
            return
        if old_text != new_text:
            self.undo_manager.add(
                TextModifiedCommand(self.state_manager, index, old_text, new_text)
            )

    def _resync_line_labels(self):
        """
        Refresca el label de cada fila desde su estado (Inc 4 A2). Necesario tras
        undo/redo porque `update_line_text` sólo re-renderiza el label cuando
        cambia el TIPO de línea; para cambios de texto del mismo tipo, el refresco
        del label lo hace normalmente la propia fila en vivo, que aquí no ocurre.
        Sólo recorre las filas realizadas (T5 Etapa 3).
        """
        # Sólo filas realizadas: las demás se pintan desde el estado al realizarse
        for line_widget in self._filas.values():
            md_line = line_widget.line_state.md_line
            if md_line is not None:
                line_widget.label.md_text = md_line.md_text

    def _apply_undo(self, redo: bool):
        """
        Aplica undo o redo global, refresca los labels y re-selecciona la línea
        afectada por el comando (A2.x). Único punto para los 3 disparadores
        (Ctrl+Z, Ctrl+Y y Ctrl+Shift desde edición).

        La re-selección deja la activa SIEMPRE válida: si el comando borró la
        línea activa, `get_active_index()` quedaría en None y ↑/↓ saltaría a la
        última (ver _navigate). Al reactivar la línea afectada se evita eso y la
        selección aterriza donde ocurrió el cambio.
        """
        if redo:
            self.undo_manager.redo()
            cmd = (self.undo_manager.undo_stack[-1]
                   if self.undo_manager.undo_stack else None)
        else:
            self.undo_manager.undo()
            cmd = (self.undo_manager.redo_stack[-1]
                   if self.undo_manager.redo_stack else None)
        self._resync_line_labels()
        self._select_only(self._undo_focus_index(cmd, redo))

    def _undo_focus_index(self, cmd, redo: bool):
        """
        Índice de la línea a re-seleccionar tras aplicar `cmd` (undo o redo).
        Deriva del tipo de comando usando sus atributos (no toca el módulo de
        comandos), clampado a [0, total-1]. None si no hay documento/comando.
        """
        total = self.state_manager.get_total_lines()
        if cmd is None or total == 0:
            return None

        def clamp(i):
            return max(0, min(i, total - 1))

        if isinstance(cmd, TextModifiedCommand):
            return clamp(cmd.index)
        if isinstance(cmd, InsertLinesCommand):
            return clamp(cmd.index)
        if isinstance(cmd, RemoveLinesCommand):
            return clamp(min(cmd.indices)) if cmd.indices else None
        if isinstance(cmd, MoveLinesCommand):
            return clamp(cmd.to_index if redo else cmd.from_index)
        if isinstance(cmd, MacroCommand):
            for sub in cmd.commands:
                idx = self._undo_focus_index(sub, redo)
                if idx is not None:
                    return idx
        return None

    def _select_only(self, target):
        """
        Deja una selección simple y coherente en la línea `target` (o ninguna si
        es None). Limpia el verde viejo a nivel widget (robusto ante `_selected_set`
        stale) y reactiva `target`. Se usa tras undo/redo (línea afectada) y tras
        filtrar (reposicionar la activa al primer match).
        """
        target_widget = (self.get_line_widget(target)
                         if target is not None else None)
        for w in self._filas.values():  # sólo filas realizadas (T5 Etapa 3)
            if w is not target_widget:
                w.unselect('fade')
        self._selected_set = set()
        # Con target None nadie re-sincroniza: sin esto los flags `selected`
        # quedaban en True sin verde (Hallazgo 5 de T5).
        self._sync_selected_flags()
        self._selection_anchor = None
        self.active_line_widget = None
        if target is not None:
            self.activate_line(target)
            self._scroll_to_line(target)

    def _apply_block(self, cmd):
        """
        Ejecuta y apila un comando de una acción de bloque (A2.3) y refresca los
        labels. Las acciones de bloque son en visualización (sin edición), así que
        no hace falta suprimir el auto-commit; el resync cubre el refresco de label
        que `update_line_text` no hace cuando el tipo de línea no cambia.
        """
        self.undo_manager.execute(cmd)
        self._resync_line_labels()

    def _apply_text_changes(self, changes):
        """
        Aplica una lista de cambios de texto `[(index, new_text), ...]` como UN
        paso de undo (MacroCommand de TextModifiedCommand), ignorando los que no
        cambian o son None. Para las acciones de bloque de texto (indentar,
        transformar, toggle tarea). Devuelve True si hubo al menos un cambio.
        """
        cmds = []
        for index, new_text in changes:
            md = self.state_manager.get_md_line(index)
            if md is None or new_text is None or md.md_text == new_text:
                continue
            cmds.append(
                TextModifiedCommand(self.state_manager, index, md.md_text, new_text))
        if not cmds:
            return False
        self._apply_block(MacroCommand(cmds))
        return True

    @contextmanager
    def _suppress_commits(self):
        """
        Suprime el auto-commit de texto (A2.2) mientras dura una op estructural.
        Cubre TODO el cuerpo del handler (no sólo el execute): el `edit_line` que
        mueve el foco fuera de la línea truncada también dispararía un commit
        suelto que debe quedar dentro del MacroCommand de la op, no aparte.
        """
        self._suppress_edit_commit = True
        try:
            yield
        finally:
            self._suppress_edit_commit = False

    def _on_line_edit_select(self, direction: int):
        """
        Shift+↑↓ en edición (3e.1): sale de edición a visualización y extiende
        la selección desde la línea activa.
        """
        idx = self.state_manager.get_active_index()
        if idx is not None:
            self.state_manager.update_state(idx, editing=False)  # sale de edición
        self.extend_selection(direction)

    def _on_line_edit_text(self, index: int, text: str):
        """Embudo de mutación de texto en vivo: pasa por el StateManager."""
        self.state_manager.update_line_text(index, text)

    def _on_line_edit_split(self, index: int, cursor_col: int):
        """
        Parte la línea `index` en la columna del cursor (Enter en edición, 3c.1):
        la línea actual conserva el texto anterior al cursor y una línea nueva
        debajo se lleva el posterior; la edición pasa a la nueva (cursor al inicio).
        La línea que se deja confirma al desactivarse.
        """
        md_line = self.state_manager.get_md_line(index)
        if md_line is None:
            return
        text = md_line.md_text
        col = max(0, min(cursor_col, len(text)))
        before, after = text[:col], text[col:]

        # Un solo paso de undo (A2.2): truncar 'index' a 'before' + insertar la
        # nueva línea 'after' debajo. Suprimir el auto-commit: el cambio de texto
        # de 'index' ya va dentro del MacroCommand.
        with self._suppress_commits():
            self.undo_manager.execute(MacroCommand([
                TextModifiedCommand(self.state_manager, index, text, before),
                InsertLinesCommand(self.state_manager, index + 1, [after]),
            ]))
            # Editar la nueva línea con el cursor al inicio
            self.edit_line(index + 1, cursor_col=0)

    def _on_line_edit_insert_above(self, index: int):
        """
        Inserta una línea vacía ARRIBA de `index` y pasa a editarla (Shift+Enter,
        3c.1). La línea actual baja sin cambios; la edición va a la nueva (índice
        `index`) con el cursor al inicio.
        """
        # Un paso de undo (A2.2): insertar una línea vacía en 'index' (la actual
        # baja a index+1). Suprimir el auto-commit por si el reacomodo del foco
        # dispara un commit (la línea actual no cambia de texto).
        with self._suppress_commits():
            self.undo_manager.execute(
                InsertLinesCommand(self.state_manager, index, [''])
            )
            self.edit_line(index, cursor_col=0)

    def _on_line_edit_merge(self, index: int, direction: int):
        """
        Une líneas en edición (Inc 3c.2):
        - direction -1 (Backspace al inicio): une la línea `index` con la de
          arriba; el texto se agrega al final de la anterior, `index` se borra
          y la edición pasa a la anterior con el cursor en el punto de unión.
        - direction +1 (Delete al final): une la de abajo con `index`; el texto
          de la siguiente se agrega al final de la actual, la siguiente se borra
          y la edición sigue en `index` con el cursor en el punto de unión.
        """
        if direction < 0:
            # Backspace: unir con la línea de arriba
            if index <= 0:
                return
            prev = index - 1
            prev_text = self.state_manager.get_md_line(prev).md_text
            cur_text = self.state_manager.get_md_line(index).md_text
            join_col = len(prev_text)
            # Un paso de undo (A2.2): unir prev+cur en 'prev' y borrar 'index'.
            # RemoveLinesCommand captura el texto de 'index' al ejecutar → su undo
            # lo reinserta con cur_text.
            with self._suppress_commits():
                self.undo_manager.execute(MacroCommand([
                    TextModifiedCommand(self.state_manager, prev,
                                        prev_text, prev_text + cur_text),
                    RemoveLinesCommand(self.state_manager, [index]),
                ]))
                # La anterior no estaba en edición → edit_line arranca su editor
                # con el texto ya unido y el cursor en el punto de unión.
                self.edit_line(prev, cursor_col=join_col)
        else:
            # Delete: unir con la línea de abajo
            if index >= self.state_manager.get_total_lines() - 1:
                return
            nxt = index + 1
            cur_text = self.state_manager.get_md_line(index).md_text
            next_text = self.state_manager.get_md_line(nxt).md_text
            join_col = len(cur_text)
            joined = cur_text + next_text
            # Un paso de undo (A2.2): unir cur+next en 'index' y borrar 'nxt'.
            with self._suppress_commits():
                self.undo_manager.execute(MacroCommand([
                    TextModifiedCommand(self.state_manager, index, cur_text, joined),
                    RemoveLinesCommand(self.state_manager, [nxt]),
                ]))
            # La actual sigue en edición: refrescar su editor con el texto unido y
            # reubicar el cursor. Resetear el baseline de la sesión para que, al
            # salir, el auto-commit NO recuente el cambio (ya está en el Macro).
            line_widget = self.get_line_widget(index)
            if line_widget is not None and line_widget.editor is not None:
                line_widget.editor.text = joined
                line_widget.editor.cursor = (join_col, 0)
                line_widget.reset_edit_baseline(joined)

    # ========================================================================
    # CARGA DE DOCUMENTO
    # ========================================================================

    def load_document(self, md_document: MDDocument):
        """
        Cargar documento de Markdown.

        Pasos:
        1. Guardar referencia al documento
        2. Cargar líneas en StateManager
        3. Renderizar viewport inicial

        Args:
            md_document: Instancia de MDDocument con el documento cargado

        Example:
            >>> md_doc = MDDocument()
            >>> md_doc.load_doc('/path', 'file.md')
            >>> editor.load_document(md_doc)
        """
        Logger.info(
            f"MDDocumentEditor: Loading document '{md_document.doc_name}' "
            f"with {md_document.can_lines} lines"
        )

        # Guardar referencia
        self.md_document = md_document

        # Cargar en StateManager
        self.state_manager._load_document(md_document.md_lines)

        # Resetear scroll al top
        self.scroll_y = 1.0

        # Renderizar viewport inicial
        self._refresh_visible_widgets()

        Logger.info("MDDocumentEditor: Document loaded successfully")

    # ========================================================================
    # EVENTOS DE SCROLL
    # ========================================================================

    def _on_scroll(self, instance, value):
        """
        Evento disparado cuando cambia scroll_y.

        Con margen finito registra el ancla de scroll en CADA cambio (antes del
        throttle), salvo que el cambio sea una corrección del propio ancla.
        Throttling del refresco: solo procesa si el cambio es significativo.

        Args:
            instance: self
            value: Nuevo scroll_y (0.0-1.0)
        """
        if self._margen_finito() and not self._corrigiendo_ancla:
            self._registrar_ancla(value)
            self._t5dbg_reset_base = True  # T5DBG

        # Throttling: Ignorar cambios muy pequeños
        if abs(value - self.last_scroll_y) < 0.001:
            return

        self.last_scroll_y = value

        # Actualizar widgets visibles
        self._refresh_visible_widgets()

    def _on_size_changed(self, instance, value):
        """
        Evento disparado cuando cambia el tamaño de la ventana.

        Recalcula widgets visibles porque viewport_height cambió.

        Args:
            instance: self
            value: Nuevo size (width, height)
        """
        Logger.debug(f"MDDocumentEditor: Size changed to {value}")

        # El contenedor mide al menos lo que el viewport, y las filas toman el
        # ancho del contenedor
        self.doc_lines_layout.height = self._alto_contenedor()
        self._ubicar_filas()

        # Con otro alto de viewport el borde superior cae en otra línea
        if self._margen_finito():
            self._registrar_ancla(self.scroll_y)
            self._t5dbg_reset_base = True  # T5DBG

        # Recalcular widgets visibles (viewport_height cambió)
        self._refresh_visible_widgets()

    def _on_geometry_changed(self, state_manager):
        """
        El StateManager recalculó la geometría por completo (aunque el alto total
        no haya cambiado): se reubican las filas, el rango pudo moverse y, con
        margen finito, hay que mantener lo que se ve.

        Al realizar líneas de alto estimado cambia el alto total y el ScrollView
        (que guarda la posición como fracción) mostraría otra zona: se reubica
        `scroll_y` para que el ancla quede donde estaba. No corrige durante un
        salto animado de scroll (la animación persigue a su línea destino).
        """
        self.doc_lines_layout.height = self._alto_contenedor()
        self._ubicar_filas()
        if self._margen_finito() and not self._scroll_animando:
            ancla = self._ancla
            if ancla is not None:
                estado, offset = ancla
                if (0 <= estado.index < state_manager.get_total_lines()
                        and state_manager.get_state(estado.index) is estado
                        and estado.visible):
                    nuevo = scroll_y_for_top(
                        estado.y_position + offset,
                        self.doc_lines_layout.height, self.height)
                    if abs(nuevo - self.scroll_y) > 1e-9:
                        self._corrigiendo_ancla = True
                        try:
                            self.scroll_y = nuevo
                        finally:
                            self._corrigiendo_ancla = False
                        self.last_scroll_y = self.scroll_y
        self._refresh_visible_widgets()

    def _on_line_state_changed(self, state_manager, event):
        """
        Cambió algún estado de línea: sólo 'active' y 'editing' importan al
        reciclado (definen las filas pineadas). NUNCA reaccionar al hover.
        """
        if not event.changed_attributes.isdisjoint(('active', 'editing')):
            self._refresh_visible_widgets()

    # ========================================================================
    # ANCLA DE SCROLL (T5 Etapa 3, ítem F) — sólo con margen finito
    # ========================================================================

    def _registrar_ancla(self, scroll_y):
        """
        Registra el ancla = (LineState de la primera línea visible que cruza el
        borde superior del viewport, offset en px dentro de ella) para `scroll_y`.
        Usa la geometría del StateManager TAL COMO ESTÁ (sin `flush_geometry()`):
        tiene que corresponder a lo que se ve en pantalla ahora. Bisección sobre
        las líneas visibles ordenadas.
        """
        sm = self.state_manager
        estados = sm.get_line_states()
        if not estados:
            self._ancla = None
            return
        if sm.get_visible_lines_count() == len(estados):
            candidatas = range(len(estados))  # sin filtro: todas, ya ordenadas
        else:
            candidatas = sorted(sm.get_visible_indices())
        if not candidatas:
            self._ancla = None
            return
        # El ScrollView convierte scroll_y con el alto de su hijo: el contenedor
        top = top_px_for_scroll(scroll_y, self.doc_lines_layout.height,
                                self.height)
        pos = bisect_right(candidatas, top,
                           key=lambda i: estados[i].y_position)
        estado = estados[candidatas[max(0, pos - 1)]]
        self._ancla = (estado, top - estado.y_position)

    def _fin_scroll_animado(self, *args):
        """
        Terminó el salto animado de `_scroll_to_line` (~0,2 s): se ubica el
        destino exacto con la geometría actual (sin animar) y, con margen
        finito, se re-registra el ancla.
        """
        self._scroll_animando = False
        self._mover_scroll_animado(1.0)
        self._scroll_anim = None
        if self._margen_finito():
            self._registrar_ancla(self.scroll_y)

    # ========================================================================
    # ACTUALIZACIÓN DE VIEWPORT
    # ========================================================================

    def _margen_finito(self) -> bool:
        """False con margen infinito: todas las filas reales, sin reciclado."""
        return not math.isinf(self.viewport_buffer_screens)

    def _refresh_visible_widgets(self):
        """
        FUNCIÓN ÚNICA que pide actualizar las filas realizadas (T5 Etapa 3).

        Sólo AGENDA un refresco coalescido (uno por frame; `_do_refresh`).

        Llamada en:
        - Scroll (con su throttle)
        - Resize de ventana
        - Recálculo de la geometría
        - Eventos estructurales (insert / delete / move de líneas)
        - Cambio de la línea activa o de la edición (pineadas)
        - Carga de documento
        """
        self._t5dbg_programar_check()  # T5DBG
        # Sin límite y todo realizado: no hay nada que reciclar
        if (not self._margen_finito()
                and len(self._filas) == self.state_manager.get_total_lines()):
            return
        self._refresh_trigger()

    def _rango_deseado(self) -> set:
        """Índices de las líneas que deben tener fila: viewport ± margen."""
        if not self._margen_finito():
            # todas, incluidas las filtradas
            return set(range(self.state_manager.get_total_lines()))
        return set(self.state_manager.get_visible_in_viewport(
            self.scroll_y, self.height, self.viewport_buffer_screens))

    def _indices_pineados(self) -> set:
        """Líneas cuya fila nunca se recicla: la activa y toda fila en edición."""
        pineados = set()
        activa = self.state_manager.get_active_index()
        if activa is not None:
            pineados.add(activa)
        for estado in self._filas:
            if estado.editing and not self._es_huerfana(estado):
                pineados.add(estado.index)
        return pineados

    def _liberar_huerfanas(self):
        """Libera las filas cuyo estado ya no está en el StateManager."""
        for estado in [e for e in self._filas if self._es_huerfana(e)]:
            self._soltar_fila(self._filas.pop(estado))
            self._t5dbg_cont['liberadas'] += 1  # T5DBG

    def _do_refresh(self, dt):
        """
        Refresco coalescido: lleva las filas realizadas al rango deseado.

        wanted = viewport ± margen; pinned = activa + filas en edición;
        realized = filas actuales. `plan_recycle` decide qué conservar, reusar
        (rebind), crear o liberar; acá sólo se aplica. Las filas que sobran se
        sacan del contenedor.
        """
        sm = self.state_manager
        total = sm.get_total_lines()
        if total == 0:
            self._llenado_pendiente = False
            return  # sin documento
        # Primero las huérfanas (línea borrada, o documento nuevo en carga)
        self._liberar_huerfanas()
        if not self._margen_finito() and len(self._filas) == total:
            self._llenado_pendiente = False
            return  # sin límite y todo realizado

        wanted = self._rango_deseado()
        pinned = self._indices_pineados()
        realized = {estado.index for estado in self._filas}
        entradas = 0
        if self._margen_finito():
            # Llenado progresivo (ítem 3.13): el viewport y las pineadas entran
            # siempre; las del margen, mientras quede cupo en este frame.
            if self._frame_entradas != Clock.frames:
                self._frame_entradas = Clock.frames
                self._entradas_frame = 0
            nucleo = set(sm.get_visible_in_viewport(self.scroll_y, self.height, 0))
            # Durante un salto animado el ancla no se aplica (la animación
            # persigue a su línea destino): el margen espera a que termine y se
            # llena con el ancla activa. Viewport y pineadas entran igual.
            cupo = (0 if self._scroll_animando
                    else self._CUPO_FILAS_POR_FRAME - self._entradas_frame)
            wanted, diferidas = limitar_entradas(
                realized, wanted, nucleo, pinned, cupo)
            self._llenado_pendiente = bool(diferidas)
            self._t5dbg_cont['diferidas'] += len(diferidas)  # T5DBG
            if diferidas:
                self._llenado_trigger()
        else:
            self._llenado_pendiente = False
        plan = plan_recycle(realized, wanted, pinned)
        crear = set(plan.create)

        # Hueco conocido (ítem 4.3 de T5): una línea en edición sin fila. Se crea
        # la fila (nace sin el editor montado). Con margen infinito no pasa.
        activa = sm.get_active_index()
        if activa is not None and activa not in realized:
            estado_activo = sm.get_state(activa)
            if estado_activo is not None and estado_activo.editing:
                Logger.warning(
                    f"MDDocumentEditor: línea {activa} en edición sin fila "
                    f"(se crea; hueco conocido, T5 ítem 4.3)")
                crear.add(activa)

        for i in plan.release:
            self._apartar_fila(sm.get_state(i))
        for desde, hacia in plan.reuse:
            self._reciclar_fila(sm.get_state(desde), sm.get_state(hacia))
        entradas += len(plan.reuse)
        for i in sorted(crear):
            estado = sm.get_state(i)
            if estado in self._filas:
                continue
            # Primero se intenta con una fila sobrante (rebind, más barato que
            # crear); si no hay o la rechaza, se crea una nueva.
            if self._sobrantes:
                fila = self._sobrantes.pop()
                if fila.rebind(estado):
                    self._filas[estado] = fila
                    if fila.parent is None:  # apartada fuera del contenedor
                        self.doc_lines_layout.add_widget(fila)
                    entradas += 1
                    self._t5dbg_cont['rebind'] += 1  # T5DBG
                    continue
                self._t5dbg_cont['rechazados'] += 1  # T5DBG
                self._soltar_fila(fila)
                self._t5dbg_cont['liberadas'] += 1  # T5DBG
            self._agregar_fila(estado)
            entradas += 1

        self._entradas_frame += entradas
        self._ubicar_filas()
        self.active_line_widget = (self.get_line_widget(activa)
                                   if activa is not None else None)
        # Si el llenado terminó sin liberaciones en este frame, las sobrantes
        # apartadas quedarían sin liberar
        if self._sobrantes and not self._llenado_pendiente:
            self._sobrantes_trigger()
        self._t5dbg_fin_refresh(wanted, pinned)  # T5DBG

    # ---------------------------------------------------------------- filas
    def _apartar_fila(self, estado):
        """
        Saca la fila de `estado` de `_filas` y la guarda como sobrante (T5 ítem
        3.11). NO se llama `release()` ni `remove_widget()`: sigue en el
        contenedor, sin ubicar y con el hover vivo, como cualquier fila del
        margen. Arma la liberación de fin de frame.
        """
        fila = self._filas.pop(estado)
        if self.active_line_widget is fila:
            self.active_line_widget = None
        self._sobrantes.append(fila)
        self._sobrantes_trigger()

    def _liberar_sobrantes(self, dt):
        """
        Libera las filas sobrantes cuando ya no quedan refrescos ni recálculos
        de geometría pendientes en este frame (se re-arma y vuelve si los hay).

        Con llenado progresivo pendiente (ítem 3.13) NO las libera: las saca del
        contenedor sin `release()` (el hover no se puede reactivar después) y
        las manda lejos de toda ventana, para que no se dibujen ni enciendan el
        hover; los refrescos de los frames siguientes las rebindean.

        No se puede esperar al próximo `Clock.tick`: Kivy procesa los
        movimientos del mouse (SDL) ENTRE frames, después del dibujo y antes del
        próximo tick, y el hover de una fila ya liberada (`release()`) no se
        puede reactivar. Por eso se libera al final de las rondas `-1` del mismo
        frame, antes del dibujo. Si el frame agota `Clock.max_iteration`, las
        sobrantes sobreviven al siguiente y se comportan como filas del margen.
        """
        if not self._sobrantes:
            return
        if self._refresh_trigger.is_triggered or self.state_manager.geometry_dirty:
            self._sobrantes_trigger()
            return
        if self._llenado_pendiente:
            for fila in self._sobrantes:
                if fila.parent is not None:
                    fila.pos = (-1e6, -1e6)
                    self.doc_lines_layout.remove_widget(fila)
            return
        sobrantes, self._sobrantes = self._sobrantes, []
        for fila in sobrantes:
            self._soltar_fila(fila)
            self._t5dbg_cont['liberadas'] += 1  # T5DBG

    def _continuar_llenado(self, dt):
        """
        Frame siguiente de un llenado progresivo: pide otro refresco. Si hay un
        salto animado en curso espera (se re-arma frame a frame): sin ancla
        activa, las filas del margen que entran moverían lo que se ve.
        """
        if self._scroll_animando:
            self._llenado_trigger()
            return
        self._refresh_visible_widgets()

    def _reciclar_fila(self, estado_viejo, estado_nuevo):
        """
        Reusa la fila de `estado_viejo` para `estado_nuevo` (rebind): la fila
        sigue en el contenedor, sólo cambia su clave en `_filas`. Si el rebind se
        rechaza (línea en edición), libera la fila y crea una nueva.
        """
        fila = self._filas.pop(estado_viejo)
        if fila.rebind(estado_nuevo):
            self._t5dbg_cont['rebind'] += 1  # T5DBG
            self._filas[estado_nuevo] = fila
        else:
            self._t5dbg_cont['rechazados'] += 1  # T5DBG
            self._soltar_fila(fila)
            self._agregar_fila(estado_nuevo)

    # ========================================================================
    # EVENTOS DE MOUSE / ACTIVACIÓN POR CLICK (Inc 1)
    # ========================================================================

    # Umbral (px) para distinguir un tap de un arrastre-scroll
    _TAP_THRESHOLD = dp(8)

    def on_touch_down(self, touch):
        """
        Registra el inicio del touch para distinguir tap de scroll.

        En edición NO deja que el FocusBehavior del ScrollView robe el foco
        del input (cerraba la edición al clickear dentro del texto): saltea
        FocusBehavior en la cadena y marca el touch como 'ignorado' para que
        el desfoque global de Kivy tampoco actúe. El destino real del click
        lo decide on_touch_up (mover cursor / cambiar de línea en edición).
        """
        if self.collide_point(*touch.pos):
            touch.ud['md_down_pos'] = touch.pos
            if self._is_editing():
                FocusBehavior.ignored_touch.append(touch)
                return ScrollView.on_touch_down(self, touch)
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        """
        Si el touch fue un tap (se movió poco) sobre una línea:
        - línea NO seleccionada → la selecciona (activa);
        - línea YA seleccionada → entra en modo edición.
        Si hubo arrastre, se trata como scroll y no activa nada.
        La rueda del mouse (que Kivy emite como touch) se ignora para no
        seleccionar la línea al scrollear.
        """
        handled = super().on_touch_up(touch)

        # Ignorar la rueda del mouse (scroll), que no debe seleccionar
        if getattr(touch, 'button', None) in ('scrollup', 'scrolldown',
                                              'scrollleft', 'scrollright'):
            return handled

        start = touch.ud.get('md_down_pos')
        if start is not None and self.collide_point(*touch.pos):
            moved = abs(touch.pos[0] - start[0]) + abs(touch.pos[1] - start[1])
            if moved <= self._TAP_THRESHOLD:
                line = self._line_at(touch.pos)
                if line is not None:
                    editing = self._is_editing()
                    if 'shift' in Window.modifiers:
                        # Shift+Click extiende la selección hasta la línea
                        # clickeada (3e.2). Desde edición, sale a visualización.
                        if editing:
                            idx = self.state_manager.get_active_index()
                            if idx is not None:
                                self.state_manager.update_state(idx, editing=False)
                        self.extend_selection_to(line.index)
                    elif 'ctrl' in Window.modifiers:
                        # Ctrl+Click togglea la tarea (3e.7). Desde edición sale
                        # a visualización. En no-tarea, sólo selecciona.
                        if editing:
                            idx = self.state_manager.get_active_index()
                            if idx is not None:
                                self.state_manager.update_state(idx, editing=False)
                        if self._is_task_line(line.index):
                            self.activate_line(line.index)
                            self.toggle_task_line(line.index)
                        else:
                            self.activate_line(line.index)
                    elif line.index == self.state_manager.get_active_index():
                        if not editing:
                            # click en la línea ya seleccionada → editar
                            # (cursor en el punto del click)
                            self.edit_line(line.index, click_pos=touch.pos)
                        # ya en edición: el TextInput recibe el touch y
                        # mueve el cursor solo
                    elif editing:
                        # click en otra línea estando en edición → mantener
                        # el modo: la actual confirma, la nueva entra a editar
                        self.edit_line(line.index, click_pos=touch.pos)
                    else:
                        # click en otra línea → seleccionar (fade)
                        self.activate_line(line.index)
        return handled

    def _line_at(self, window_pos):
        """
        Devuelve el MDDocumentLine bajo la posición (coords de ventana). Sólo
        filas realizadas: las líneas sin fila no son clickeables (T5 Etapa 3).
        """
        for row in self._filas.values():
            if row.collide_point_to_window(*window_pos):
                return row
        return None

    def get_line_widget(self, index: int):
        """
        Devuelve el widget MDDocumentLine de la línea `index`, o None si la línea
        no tiene fila realizada o no existe.

        Punto único de acceso a los widgets de línea (T5 Etapa 3): `_filas` mapea
        cada LineState a su fila. Los llamadores ya toleran None.
        """
        estado = self.state_manager.get_state(index)
        if estado is None:
            return None
        return self._filas.get(estado)

    # ========================================================================
    # SINCRONIZACIÓN CON EVENTOS ESTRUCTURALES DEL STATEMANAGER (Inc 3c)
    # ========================================================================

    def _on_line_added(self, state_manager, event):
        """
        Una línea nueva se insertó en el StateManager: crea su fila y la agrega
        al contenedor y a `_filas`. El StateManager ya reindexó los line_states y
        recalculó la geometría (despachó on_geometry_changed) antes de este
        evento; las filas siguientes ajustan su índice solas
        (MDDocumentLine.index está bindeado a line_state.index).

        Crea SIEMPRE una fila real (T5 Etapa 3): partir una línea hace
        `edit_line(index+1)` en el acto y necesita la fila; el refresco la recorta
        después si queda fuera del rango.
        """
        index = event.index
        self._agregar_fila(event.line_state)
        self._ubicar_filas()
        self._t5dbg_reset_base = True  # T5DBG
        self._refresh_visible_widgets()
        Logger.debug(f"MDDocumentEditor: line widget added at {index}")

    def _on_line_removed(self, state_manager, event):
        """
        Una línea se eliminó del StateManager (que ya recalculó la geometría): su
        fila quedó huérfana. Se liberan las huérfanas (desbindea eventos globales)
        y se pide un refresco.
        """
        index = event.index
        self._liberar_huerfanas()
        self._t5dbg_reset_base = True  # T5DBG
        self._refresh_visible_widgets()
        Logger.debug(f"MDDocumentEditor: line widget removed at {index}")

    def _on_line_moved(self, state_manager, event):
        """
        Una línea se movió: las filas siguen a su LineState solas (el
        StateManager ya recalculó la geometría); se reubican y se pide un
        refresco.
        """
        self._ubicar_filas()
        self._t5dbg_reset_base = True  # T5DBG
        self._refresh_visible_widgets()
        Logger.debug(
            f"MDDocumentEditor: line widget moved {event.old_index} -> {event.index}")

    # ========================================================================
    # ACTIVACIÓN DE LÍNEA
    # ========================================================================

    def activate_line(self, index: int, enter_edit_mode: bool = False, direction='fade'):
        """
        Activar una línea (Inc 1).

        Anima la des-selección de la línea previa y la selección de la nueva.
        Actualiza el estado en el StateManager (fuente de verdad del flag active).

        Args:
            index: Índice de la línea a activar
            enter_edit_mode: Si debe entrar en modo edición (Inc 2)
            direction: Animación de selección: 'fade' (click) o 'up'/'down'
                (navegación con flechas, deslizamiento).
        """
        old_index = self.state_manager.get_active_index()
        if old_index == index and self._selected_set == {index}:
            return  # ya está activa y es la única seleccionada

        # Selección simple: limpiar el verde de TODO el bloque seleccionado
        # anterior (para single es sólo la vieja activa; colapsa una multi-sel).
        for i in self._selected_set:
            if i != index:
                w = self.get_line_widget(i)
                if w is not None:
                    w.unselect(direction)

        # Actualizar estado (fuente de verdad)
        ok = self.state_manager.activate_line(index, enter_edit=enter_edit_mode)
        if not ok:
            return

        # Animar entrada de la nueva línea (si no estaba ya en verde)
        new_widget = self.get_line_widget(index)
        if new_widget is not None and index not in self._selected_set:
            new_widget.select(direction)
        self.active_line_widget = new_widget

        # Selección = {index}; sin ancla de multi-selección
        self._selected_set = {index}
        self._selection_anchor = None
        self._sync_selected_flags()

        # Marca este documento como destino del teclado para que las flechas
        # naveguen (el handler está a nivel Window). Foco fino entre paneles = Inc 4.
        self._kbd_active = True

        Logger.debug(f"MDDocumentEditor: Activated line {index}")

    # ========================================================================
    # SELECCIÓN MÚLTIPLE CONTIGUA (Shift+↑↓ / Shift+Click — Inc 3e)
    # ========================================================================

    def _sync_selected_flags(self):
        """Refleja `_selected_set` en los flags `selected` del StateManager."""
        self.state_manager.clear_selection()
        for i in self._selected_set:
            self.state_manager.select_line(i, multi=True)

    def extend_selection(self, direction: int) -> bool:
        """
        Extiende la selección contigua con Shift+↑↓: mueve el extremo activo a la
        siguiente línea VISIBLE (saltea las ocultas por el filtro, Inc 4 B3). El
        rango contiguo puede incluir ocultas en el medio (quedan colapsadas).
        """
        active = self.state_manager.get_active_index()
        if active is None:
            return False
        new_active = self.state_manager.next_visible_index(active, direction)
        if new_active is None or new_active == active:
            return False  # borde: no hay más líneas visibles en esa dirección
        return self.extend_selection_to(new_active)

    def extend_selection_to(self, target: int) -> bool:
        """
        Extiende la selección contigua hasta `target` (Shift+↑↓ y Shift+Click).
        La primera vez fija el ancla en la línea activa; el bloque queda
        [min(ancla, target) .. max(ancla, target)] y el extremo activo va a target.
        """
        if not (0 <= target < self.state_manager.get_total_lines()):
            return False
        active = self.state_manager.get_active_index()
        if self._selection_anchor is None:
            self._selection_anchor = active if active is not None else target

        lo = min(self._selection_anchor, target)
        hi = max(self._selection_anchor, target)
        new_set = set(range(lo, hi + 1))

        # Diff visual del verde (fade para el bloque)
        for i in self._selected_set - new_set:
            w = self.get_line_widget(i)
            if w is not None:
                w.unselect('fade')
        for i in new_set - self._selected_set:
            w = self.get_line_widget(i)
            if w is not None:
                w.select('fade')
        self._selected_set = new_set

        # Mover el extremo activo (sin rehacer el verde de selección simple)
        self.state_manager.activate_line(target)
        self.active_line_widget = self.get_line_widget(target)
        self._sync_selected_flags()
        self._scroll_to_line(target)
        self._kbd_active = True
        return True

    def clear_multi_selection(self):
        """Escape: colapsa la selección múltiple a la línea activa."""
        active = self.state_manager.get_active_index()
        for i in self._selected_set:
            if i != active:
                w = self.get_line_widget(i)
                if w is not None:
                    w.unselect('fade')
        self._selected_set = {active} if active is not None else set()
        self._selection_anchor = None
        self._sync_selected_flags()

    def edit_line(self, index: int, click_pos=None, cursor_col=None,
                  reset_goal=True, direction='fade'):
        """
        Entrar en modo edición de una línea (Inc 2).

        Se asegura de que la línea esté activa (seleccionada) y luego pone
        editing=True en el LineState; el MDDocumentLine reacciona mostrando
        el editor en overlay.

        Args:
            index: Índice de la línea a editar.
            click_pos: posición (coords de ventana) del click que originó la
                edición; el cursor se ubica ahí (prioridad).
            cursor_col: columna destino del cursor (saltos de línea en edición).
            reset_goal: si True (edición nueva por click/F2/Enter), olvida la
                columna objetivo; los saltos ↑/↓ la manejan con reset_goal=False.
            Ambos hints None → cursor al final.
        """
        if reset_goal:
            self._edit_goal_col = None
            self._edit_last_placed = None
        line_widget = self.get_line_widget(index)
        if line_widget is not None:
            line_widget.set_edit_cursor_hint(click_pos, cursor_col)
        self.activate_line(index, direction=direction)  # fade (click) o slide (nav)
        self.state_manager.update_state(index, editing=True)
        Logger.debug(f"MDDocumentEditor: Editing line {index}")

    def _on_line_edit_nav(self, from_index: int, delta: int, cursor_col) -> bool:
        """
        Mueve la edición `delta` líneas desde `from_index` (callback de
        MDDocumentLine en edición). La línea que se deja confirma sus cambios
        (al desactivarse, editing=False → commit). Devuelve True si se movió.

        Args:
            cursor_col: columna destino — int (columna actual del cursor, para
                ↑/↓ con columna objetivo), 'end' (final de la línea destino,
                para ← en el borde) o 'start' (inicio, para → en el borde).
        """
        target = from_index + delta
        total = self.state_manager.get_total_lines()
        if not (0 <= target < total):
            return False  # borde del documento: no hace nada

        md_line = self.state_manager.get_md_line(target)
        tlen = len(md_line.md_text) if md_line is not None else 0

        if cursor_col == 'end':
            # ← en el borde: movimiento horizontal → reubica la columna objetivo
            col = tlen
            self._edit_goal_col = col
        elif cursor_col == 'start':
            # → en el borde: ídem
            col = 0
            self._edit_goal_col = col
        else:
            # ↑/↓: columna objetivo. Si el cursor actual difiere de donde lo
            # dejamos, el usuario se movió horizontal → reubica el objetivo;
            # si coincide, se mantiene (las líneas cortas no lo pisan).
            current = int(cursor_col)
            if self._edit_goal_col is None or current != self._edit_last_placed:
                self._edit_goal_col = current
            col = min(self._edit_goal_col, tlen)

        self._edit_last_placed = col
        # Slide direccional del gráfico de selección, como en modo selección
        direction = 'down' if delta > 0 else 'up'
        self.edit_line(target, cursor_col=col, reset_goal=False,
                       direction=direction)
        self._scroll_to_line(target)
        return True

    # ========================================================================
    # MOVER LÍNEA (Alt+↑↓, Inc 3c.3)
    # ========================================================================

    def _move_line(self, index, delta: int) -> bool:
        """
        Mueve la línea `index` `delta` posiciones (± clampado a los bordes).
        La línea movida conserva su estado (active/editing viajan con el
        LineState). Devuelve True si se movió.
        """
        if index is None:
            return False
        if self._is_filtered():
            return False  # con filtro activo mover se deshabilita (Inc 4 B3)
        target = index + delta
        total = self.state_manager.get_total_lines()
        if not (0 <= target < total):
            return False  # borde del documento: no hace nada
        self.state_manager.move_line(index, target)  # reordena filas (on_line_moved)
        self._scroll_to_line(target)
        return True

    def move_selection(self, direction: int) -> bool:
        """
        Mueve el bloque seleccionado (1..n líneas contiguas) una posición
        (modo selección, Alt+↑↓, 3c.3/3e.3). Técnica: mover la línea del borde
        opuesto al otro lado del bloque (subir = la de arriba va abajo del
        bloque). La selección y el ancla se corren con el bloque.
        """
        if not self._selected_set:
            return False
        if self._is_filtered():
            return False  # con filtro activo mover el bloque se deshabilita (B3)
        lo = min(self._selected_set)
        hi = max(self._selected_set)
        total = self.state_manager.get_total_lines()
        if direction < 0:
            if lo == 0:
                return False
            # borde sup → debajo del bloque (un paso de undo: MoveLinesCommand)
            self._apply_block(MoveLinesCommand(self.state_manager, lo - 1, hi))
            shift = -1
        else:
            if hi == total - 1:
                return False
            # borde inf → arriba del bloque
            self._apply_block(MoveLinesCommand(self.state_manager, hi + 1, lo))
            shift = 1

        # Corrimiento lógico del bloque (el verde acompaña a los widgets solos)
        self._selected_set = {i + shift for i in self._selected_set}
        if self._selection_anchor is not None:
            self._selection_anchor += shift
        active = self.state_manager.get_active_index()  # move_line ya lo repuso
        self.active_line_widget = self.get_line_widget(active)
        self._sync_selected_flags()
        self._scroll_to_line(active)
        return True

    def delete_selection(self) -> bool:
        """
        Borra las líneas del bloque seleccionado (Delete, 3e.3). Tras borrar,
        selecciona la línea que queda en la posición del borde superior.
        """
        if not self._selected_set:
            return False
        lo = min(self._selected_set)
        # Un paso de undo: borrar todo el bloque (RemoveLinesCommand ordena los
        # índices y captura el contenido para poder reinsertarlo).
        self._apply_block(
            RemoveLinesCommand(self.state_manager, sorted(self._selected_set)))
        self._selected_set = set()
        self._selection_anchor = None
        total = self.state_manager.get_total_lines()
        if total > 0:
            self.activate_line(min(lo, total - 1))
        else:
            self.active_line_widget = None
        return True

    # ------------------------------------------------------ portapapeles (3e.4)
    def _select_block(self, lo: int, hi: int):
        """Fija el bloque seleccionado [lo..hi] (verde), ancla en lo y activa hi."""
        new_set = set(range(lo, hi + 1))
        for i in self._selected_set - new_set:
            w = self.get_line_widget(i)
            if w is not None:
                w.unselect('fade')
        for i in new_set - self._selected_set:
            w = self.get_line_widget(i)
            if w is not None:
                w.select('fade')
        self._selected_set = new_set
        self._selection_anchor = lo
        self.state_manager.activate_line(hi)
        self.active_line_widget = self.get_line_widget(hi)
        self._sync_selected_flags()
        self._scroll_to_line(hi)
        self._kbd_active = True

    def _selection_texts(self):
        """md_text de las líneas seleccionadas, en orden."""
        return [self.state_manager.get_md_line(i).md_text
                for i in sorted(self._selected_set)]

    def copy_selection(self) -> bool:
        """
        Ctrl+C: copia el bloque. Guarda un clipboard interno estructurado
        (una entrada por línea, preserva md_text multilínea a futuro) y también
        el clipboard del sistema (unido por \\n) para interoperar con otras apps.
        """
        if not self._selected_set:
            return False
        from kivy.core.clipboard import Clipboard
        self._clipboard_lines = self._selection_texts()
        self._clipboard_sig = '\n'.join(self._clipboard_lines)
        Clipboard.copy(self._clipboard_sig)
        return True

    def cut_selection(self) -> bool:
        """Ctrl+X: copia el bloque y lo borra."""
        if not self._selected_set:
            return False
        self.copy_selection()
        self.delete_selection()
        return True

    def paste_clipboard(self) -> bool:
        """
        Ctrl+V: pega las líneas del portapapeles. Usa el clipboard interno
        (estructura exacta) si el del sistema no cambió; si vino de otra app,
        parsea su texto por líneas. Con **una** línea seleccionada inserta
        debajo de la activa; con **varias** reemplaza el bloque. Selecciona lo
        pegado.
        """
        from kivy.core.clipboard import Clipboard
        system_text = Clipboard.paste()
        if (self._clipboard_lines is not None
                and system_text == self._clipboard_sig):
            lines = list(self._clipboard_lines)   # estructura interna exacta
        else:
            if not system_text:
                return False
            lines = system_text.splitlines()       # texto externo
        if not lines:
            return False

        if len(self._selected_set) > 1:
            # Reemplazar el bloque: borrar y pegar en su posición, en UN paso de
            # undo (Macro: primero borra el bloque, luego inserta lo pegado en lo).
            lo = min(self._selected_set)
            insert_at = lo
            self._apply_block(MacroCommand([
                RemoveLinesCommand(self.state_manager, sorted(self._selected_set)),
                InsertLinesCommand(self.state_manager, lo, lines),
            ]))
            # Las líneas borradas ya no existen: limpiar el set (sus índices
            # apuntarían a otras líneas y _select_block des-seleccionaría mal).
            self._selected_set = set()
        else:
            # Insertar debajo de la línea activa (o al final si no hay activa)
            active = self.state_manager.get_active_index()
            insert_at = (active + 1) if active is not None \
                else self.state_manager.get_total_lines()
            self._apply_block(
                InsertLinesCommand(self.state_manager, insert_at, lines))

        self._select_block(insert_at, insert_at + len(lines) - 1)
        return True

    # Unidad de sangría para indentar/desindentar el bloque (3e.6)
    _INDENT_UNIT = '  '

    def indent_selection(self, delta: int) -> bool:
        """
        Tab/Shift+Tab: indenta (delta>0) o desindenta (delta<0) cada línea del
        bloque seleccionado. El texto cambia vía update_line_text (mantiene el
        tipo) y se refresca el label; la selección no se mueve.
        """
        if not self._selected_set:
            return False
        unit = self._INDENT_UNIT
        changes = []
        for i in sorted(self._selected_set):
            md = self.state_manager.get_md_line(i)
            if md is None:
                continue
            text = md.md_text
            new_text = (unit + text) if delta > 0 else self._outdent(text, len(unit))
            changes.append((i, new_text))
        self._apply_text_changes(changes)  # un paso de undo
        return True

    @staticmethod
    def _outdent(text: str, n: int) -> str:
        """Quita hasta `n` espacios iniciales (o un tab) del texto."""
        if text.startswith('\t'):
            return text[1:]
        count = 0
        while count < n and count < len(text) and text[count] == ' ':
            count += 1
        return text[count:]

    # ------------------------------------------------------ tareas (3e.7)
    # Tarea: '[ ] ...' o '- [ ] ...' (el guión inicial es opcional en el proyecto)
    _TASK_LINE_RE = re.compile(r'^\s*(-\s*)?\[[ xX]\]')
    _BOX_RE = re.compile(r'\[[ xX]\]')                  # el checkbox

    def _is_task_line(self, index: int) -> bool:
        md = self.state_manager.get_md_line(index)
        return md is not None and bool(self._TASK_LINE_RE.match(md.md_text))

    def _is_task_checked(self, index: int) -> bool:
        md = self.state_manager.get_md_line(index)
        m = self._BOX_RE.search(md.md_text) if md is not None else None
        return bool(m) and md.md_text[m.start() + 1] in 'xX'

    def _task_checked_text(self, index: int, checked: bool):
        """
        Texto de la línea `index` con su checkbox puesto en `checked`
        (`[x]`/`[ ]`), o None si la línea no tiene checkbox. No muta (solo computa).
        """
        md = self.state_manager.get_md_line(index)
        if md is None:
            return None
        m = self._BOX_RE.search(md.md_text)
        if not m:
            return None
        box = '[x]' if checked else '[ ]'
        return md.md_text[:m.start()] + box + md.md_text[m.end():]

    def toggle_task_line(self, index: int) -> bool:
        """Togglea el checkbox de una línea de tarea (Ctrl+Click). Un paso de undo."""
        if not self._is_task_line(index):
            return False
        new_text = self._task_checked_text(index, not self._is_task_checked(index))
        self._apply_text_changes([(index, new_text)])
        return True

    def toggle_task_block(self) -> bool:
        """
        Ctrl+Espacio en visualización: togglea las tareas del bloque (un paso de
        undo). Si todas están marcadas → las desmarca; si hay alguna sin marcar →
        marca todas.
        """
        tasks = [i for i in sorted(self._selected_set) if self._is_task_line(i)]
        if not tasks:
            return False
        check = not all(self._is_task_checked(i) for i in tasks)
        self._apply_text_changes(
            [(i, self._task_checked_text(i, check)) for i in tasks])
        return True

    # -------------------------------------- transformar a tarea/lista (3e.8)
    _MARKER_RE = re.compile(r'(-\s*)?\[[ xX]\]\s?|-\s+')  # marcador tarea o lista

    def _is_list_line(self, index: int) -> bool:
        """Lista simple (`- texto`), no tarea."""
        md = self.state_manager.get_md_line(index)
        if md is None:
            return False
        return (md.md_text.lstrip(' \t').startswith('- ')
                and not self._is_task_line(index))

    @staticmethod
    def _split_marker(text: str):
        """Devuelve (sangría, contenido) quitando el marcador de tarea/lista."""
        stripped = text.lstrip(' \t')
        indent = text[:len(text) - len(stripped)]
        m = MDDocumentEditor._MARKER_RE.match(stripped)
        if m:
            return indent, stripped[m.end():]
        return indent, stripped

    def transform_selection(self, target: str) -> bool:
        """
        Ctrl+T ('task') / Ctrl+L ('list'): transforma el bloque en los 2 sentidos.
        Si **todas** las líneas ya son del tipo destino → las vuelve texto simple;
        si no → convierte todas al tipo (preservando sangría). Prefijo estándar:
        tarea `- [ ] `, lista `- `.
        """
        if not self._selected_set:
            return False
        lines = sorted(self._selected_set)
        is_type = self._is_task_line if target == 'task' else self._is_list_line
        make_plain = all(is_type(i) for i in lines)
        prefix = '- [ ] ' if target == 'task' else '- '
        changes = []
        for i in lines:
            md = self.state_manager.get_md_line(i)
            if md is None:
                continue
            indent, content = self._split_marker(md.md_text)
            new_text = indent + ('' if make_plain else prefix) + content
            changes.append((i, new_text))
        self._apply_text_changes(changes)  # un paso de undo
        return True

    def duplicate_selection(self) -> bool:
        """Ctrl+D: duplica el bloque debajo de sí mismo y selecciona la copia."""
        if not self._selected_set:
            return False
        hi = max(self._selected_set)
        texts = self._selection_texts()
        insert_at = hi + 1
        self._apply_block(
            InsertLinesCommand(self.state_manager, insert_at, texts))
        self._select_block(insert_at, insert_at + len(texts) - 1)
        return True

    def _on_line_edit_move_line(self, index: int, delta: int):
        """
        Mueve la línea en edición (Alt+↑↓ con el input enfocado). Tras reordenar,
        re-enfoca el editor de la línea movida: el remove/add del widget en el
        layout le quita el foco (texto y cursor se conservan).
        """
        if not self._move_line(index, delta):
            return
        target = index + delta
        line_widget = self.get_line_widget(target)
        if line_widget is not None and line_widget.editor is not None:
            line_widget.editor.focus = True

    # ========================================================================
    # NAVEGACIÓN POR TÍTULOS (Ctrl+↑↓, etc. — Inc 3d)
    # ========================================================================

    def _go_to_title(self, direction: int, kind: str = 'any',
                     cursor_col=None) -> bool:
        """
        Mueve la selección al título anterior/siguiente. `direction` ±1.
        `kind`: 'any' (cualquier nivel), 'same' (mismo nivel que el título de
        referencia), 'parent' (nivel superior en la jerarquía).

        Conserva el modo: si `cursor_col` viene (veníamos de edición) edita el
        título destino manteniendo la columna del cursor (clampada a su largo);
        si es None (selección) lo selecciona. Devuelve True si se movió.
        """
        active = self.state_manager.get_active_index()
        if kind == 'any':
            predicate = None
        else:
            ref = self.state_manager.get_reference_title_level(active)
            if kind == 'same':
                predicate = lambda lvl: lvl == ref
            else:  # 'parent': primer título de nivel menor (más arriba en jerarquía)
                predicate = lambda lvl: 0 < lvl < ref
        target = self.state_manager.find_title_index(
            active, direction, predicate, visible_only=True)
        if target is None:
            return False
        slide = 'down' if direction > 0 else 'up'
        if cursor_col is not None:
            # Conservar edición y columna del cursor (clampada en _place_cursor)
            self.edit_line(target, cursor_col=cursor_col, direction=slide)
        else:
            self.activate_line(target, direction=slide)
        self._scroll_to_line(target)
        return True

    def _on_line_edit_title_nav(self, direction: int, kind: str, cursor_col: int):
        """Navegación por títulos desde edición: edita el título manteniendo la columna."""
        self._go_to_title(direction, kind, cursor_col=cursor_col)

    def deactivate_current_line(self):
        """Desactivar la línea activa actual (delegado al StateManager)."""
        active_index = self.state_manager.get_active_index()
        if active_index is not None:
            self.state_manager.deactivate_line(active_index)
            self.active_line_widget = None
            Logger.debug(f"MDDocumentEditor: Deactivated line {active_index}")

    # ========================================================================
    # FILTRO (Inc 4 Parte B) — operación de VISTA, no del documento (sin undo)
    # ========================================================================

    def apply_filter(self, filter_text, include_parents=False):
        """
        Muestra sólo las líneas cuyo texto **contiene** `filter_text`
        (case-insensitive); el resto se colapsa (la fila reacciona a `visible`).

        Es una operación de vista: NO toca el documento ni la cadena de undo.
        Con `include_parents` se muestran además los títulos ancestros de cada
        match (contexto). Si la línea activa queda filtrada, se reposiciona al
        primer match visible. (El salto de navegación va en B3.)
        """
        needle = (filter_text or '').strip().lower()
        if not needle:
            self.clear_filter()
            return
        total = self.state_manager.get_total_lines()
        matches = set()
        for i in range(total):
            md = self.state_manager.get_md_line(i)
            if md is not None and needle in md.md_text.lower():
                matches.add(i)
        visible = set(matches)
        if include_parents:
            for i in matches:
                visible |= self._ancestor_titles(i)
        for i in range(total):
            self.state_manager.set_visibility(i, i in visible)
        self._reposition_active_after_filter(visible)
        # La lista filtrada arranca arriba (al colapsar filas el contenido se
        # achica y el scroll quedaría en la base).
        self._scroll_top_after_filter()
        Logger.info(
            f"MDDocumentEditor: Filtro aplicado ('{needle}', "
            f"{len(matches)} matches, padres={include_parents})")

    def _scroll_top_after_filter(self):
        """
        Lleva el scroll al tope tras filtrar, para resultados MÁS ALTOS que el
        viewport (los más cortos ya quedan arriba por el espaciador inferior).
        Diferido un frame para correr tras el reflow del layout.
        """
        Clock.schedule_once(lambda dt: setattr(self, 'scroll_y', 1.0), 0)

    def clear_filter(self):
        """Quita el filtro: todas las líneas vuelven a ser visibles."""
        for i in range(self.state_manager.get_total_lines()):
            self.state_manager.set_visibility(i, True)
        Logger.info("MDDocumentEditor: Filtro quitado")

    def _is_filtered(self) -> bool:
        """True si hay un filtro activo (alguna línea oculta)."""
        return (self.state_manager.get_visible_lines_count()
                < self.state_manager.get_total_lines())

    def _ancestor_titles(self, index):
        """
        Índices de los títulos **ancestros** de la línea `index` (la cadena de
        títulos contenedores de nivel decreciente hacia arriba). Si `index` es un
        título, sólo sus ancestros (no él ni sus hermanos de igual nivel).
        """
        ancestors = set()
        st = self.state_manager.get_state(index)
        if st is not None and st.is_title():
            level = st.get_title_level()  # buscar títulos de nivel MENOR arriba
        else:
            level = None                  # primer título contenedor (cualquier nivel)
        ref = index
        while True:
            pred = None if level is None else (lambda lvl, L=level: lvl < L)
            t = self.state_manager.find_title_index(ref, -1, pred)
            if t is None:
                break
            ancestors.add(t)
            level = self.state_manager.get_state(t).get_title_level()
            ref = t
        return ancestors

    def _reposition_active_after_filter(self, visible):
        """
        Si la línea activa quedó filtrada (oculta), mueve la selección al primer
        match visible (o a ninguna si no hay matches). Si sigue visible, no toca.
        """
        active = self.state_manager.get_active_index()
        if active is not None and active in visible:
            return
        self._select_only(min(visible) if visible else None)

    # ========================================================================
    # BÚSQUEDA (Inc 6 S3) — resaltado de coincidencias
    # ========================================================================

    # Color del resaltado de búsqueda (naranja-rojizo, fijo independiente del
    # tema — mismo criterio que _FOCUS_RGBA: visible en temas claros y oscuros).
    _SEARCH_HL_COLOR = '#FF5722'

    # Tags de markup Kivy ([tag] o [tag=valor]): no se tocan al resaltar, sólo
    # los segmentos de texto plano entre ellos (para no romper el markup que ya
    # dejó el traductor markdown→Kivy, p. ej. [b]/[i]/[ref=...]).
    _MARKUP_TAG_RE = re.compile(r'(\[[^\]]*\])')

    def _highlight_matches(self, markup_text, needle, case_sensitive=False):
        """
        Envuelve las coincidencias de `needle` en `markup_text` (ya traducido a
        markup de Kivy) con [color][b][u]...[/u][/b][/color], sin tocar el
        contenido de los tags `[...]` existentes. Substring, no palabra completa
        (mismo criterio que el Filtro). Devuelve el texto sin cambios si `needle`
        es vacío o no hay coincidencias.
        """
        if not needle:
            return markup_text
        flags = 0 if case_sensitive else re.IGNORECASE
        needle_re = re.compile(re.escape(needle), flags)

        def _wrap(m):
            return (f'[color={self._SEARCH_HL_COLOR}][b][u]'
                    f'{m.group(0)}[/u][/b][/color]')

        parts = self._MARKUP_TAG_RE.split(markup_text)
        for i in range(0, len(parts), 2):  # pares = texto plano; impares = tags
            parts[i] = needle_re.sub(_wrap, parts[i])
        return ''.join(parts)

    def _refresh_line_label(self, index, needle=None, case_sensitive=False):
        """
        Refresca el label de la línea `index`: lo devuelve al texto traducido
        "limpio" (`label.update()`, desde `label.md_text`) y, si hay `needle`, le
        aplica el resaltado. Único punto que toca `label.text` por búsqueda, así
        no hace falta "desenvolver" nada para limpiar (sólo recomputar desde cero).

        Guard `hasattr(w.label, 'text')`: los separadores (`MDSeparatorLabel`) son
        un `Widget` sin `.text` (no son `Label`) — sin este guard, una búsqueda que
        matchee un separador reventaría al leer `w.label.text`.
        """
        w = self.get_line_widget(index)
        if w is None or w.label is None or not hasattr(w.label, 'text'):
            return
        w.label.update()
        if needle:
            w.label.text = self._highlight_matches(w.label.text, needle, case_sensitive)

    def apply_search_highlight(self, needle, case_sensitive=False):
        """
        Resalta (color+negrita+subrayado) las líneas que contienen `needle`
        (substring; case-insensitive salvo `case_sensitive=True`). Actualiza
        `LineState.matched_search` (groundwork del StateManager, Inc 6) y el label
        de cada fila. NO selecciona ni scrollea (eso es Inc 6 S4). `needle` vacío
        limpia el resaltado. Devuelve la cantidad de líneas con coincidencia.

        Es una operación de VISTA (como el Filtro): no toca el documento ni pasa
        por deshacer/rehacer.
        """
        self._search_needle = needle or None
        self._search_case = case_sensitive
        total = self.state_manager.get_total_lines()
        cmp_needle = needle if case_sensitive else (needle or '').lower()
        count = 0
        for i in range(total):
            md = self.state_manager.get_md_line(i)
            text = md.md_text if md is not None else ''
            haystack = text if case_sensitive else text.lower()
            matched = bool(cmp_needle) and cmp_needle in haystack
            self.state_manager.set_search_match(i, matched)
            self._refresh_line_label(i, needle if matched else None, case_sensitive)
            if matched:
                count += 1
        return count

    def clear_search_highlight(self):
        """Quita el resaltado de búsqueda: todas las líneas vuelven a su label limpio."""
        self._search_needle = None
        for i in range(self.state_manager.get_total_lines()):
            self.state_manager.set_search_match(i, False)
            self._refresh_line_label(i)

    def search(self, text, case_sensitive=False, direction=1):
        """
        Punto de entrada único de búsqueda (Inc 6 S3+S4): (re)calcula el
        resaltado con el texto actual y navega a la próxima/anterior coincidencia
        según el MODO — `direction` +1 (Ctrl+B) / -1 (Ctrl+Shift+B):

        - **Visualización**: selecciona (activa + scrollea) la próxima/anterior
          línea con coincidencia (wrap-around).
        - **Edición**: mueve el CURSOR a la próxima/anterior coincidencia. Busca
          primero en lo que queda de la línea actual; si no hay, salta a la
          próxima/anterior línea con coincidencia con el cursor al INICIO de la
          coincidencia encontrada.

        Devuelve True si navegó a algún lado.
        """
        self.apply_search_highlight(text, case_sensitive)
        if not text:
            return False
        if not self.state_manager.get_search_matches():
            Logger.warning(f"MDDocumentEditor: Búsqueda sin coincidencias: '{text}'")
            return False
        if self._is_editing():
            return self._search_move_cursor(direction, text, case_sensitive)
        return self._search_select_next_line(direction)

    def _search_select_next_line(self, direction):
        """Visualización: selecciona (activa + scrollea) la próxima/anterior línea con match."""
        active = self.state_manager.get_active_index()
        target = self.state_manager.next_search_match_index(active, direction)
        if target is None:
            return False
        self.activate_line(target, direction='down' if direction > 0 else 'up')
        self._scroll_to_line(target)
        return True

    @staticmethod
    def _find_in_text(text, needle, case_sensitive, direction, start=None, end=None):
        """
        Busca `needle` (substring) en `text` según `direction`: +1 = primera
        ocurrencia desde `start` (o el principio); -1 = última ocurrencia antes de
        `end` (o el final). Devuelve la columna de inicio del match, o -1.
        """
        haystack = text if case_sensitive else text.lower()
        cmp_needle = needle if case_sensitive else needle.lower()
        if direction > 0:
            return haystack.find(cmp_needle, start or 0)
        return haystack.rfind(cmp_needle, 0, end if end is not None else len(haystack))

    def _search_move_cursor(self, direction, needle, case_sensitive):
        """
        Edición: mueve el cursor a la próxima/anterior coincidencia. Primero busca
        en lo que queda de la línea actual (después/antes del cursor, sin
        re-matchear la posición actual); si no hay, salta a la próxima/anterior
        línea con coincidencia (`next_search_match_index`, con wrap) y entra en
        edición con el cursor al inicio de la coincidencia encontrada allí.
        """
        active = self.state_manager.get_active_index()
        if active is None:
            return False
        line_widget = self.get_line_widget(active)
        cursor_col = (line_widget.editor.cursor_col
                     if (line_widget is not None and line_widget.editor is not None)
                     else 0)
        md = self.state_manager.get_md_line(active)
        text = md.md_text if md is not None else ''

        if direction > 0:
            idx = self._find_in_text(text, needle, case_sensitive, 1, start=cursor_col + 1)
        else:
            idx = self._find_in_text(text, needle, case_sensitive, -1, end=cursor_col)

        if idx != -1:
            # Coincidencia en lo que queda de la línea actual: sólo mover el cursor
            if line_widget is not None and line_widget.editor is not None:
                line_widget.editor.cursor = (idx, 0)
            return True

        # Nada más en esta línea: saltar a la próxima/anterior línea con coincidencia
        target = self.state_manager.next_search_match_index(active, direction)
        if target is None:
            return False
        target_md = self.state_manager.get_md_line(target)
        target_text = target_md.md_text if target_md is not None else ''
        col = max(self._find_in_text(target_text, needle, case_sensitive, direction), 0)

        if target == active:
            # Única línea con coincidencia: reposiciona el cursor en la misma
            # (no re-entra en edición; edit_line con el mismo índice no garantiza
            # recolocar el cursor si ya estaba en edición).
            if line_widget is not None and line_widget.editor is not None:
                line_widget.editor.cursor = (col, 0)
        else:
            self.edit_line(target, cursor_col=col)
        return True

    # ========================================================================
    # EVENTOS DE TECLADO (Etapa II)
    # ========================================================================

    # Key codes de Kivy para navegación
    _K_UP, _K_DOWN = 273, 274
    _K_PAGEUP, _K_PAGEDOWN = 280, 281
    _K_HOME, _K_END = 278, 279
    _K_ENTER, _K_NUMPAD_ENTER = 13, 271
    _K_F2 = 283
    _K_ESCAPE = 27
    _K_DELETE = 127
    _K_C, _K_X, _K_V = 99, 120, 118  # copiar / cortar / pegar (con Ctrl)
    _K_D = 100                        # duplicar (con Ctrl)
    _K_TAB = 9                        # indentar / desindentar (Shift)
    _K_SPACE = 32                     # toggle tarea (con Ctrl)
    _K_T, _K_L = 116, 108             # transformar a tarea / lista (con Ctrl)
    _K_Z, _K_Y = 122, 121             # deshacer / rehacer (con Ctrl)

    def keyboard_on_key_down(self, window, keycode, text, modifiers):
        """
        El editor tiene foco de Kivy: Tab lo maneja el handler a nivel Window
        (`_on_window_key_down`), que funciona con o sin foco (p. ej. tras salir de
        edición con Escape). Se consume Tab acá para que `FocusBehavior` NO mueva
        el foco además (evita el doble efecto). El resto va al comportamiento base.
        """
        if keycode[0] == self._K_TAB:
            return True
        return super().keyboard_on_key_down(window, keycode, text, modifiers)

    def _is_editing(self) -> bool:
        """True si la línea activa está en modo edición."""
        idx = self.state_manager.get_active_index()
        if idx is None:
            return False
        state = self.state_manager.get_state(idx)
        return bool(state and state.editing)

    def _on_window_key_down(self, window, key, scancode, codepoint, modifiers):
        """
        Navegación por teclado a nivel Window (Inc 3a).

        No depende de que el widget tenga el foco de Kivy (por eso sobrevive a
        salir de edición con Escape/Enter). Sólo responde si el documento está
        en uso (`_kbd_active`) y NO se está editando (en edición las teclas van
        al MDLineTextInput).

        Args:
            key: código entero de la tecla.
            modifiers: lista de modificadores ('ctrl', 'shift', 'alt').

        Returns:
            bool: True si se manejó el evento.
        """
        if not self._kbd_active or self._is_editing():
            return False
        mods = modifiers or []

        # Ctrl+Z / Ctrl+Y: deshacer / rehacer (Inc 4 A2). Sólo fuera de edición
        # (el gateo `_is_editing()` de arriba ya lo asegura; en edición Z/Y van al
        # TextInput nativo). Tras deshacer/rehacer se re-sincronizan los labels.
        if key == self._K_Z and 'ctrl' in mods:
            self._apply_undo(redo=False)
            return True
        elif key == self._K_Y and 'ctrl' in mods:
            self._apply_undo(redo=True)
            return True

        if key == self._K_UP:
            if 'ctrl' in mods:  # Ctrl+↑ título (3d): +Shift mismo nivel
                return self._go_to_title(-1, 'same' if 'shift' in mods else 'any')
            if 'alt' in mods:            # Alt+Shift+↑ título padre (3d.3) / Alt+↑ mover (3c.3/3e.3)
                if 'shift' in mods:
                    return self._go_to_title(-1, 'parent')
                return self.move_selection(-1)
            if 'shift' in mods:          # Shift+↑ extiende la selección (3e.1)
                return self.extend_selection(-1)
            return self._navigate(-1)
        elif key == self._K_DOWN:
            if 'ctrl' in mods:  # Ctrl+↓ título (3d): +Shift mismo nivel
                return self._go_to_title(1, 'same' if 'shift' in mods else 'any')
            if 'alt' in mods:            # Alt+Shift+↓ título padre (3d.3) / Alt+↓ mover (3c.3/3e.3)
                if 'shift' in mods:
                    return self._go_to_title(1, 'parent')
                return self.move_selection(1)
            if 'shift' in mods:          # Shift+↓ extiende la selección (3e.1)
                return self.extend_selection(1)
            return self._navigate(1)
        elif key == self._K_PAGEUP:
            return self._navigate(-self._page_size())
        elif key == self._K_PAGEDOWN:
            return self._navigate(self._page_size())
        elif key == self._K_HOME and 'ctrl' in mods:
            self._go_to_line(0, 'up')
            return True
        elif key == self._K_END and 'ctrl' in mods:
            self._go_to_line(self.state_manager.get_total_lines() - 1, 'down')
            return True
        elif key in (self._K_ENTER, self._K_NUMPAD_ENTER, self._K_F2):
            # Enter o F2 sobre la línea activa → entrar en edición (Inc 3b).
            # F2 para salir de edición (toggle) y las flechas en edición son 3b.2.
            return self._edit_active_line()
        elif key == self._K_ESCAPE and len(self._selected_set) > 1:
            # Escape colapsa la selección múltiple a la línea activa (3e.1)
            self.clear_multi_selection()
            return True
        elif key == self._K_DELETE and self._selected_set:
            # Delete borra el bloque seleccionado (3e.3)
            return self.delete_selection()
        elif key == self._K_C and 'ctrl' in mods and self._selected_set:
            return self.copy_selection()          # Ctrl+C (3e.4)
        elif key == self._K_X and 'ctrl' in mods and self._selected_set:
            return self.cut_selection()           # Ctrl+X (3e.4)
        elif key == self._K_V and 'ctrl' in mods:
            return self.paste_clipboard()         # Ctrl+V (3e.4)
        elif key == self._K_D and 'ctrl' in mods and self._selected_set:
            return self.duplicate_selection()     # Ctrl+D (3e.5)
        elif key == self._K_TAB and 'ctrl' not in mods:
            # Ctrl+Tab NO es del editor: lo maneja el handler global de la app
            # (va siempre al editor, Inc 5 F4). Acá sólo el Tab "pelado".
            if len(self._selected_set) > 1:
                # Con bloque (selección MÚLTIPLE): Tab indenta / Shift+Tab
                # desindenta (3e.6). La línea activa sola NO cuenta como bloque.
                return self.indent_selection(-1 if 'shift' in mods else 1)
            # Sin bloque (línea activa sola o nada): mover el foco al siguiente/
            # anterior de la cadena (F2). Va a nivel Window para funcionar con o
            # sin foco de Kivy (por eso no en FocusBehavior).
            target = self.focus_previous if 'shift' in mods else self.focus_next
            if target is not None and hasattr(target, 'focus'):
                self.deactivate_keyboard()
                target.focus = True
            return True
        elif key == self._K_SPACE and 'ctrl' in mods and self._selected_set:
            # Ctrl+Espacio togglea las tareas del bloque (3e.7)
            return self.toggle_task_block()
        elif key == self._K_T and 'ctrl' in mods and self._selected_set:
            return self.transform_selection('task')   # Ctrl+T (3e.8)
        elif key == self._K_L and 'ctrl' in mods and self._selected_set:
            return self.transform_selection('list')   # Ctrl+L (3e.8)
        return False

    def _edit_active_line(self) -> bool:
        """
        Entra en edición de la línea activa (cursor al final). Devuelve True si
        había línea activa (evento consumido), False si no.
        """
        index = self.state_manager.get_active_index()
        if index is None:
            return False
        self.edit_line(index)
        return True

    def _navigate(self, delta: int) -> bool:
        """
        Mueve la línea activa `delta` pasos VISIBLES (+ abajo, - arriba), salteando
        las líneas ocultas por el filtro (Inc 4 B3) y clampando a los bordes.
        Devuelve True (evento consumido).
        """
        total = self.state_manager.get_total_lines()
        if total == 0:
            return False

        current = self.state_manager.get_active_index()
        direction = 1 if delta > 0 else -1
        target = self.state_manager.next_visible_index(current, direction, abs(delta))
        if target is None:
            return False

        self._go_to_line(target, 'down' if delta > 0 else 'up')
        return True

    def _go_to_line(self, target: int, direction: str = 'fade'):
        """
        Activa la línea `target` (clampada a [0, total-1]) y la mantiene visible.
        Si ya es la activa, sólo asegura que esté a la vista.
        """
        total = self.state_manager.get_total_lines()
        if total == 0:
            return
        target = max(0, min(target, total - 1))
        # Si el destino está oculto (filtro), ir a la visible más cercana: primero
        # hacia adelante, si no hay, hacia atrás. Cubre Ctrl+Home/End con filtro.
        st = self.state_manager.get_state(target)
        if st is not None and not st.visible:
            nxt = self.state_manager.next_visible_index(target, 1)
            if nxt is None:
                nxt = self.state_manager.next_visible_index(target, -1)
            if nxt is None:
                return
            target = nxt
        if target != self.state_manager.get_active_index():
            self.activate_line(target, direction=direction)
        self._scroll_to_line(target)

    def _page_size(self) -> int:
        """
        Cantidad de líneas por 'página' ≈ alto del viewport / alto de línea,
        con un solapamiento de una línea. Mínimo 1.
        """
        ref_h = 30.0
        active = self.state_manager.get_active_index()
        indice = active if active is not None else 0
        widget = self.get_line_widget(indice)
        if widget is not None and widget.height > 0:
            ref_h = widget.height
        else:
            # Sin fila realizada (T5 Etapa 3): el alto del LineState de la línea
            estado = self.state_manager.get_state(indice)
            if estado is not None and estado.height > 0:
                ref_h = estado.height
        return max(1, int(self.height / ref_h) - 1)

    def _scroll_to_line(self, index: int):
        """
        Scrollea para que la línea `index` quede visible en el viewport, con la
        geometría del StateManager (no con `ScrollView.scroll_to`: éste anima
        hacia una fracción calculada con el alto total de ese momento y se
        re-agenda si el layout está sucio; Hallazgo 13 de T5).

        La animación (0,2 s, `out_quad`) es en px y persigue a la línea destino
        aunque la geometría cambie en el camino. Misma regla de alineación y
        padding que `scroll_to` (`scroll_alignment` / `aligned_top`).
        """
        sm = self.state_manager
        estado = sm.get_state(index)
        if estado is None:
            return
        # Si la geometría estaba sucia, esto dispara on_geometry_changed y deja
        # filas y ancla al día
        sm.flush_geometry()
        alto = self.doc_lines_layout.height
        # Si el contenido entra completo en el viewport, no hay nada que
        # scrollear (y el scroll_y no tiene recorrido).
        if alto <= self.height:
            return
        top = top_px_for_scroll(self.scroll_y, alto, self.height)
        modo = scroll_alignment(estado.y_position, estado.height, top,
                                self.height)
        if modo is None:
            # Ya está a la vista: sólo se frena un scroll animado en curso
            self._cancelar_scroll_animado()
            return
        self._scroll_anim = (estado, modo, top)
        Animation.cancel_all(self, '_anim_scroll_t')
        self._anim_scroll_t = 0
        self._scroll_animando = True
        anim = Animation(_anim_scroll_t=1, d=0.2, t='out_quad')
        anim.bind(on_complete=self._fin_scroll_animado)
        anim.start(self)

    def _mover_scroll_animado(self, t):
        """
        Lleva el scroll al avance `t` (0..1) del salto animado hacia la línea
        destino: interpola el borde superior del viewport desde el inicial hasta
        el que alinea la línea con la geometría de AHORA. Es scroll intencional
        (`_on_scroll` registra el ancla como siempre). Si el destino ya no está
        en el StateManager cancela el salto.
        """
        if self._scroll_anim is None:
            return
        estado, modo, top_inicial = self._scroll_anim
        if self._es_huerfana(estado):
            self._cancelar_scroll_animado()
            return
        alto = self.doc_lines_layout.height
        destino = aligned_top(modo, estado.y_position, estado.height,
                              self.height, self._SCROLL_PAD, alto)
        top = top_inicial + (destino - top_inicial) * t
        self.scroll_y = scroll_y_for_top(top, alto, self.height)

    def _on_anim_scroll_t(self, instancia, t):
        """Paso de la animación del scroll a una línea."""
        self._mover_scroll_animado(t)

    # ==================================================================== T5DBG
    # T5DBG: herramienta temporal de verificación de T5 Etapa 3 (retirar con grep T5DBG)
    # ==================================================================== T5DBG
    def _t5dbg_init(self):  # T5DBG
        # contadores de la sesión y estado del control de saltos  # T5DBG
        self._t5dbg_cont = {'creadas': 0, 'rebind': 0, 'rechazados': 0, 'liberadas': 0, 'diferidas': 0}  # T5DBG
        self._t5dbg_max_filas = 0  # T5DBG
        self._t5dbg_ultimo = (None, set())  # (wanted; None = todas, pinned) del último refresco  # T5DBG
        self._t5dbg_salto_max = 0.0  # T5DBG
        self._t5dbg_base = None  # (LineState ancla, y en ventana de su borde superior)  # T5DBG
        self._t5dbg_reset_base = True  # T5DBG
        self._t5dbg_check_ev = None  # T5DBG
        Clock.schedule_interval(self._t5dbg_frame, 0)  # T5DBG
    # T5DBG
    def _t5dbg_load(self, t0, t_lib, n_lineas):  # T5DBG
        # tiempos de carga: liberar doc anterior, fase sync, +1 frame y +2 frames  # T5DBG
        t_sync = time.perf_counter() - t0  # T5DBG
        def _f1(dt):  # T5DBG
            t1 = time.perf_counter() - t0  # T5DBG
            def _f2(dt2):  # T5DBG
                t2 = time.perf_counter() - t0  # T5DBG
                Logger.info(f"T5DBG load: {n_lineas} líneas, filas creadas={len(self._filas)}, "  # T5DBG
                            f"liberar_anterior={t_lib:.3f}s sync={t_sync:.3f}s "  # T5DBG
                            f"+1frame={t1:.3f}s +2frames={t2:.3f}s")  # T5DBG
            Clock.schedule_once(_f2, 0)  # T5DBG
        Clock.schedule_once(_f1, 0)  # T5DBG
    # T5DBG
    def _t5dbg_fin_refresh(self, wanted, pinned):  # T5DBG
        # guarda el último rango y actualiza el máximo de filas reales  # T5DBG
        self._t5dbg_ultimo = (wanted if self._margen_finito() else None, set(pinned))  # T5DBG
        self._t5dbg_max_filas = max(self._t5dbg_max_filas, len(self._filas))  # T5DBG
    # T5DBG
    def _t5dbg_programar_check(self):  # T5DBG
        # debounce: el control corre ~0,5 s después del último refresco  # T5DBG
        if getattr(self, '_t5dbg_check_ev', None) is not None:  # T5DBG
            self._t5dbg_check_ev.cancel()  # T5DBG
        self._t5dbg_max_filas = max(getattr(self, '_t5dbg_max_filas', 0), len(self._filas))  # T5DBG
        self._t5dbg_check_ev = Clock.schedule_once(self._t5dbg_check, 0.5)  # T5DBG
    # T5DBG
    def _t5dbg_frame(self, dt):  # T5DBG
        # salto de scroll medido con la posición REAL (en ventana) de la fila de la línea ancla:  # T5DBG
        # sin scroll intencional desde el frame anterior, su borde superior no debería moverse  # T5DBG
        if not self._margen_finito() or self._ancla is None:  # T5DBG
            self._t5dbg_base = None  # T5DBG
            return  # T5DBG
        estado = self._ancla[0]  # T5DBG
        slot = self.get_line_widget(estado.index)  # T5DBG
        if slot is None or slot.line_state is not estado:  # T5DBG
            self._t5dbg_base = None  # T5DBG
            return  # T5DBG
        y = slot.to_window(slot.x, slot.top)[1]  # T5DBG
        base = self._t5dbg_base  # T5DBG
        if not self._t5dbg_reset_base and base is not None and base[0] is estado:  # T5DBG
            self._t5dbg_salto_max = max(self._t5dbg_salto_max, abs(y - base[1]))  # T5DBG
        self._t5dbg_reset_base = False  # T5DBG
        self._t5dbg_base = (estado, y)  # T5DBG
    # T5DBG
    def _t5dbg_check(self, dt):  # T5DBG
        # control de coherencia (a)-(d) + resumen  # T5DBG
        self._t5dbg_check_ev = None  # T5DBG
        sm = self.state_manager  # T5DBG
        sm.flush_geometry()  # T5DBG
        total = sm.get_total_lines()  # T5DBG
        contenedor = self.doc_lines_layout  # T5DBG
        alto = contenedor.height  # T5DBG
        fallas = []  # T5DBG
        esperadas = list(self._filas.values()) + [s for s in self._sobrantes if s.parent is contenedor]  # T5DBG
        if set(contenedor.children) != set(esperadas) or len(contenedor.children) != len(esperadas):  # T5DBG
            fallas.append(f"(a) hijos={len(contenedor.children)} filas={len(self._filas)} distintos")  # T5DBG
        if self._sobrantes:  # T5DBG
            fallas.append(f"(a) sobrantes sin liberar: {len(self._sobrantes)}")  # T5DBG
        if self._llenado_pendiente:  # T5DBG
            fallas.append("(c) llenado pendiente")  # T5DBG
        for estado, fila in self._filas.items():  # T5DBG
            if self._es_huerfana(estado) or fila.line_state is not estado:  # T5DBG
                fallas.append(f"(a) clave inválida o fila con otro line_state (clave idx {estado.index})")  # T5DBG
                continue  # T5DBG
            if estado.visible:  # T5DBG
                if abs(fila.top - (alto - estado.y_position)) > 0.5:  # T5DBG
                    fallas.append(f"(b) fila {estado.index} top={fila.top:.1f} esperado={alto - estado.y_position:.1f}")  # T5DBG
                elif abs(fila.height - estado.height) > 0.5:  # T5DBG
                    fallas.append(f"(b) fila {estado.index} height={fila.height:.1f} estado={estado.height:.1f}")  # T5DBG
        wanted, pinned = self._t5dbg_ultimo  # T5DBG
        realizadas = {f.line_state.index for f in self._filas.values()}  # T5DBG
        if wanted is None:  # T5DBG
            wanted_c = set(range(total))  # T5DBG
        else:  # T5DBG
            wanted_c = wanted  # T5DBG
        if not wanted_c <= realizadas:  # T5DBG
            faltan = sorted(wanted_c - realizadas)  # T5DBG
            fallas.append(f"(c) deseadas sin fila: {len(faltan)} p.ej. {faltan[:5]}")  # T5DBG
        sobran = realizadas - wanted_c - pinned  # T5DBG
        if sobran:  # T5DBG
            fallas.append(f"(c) filas fuera de rango y no pineadas: {sorted(sobran)[:5]}")  # T5DBG
        esperado = max(sm.total_height, self.height)  # T5DBG
        dif = abs(alto - esperado)  # T5DBG
        if dif > 0.5:  # T5DBG
            fallas.append(f"(d) contenedor.height={alto:.1f} esperado={esperado:.1f} dif={dif:.1f}")  # T5DBG
        rango = f"[{min(wanted_c)},{max(wanted_c)}] n={len(wanted_c)}" if wanted_c else "[]"  # T5DBG
        resumen = (f"T5DBG check: lineas={total} filas={len(self._filas)} "  # T5DBG
                   f"rango={rango} pineadas={sorted(pinned)} contadores={self._t5dbg_cont} "  # T5DBG
                   f"max_filas={self._t5dbg_max_filas} salto_max={self._t5dbg_salto_max:.1f}px "  # T5DBG
                   f"buffer={self.viewport_buffer_screens}")  # T5DBG
        if not fallas:  # T5DBG
            Logger.info(f"{resumen} -> 0 fallas")  # T5DBG
        else:  # T5DBG
            Logger.info(f"{resumen} -> {len(fallas)} fallas: " + " | ".join(fallas[:5]))  # T5DBG

    # ========================================================================
    # UTILIDADES
    # ========================================================================

    def get_active_line_index(self) -> Optional[int]:
        """
        Obtener índice de la línea activa actual.

        Returns:
            int | None: Índice de línea activa o None
        """
        if self.active_line_widget:
            return self.active_line_widget.index
        return None

    def scroll_to_top(self):
        """Scrollear al top del documento."""
        self.scroll_y = 1.0

    def scroll_to_bottom(self):
        """Scrollear al bottom del documento."""
        self.scroll_y = 0.0

    def __repr__(self) -> str:
        """Representación string del editor."""
        # Protección: __repr__ puede ser llamado antes de __init__ completo
        if not hasattr(self, 'md_document') or not hasattr(self, 'state_manager'):
            return "MDDocumentEditor(initializing...)"

        doc_name = self.md_document.doc_name if self.md_document else 'None'
        active_index = self.get_active_line_index()
        lines = self.state_manager.get_total_lines()

        return (
            f"MDDocumentEditor("
            f"document={doc_name}, "
            f"lines={lines}, "
            f"active_line={active_index}"
            f")"
        )
