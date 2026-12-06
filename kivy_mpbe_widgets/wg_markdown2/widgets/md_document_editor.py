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

import re
from contextlib import contextmanager
from typing import Optional
from kivy.uix.scrollview import ScrollView
from kivy.uix.behaviors import FocusBehavior
from kivy.core.window import Window
from kivy.properties import ObjectProperty
from kivy.logger import Logger
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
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
        self.doc_lines_layout = BoxLayout(  # Versión Actual
            orientation='vertical', size_hint_y=None, spacing=0, padding=0
        )
        # El layout de líneas crece con su contenido (para poder desplazarlo).
        self.doc_lines_layout.bind(
            minimum_height=self.doc_lines_layout.setter('height'))

        # Espaciador que absorbe el sobrante cuando el contenido (documento chico
        # o resultado de filtro) es más corto que el viewport, empujando las
        # líneas hacia ARRIBA (si no, un BoxLayout vertical empaqueta los hijos de
        # alto fijo hacia abajo y el contenido queda anclado al fondo).
        self._bottom_spacer = Widget(size_hint_y=None, height=0)

        # Contenido del ScrollView: [líneas] arriba, [espaciador] abajo. En un
        # BoxLayout vertical el primer hijo agregado queda ARRIBA, así que las
        # líneas van primero y el espaciador después. `doc_lines_layout` sigue
        # conteniendo SOLO filas (la matemática de índices no se ve afectada).
        self._scroll_content = BoxLayout(orientation='vertical', size_hint_y=None)
        self._scroll_content.bind(
            minimum_height=self._scroll_content.setter('height'))
        self._scroll_content.add_widget(self.doc_lines_layout)
        self._scroll_content.add_widget(self._bottom_spacer)

        # Lista de MDDocumentLine en orden del documento (índice == posición).
        # Lista (no dict) para que insertar/borrar/mover corran los índices
        # solos (Inc 3c). Poblada en populate_md_lines.
        self._line_widgets = []

        self.add_widget(self._scroll_content)

        # ====================================================================
        # Bind eventos
        # ====================================================================
        self.bind(scroll_y=self._on_scroll)
        self.bind(size=self._on_size_changed)
        # Alto del espaciador = sobrante del viewport sobre el contenido.
        self.bind(height=self._sync_bottom_spacer)
        self.doc_lines_layout.bind(height=self._sync_bottom_spacer)

        # Eventos estructurales del StateManager: el editor mantiene sus filas
        # y el layout en sync con inserciones/borrados/movimientos (Inc 3c).
        self.state_manager.bind(
            on_line_added=self._on_line_added,
            on_line_removed=self._on_line_removed,
            on_line_moved=self._on_line_moved,
        )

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

    def _sync_bottom_spacer(self, *args):
        """
        Alto del espaciador inferior = sobrante del viewport sobre el contenido de
        líneas (0 si el contenido es más alto). Con contenido más corto que la
        pantalla empuja las líneas hacia arriba; con contenido más alto no ocupa
        nada y el scroll funciona normal.
        """
        if self.doc_lines_layout is not None and self._bottom_spacer is not None:
            self._bottom_spacer.height = max(
                0, self.height - self.doc_lines_layout.height)

    def _release_line_widgets(self):
        """
        Descarta todas las filas de línea: desbindea sus eventos globales
        (Window.mouse_pos del hover, Window.on_key_down de la edición) y
        limpia el layout, el mapa y la referencia a la fila activa.
        Evita fugas de binds al repoblar el documento.
        """
        for line_widget in self._line_widgets:
            line_widget.release()
        if self.doc_lines_layout:
            self.doc_lines_layout.clear_widgets()
        self._line_widgets = []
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

        # FASE 1: Inicializar estados en el StateManager (crea un LineState por línea)
        self.state_manager.set_document(md_document)
        Logger.info(f"MDDocumentEditorV2: Initialized {len(md_lines)} line states")

        # FASE 2: Construir las filas UNA sola vez, atadas a su LineState.
        # Descartar lo anterior (desbindea eventos globales; no duplicar, Inc 0).
        self._release_line_widgets()
        # El teclado del documento se re-activa al activar una línea del nuevo doc
        self._kbd_active = False
        # El historial de undo/redo es por documento: empezar limpio (como V1)
        self.undo_manager.clear_stack()
        # Documento nuevo: la búsqueda anterior ya no rige
        self._search_needle = None
        self._search_case = False

        for line_state in self.state_manager.get_line_states():
            line_widget = self._create_line_widget(line_state)
            self.doc_lines_layout.add_widget(line_widget)
            self._line_widgets.append(line_widget)

        Logger.info(f"MDDocumentEditorV2: Document populated with {len(md_lines)} lines")

    def _create_line_widget(self, line_state):
        """
        Crea una fila MDDocumentLine para `line_state` y le cablea los callbacks
        del coordinador (navegación entre líneas en edición y tipeo en vivo).
        No la agrega al layout ni a _line_widgets (eso lo hace quien llama).
        """
        line_widget = MDDocumentLine(line_state, placement=self.editor_placement)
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
        """
        for line_widget in self._line_widgets:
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
        for w in self._line_widgets:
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

    def _layout_kivy_index(self, doc_index: int) -> int:
        """
        Convierte un índice de documento (0 = arriba) al índice de `add_widget`
        del BoxLayout (los children están en orden inverso al visual).
        """
        return len(self.doc_lines_layout.children) - doc_index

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

        Throttling: Solo procesa si el cambio es significativo.

        Args:
            instance: self
            value: Nuevo scroll_y (0.0-1.0)
        """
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

        # Recalcular widgets visibles (viewport_height cambió)
        self._refresh_visible_widgets()

    # ========================================================================
    # ACTUALIZACIÓN DE VIEWPORT
    # ========================================================================

    def _refresh_visible_widgets(self):
        """
        FUNCIÓN ÚNICA que actualiza widgets visibles.

        Llamada en:
        - Scroll
        - Resize de ventana
        - Carga de documento
        - Insert/Delete línea (Etapa II)
        - Aplicar filtro (Etapa II)

        Pasos:
        1. Obtener scroll_y y viewport_height actuales
        2. Preguntar a StateManager qué líneas renderizar
        3. Delegar actualización a RecycleBoxLayout
        """
        # Inc 0: todas las filas viven en el BoxLayout y el ScrollView las
        # desplaza; no hace falta crear/recrear widgets al scrollear (eso era lo
        # que duplicaba las líneas). El reciclaje real por viewport (mostrar sólo
        # las visibles) queda como optimización para un incremento posterior.
        #
        # TODO (post Etapa II): usar state_manager.get_visible_in_viewport(...)
        # para mostrar/ocultar o reciclar sólo las filas dentro del viewport.
        return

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
        """Devuelve el MDDocumentLine bajo la posición (coords de ventana)."""
        for child in self.doc_lines_layout.children:
            if child.collide_point_to_window(*window_pos):
                return child
        return None

    def get_line_widget(self, index: int):
        """
        Devuelve el widget MDDocumentLine de la línea `index`.

        Punto único de acceso a los widgets de línea (groundwork para el
        reciclado del Inc 5): hoy devuelve de la lista `_line_widgets`; en el
        futuro, si la línea no está realizada, hará scroll + la creará.
        """
        if 0 <= index < len(self._line_widgets):
            return self._line_widgets[index]
        return None

    # ========================================================================
    # SINCRONIZACIÓN CON EVENTOS ESTRUCTURALES DEL STATEMANAGER (Inc 3c)
    # ========================================================================

    def _on_line_added(self, state_manager, event):
        """
        Una línea nueva se insertó en el StateManager: crea su fila y la agrega
        al layout y a `_line_widgets` en la posición correcta. El StateManager
        ya reindexó los line_states; las filas siguientes ajustan su índice solas
        (MDDocumentLine.index está bindeado a line_state.index).
        """
        index = event.index
        line_widget = self._create_line_widget(event.line_state)
        self.doc_lines_layout.add_widget(
            line_widget, index=self._layout_kivy_index(index))
        self._line_widgets.insert(index, line_widget)
        Logger.debug(f"MDDocumentEditor: line widget added at {index}")

    def _on_line_removed(self, state_manager, event):
        """
        Una línea se eliminó del StateManager: saca su fila del layout y de
        `_line_widgets`, y la libera (desbindea eventos globales).
        """
        index = event.index
        if not (0 <= index < len(self._line_widgets)):
            return
        line_widget = self._line_widgets.pop(index)
        self.doc_lines_layout.remove_widget(line_widget)
        line_widget.release()
        if self.active_line_widget is line_widget:
            self.active_line_widget = None
        Logger.debug(f"MDDocumentEditor: line widget removed at {index}")

    def _on_line_moved(self, state_manager, event):
        """
        Una línea se movió: reubica su fila en `_line_widgets` y en el layout.
        """
        from_index = event.old_index
        to_index = event.index
        if not (0 <= from_index < len(self._line_widgets)):
            return
        line_widget = self._line_widgets.pop(from_index)
        self._line_widgets.insert(to_index, line_widget)
        # Reordenar en el layout: quitar y re-agregar en la posición destino
        self.doc_lines_layout.remove_widget(line_widget)
        self.doc_lines_layout.add_widget(
            line_widget, index=self._layout_kivy_index(to_index))
        Logger.debug(
            f"MDDocumentEditor: line widget moved {from_index} -> {to_index}")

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
        widget = self.get_line_widget(active if active is not None else 0)
        if widget is not None and widget.height > 0:
            ref_h = widget.height
        return max(1, int(self.height / ref_h) - 1)

    def _scroll_to_line(self, index: int):
        """Scrollea para que la línea `index` quede visible en el viewport."""
        # Si el contenido entra completo en el viewport, no hay nada que
        # scrollear. Además scroll_to con contenido más chico que el viewport
        # divide por (alto_contenido - alto_viewport) < 0 y salta el documento.
        if self.doc_lines_layout.height <= self.height:
            return
        widget = self.get_line_widget(index)
        if widget is not None:
            self.scroll_to(widget, padding=dp(10), animate=True)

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
