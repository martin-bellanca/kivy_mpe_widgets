# MDDocumentEditor V2 — Arquitectura (documento vivo)

**Módulo:** `kivy_mpbe_widgets/wg_markdown2`
**Última actualización:** 2026-07-06
**Estado:** Etapa I completa · **Etapa II (edición) COMPLETA (Inc 0–3e)** · Etapa III (roadmap) pendiente

Este es el documento **vivo**: refleja el código real y se actualiza en cada
incremento. El diseño original (con detalles ya superados) está en
[MDDocumentEditor_V2_Arquitectura.md](MDDocumentEditor_V2_Arquitectura.md).

**Docs relacionados:**
- [tabla_eventos.md](tabla_eventos.md) — todas las combinaciones de teclado/mouse con sub-tarea y estado.
- [ref_MDDocumentLineEditor.md](ref_MDDocumentLineEditor.md) — diagrama de clases del stack de edición viejo (referencia para reusar piezas).

> Los diagramas son **Mermaid**. Se renderizan en GitHub y en VS Code con la
> extensión *Markdown Preview Mermaid Support*.

---

## 1. Diagrama de clases (estado real)

```mermaid
classDiagram
    direction LR

    class MDDocumentEditor {
        <<ScrollView · FocusBehavior · ThemableBehavior>>
        +state_manager: DocumentStateManager
        +doc_lines_layout: BoxLayout
        +editor_placement str
        +populate_md_lines(md_document)
        +activate_line(index, direction)
        +edit_line(index)
        +get_line_widget(index)
        +on_touch_down / on_touch_up
        -_on_window_key_down() nav teclado
        -_navigate / _go_to_line / _page_size
        -_is_editing()
    }

    class DocumentStateManager {
        <<EventDispatcher>>
        +set_document(md_document)
        +get_line_states() List~LineState~
        +get_state(index) LineState
        +get_active_index() int
        +update_state(index, **changes)
        +activate_line(index)
        +update_line_text(index, text)
        +insert_line(index, md_line)
        +remove_line(index)
        +move_line(from, to)
        +get_visible_in_viewport(scroll_y, h)
        +on_line_added() event
        +on_line_removed() event
        +on_line_moved() event
        +on_line_state_changed() event
    }

    class LineState {
        <<EventDispatcher>>
        +index: int
        +md_line: MDLine
        +active: bool
        +editing: bool
        +selected: bool
        +hotlight: bool
        +visible: bool
        +height / y_position
        +cursor_col / cursor_row
        +widget_type
        +get_md_text()
        +get_line_type()
        +update_type()
        +on_type_changed() event
    }

    class MDDocumentLine {
        <<BoxLayout · Inc 0>>
        +index: int
        +line_state: LineState
        +label: BaseMDLabel
    }

    class MDDocumentLineEditor {
        <<BoxLayout · ThemableBehavior · edit stack>>
        +line: MDLine
        +hotlight: bool
        +focused: bool
        +mode_editor: bool
        +wg_line_editor: MDLineEditor
        +wg_number_line / wg_drag_hook / wg_space
    }

    class MDLineEditor {
        <<FloatLayout>>
        +line: MDLine
        +md_editor: MDLineTextInput
        +active_label: BaseMDLabel
        +mode_editor: bool
        +show_editor(show, cursor)
        +show_anim_editor(show, cursor)
        +update_type()
    }

    class BaseMDLabel {
        <<Label>>
        +md_text
    }
    class MDTextLabel
    class MDHeadLabel
    class MDTableLabel
    class MDSeparatorLabel

    class MDDocument {
        <<helpers_mpbe>>
        +md_lines: list~MDLine~
        +load() / save()
    }
    class MDLine {
        <<helpers_mpbe>>
        +md_text
        +type
        +prev_line / next_line
    }

    MDDocumentEditor --> DocumentStateManager : usa (1)
    MDDocumentEditor *-- "n" MDDocumentLine : doc_lines_layout
    DocumentStateManager o-- "n" LineState : contiene
    LineState --> MDLine : referencia
    MDDocument o-- "n" MDLine : contiene

    MDDocumentLine *-- BaseMDLabel : label
    MDDocumentLine ..> LineState : observa (active/editing)
    MDDocumentLine ..> MDLineTextInput : overlay/below en edición

    MDDocumentLineEditor *-- MDLineEditor
    MDLineEditor *-- BaseMDLabel : active_label
    BaseMDLabel <|-- MDTextLabel
    BaseMDLabel <|-- MDHeadLabel
    BaseMDLabel <|-- MDTableLabel
    BaseMDLabel <|-- MDSeparatorLabel

    LineState ..> BaseMDLabel : widget_type
```

> **Estado (Etapa II completa):** el coordinador instancia un `MDDocumentLine` por
> línea (fila liviana que envuelve el label de render y guarda su `LineState`), la
> fila **observa** su `LineState` (reacciona a `active`, `editing`, `selected`,
> `hotlight` y `on_type_changed`) y la edición se hace con un `MDLineTextInput`
> overlay/below. Toda la mecánica de teclado (nav, edición, estructural, títulos,
> selección múltiple) está implementada — ver [tabla_eventos.md](tabla_eventos.md).

---

## 2. Estados de una línea (UI)

Estado combinado de las propiedades `hotlight`, `active` y `editing` de
`LineState`. La transición a `editing` reusa `MDLineEditor.show_editor()`.

```mermaid
stateDiagram-v2
    [*] --> Idle

    Idle --> Hotlight : mouse_enter
    Hotlight --> Idle : mouse_leave

    Idle --> Active : click
    Hotlight --> Active : click
    Active --> Idle : click en otra línea / Esc

    Active --> Editing : click en línea activa (editing=True) · Enter/F2 en 3b
    Editing --> Active : Esc cancela / Enter o foco fuera confirma

    note right of Active
        active=True
        highlight visual
    end note
    note right of Editing
        editing=True
        TextInput visible y con foco
        texto sincroniza a MDLine
    end note
```

---

## 3. Flujo: click → activar → editar (objetivo Etapa II)

```mermaid
sequenceDiagram
    actor U as Usuario
    participant LW as MDDocumentLineEditor
    participant SM as DocumentStateManager
    participant LS as LineState
    participant ED as MDLineEditor

    U->>LW: click en la línea i
    LW->>SM: activate_line(i)
    SM->>LS: active=True (línea i)
    SM-->>LS: active=False (línea previa)
    LS-->>LW: evento on_active → highlight
    U->>LW: click en línea activa (o Enter/F2, 3b)
    LW->>SM: update_state(i, editing=True)
    SM->>LS: editing=True
    LS-->>ED: evento on_editing → show_editor(True)
    U->>ED: edita texto
    ED->>SM: update_line_text(i, texto)
    SM->>LS: md_line.md_text = texto
```

---

## 4. Roadmap de incrementos

Avanzamos **de a uno**, verificando en la app antes de seguir. La **Etapa II
(edición) está COMPLETA** (Inc 0–3e); sigue la **Etapa III** (roadmap reordenado
2026-07-05).

```mermaid
flowchart TD
    E1["Etapa I: render + scroll<br/>(labels solo lectura)"]:::done
    I0["Inc 0: render bound a LineState<br/>+ fix duplicación de widgets"]:::done
    I1["Inc 1: hover + selección por click<br/>(GHotlightItem + GSelectItem)"]:::done
    I2["Inc 2: modo edición<br/>(overlay/below + MDLineTextInput)"]:::done
    I3["Inc 3: teclado + navegación<br/>3a nav · 3b edición · 3c estructural<br/>3d títulos · 3e selección múltiple"]:::done
    I4["Inc 4: Undo/Redo + Filtros"]:::todo
    I5["Inc 5: control del foco de la App"]:::todo
    I6["Inc 6: sistema de reciclado propio"]:::todo
    I7["Inc 7: deuda técnica"]:::todo
    I8["Inc 8: componentes especiales<br/>(tablas / mermaid / código)"]:::todo

    E1 --> I0 --> I1 --> I2 --> I3 --> I4 --> I5 --> I6 --> I7 --> I8

    classDef done fill:#bce6bc,stroke:#2e7d32,color:#000;
    classDef wip fill:#ffe9a8,stroke:#b8860b,color:#000;
    classDef todo fill:#eeeeee,stroke:#999,color:#333;
```

**Etapa II — edición (COMPLETA ✅)**

| # | Incremento | Estado | Verificación |
|---|-----------|--------|--------------|
| I | Render + scroll (labels) | ✅ Hecho | El documento se ve renderizado |
| 0 | Render bound a `LineState` + fix duplicación | ✅ Hecho | Cada línea es un `MDDocumentLine` atado a su `LineState`; el scroll ya no duplica |
| 1 | Hover + selección por click | ✅ Hecho | Hover = 2 líneas verticales azules (GHotlightItem); click = selección verde animada desde el click (GSelectItem); la rueda del mouse no selecciona |
| 2 | Modo edición (click en línea activa) | ✅ Hecho | Click sobre la línea ya seleccionada edita; `MDLineTextInput` en overlay translúcido o debajo del label (config `editor_placement`); render en vivo; Enter/foco confirma, Esc cancela |
| 3a | Navegación por teclado | ✅ Hecho | ↑↓, PageUp/Down, Ctrl+Home/End — a nivel Window |
| 3b | Edición por teclado + saltos entre líneas | ✅ Hecho | F2/Enter editan; ↑↓ mantienen columna; ←→ pasan de línea |
| 3c | Edición estructural | ✅ Hecho | Enter parte / Shift+Enter inserta arriba; Backspace/Delete unen; Alt+↑↓ mueven |
| 3d | Navegación por títulos | ✅ Hecho | Ctrl+↑↓ (cualquier nivel), Ctrl+Shift+↑↓ (mismo nivel), Alt+Shift+↑↓ (padre) |
| 3e | Selección múltiple contigua + acciones de bloque | ✅ Hecho | Shift+↑↓/Click; Delete, Alt+↑↓, Ctrl+C/X/V, Ctrl+D, Tab/Shift+Tab, Ctrl+Espacio/Click, Ctrl+T/L |

> Detalle exhaustivo de teclas con estado en [tabla_eventos.md](tabla_eventos.md).

**Etapa III — roadmap (PENDIENTE ⬜)**

| # | Incremento | Estado | Verificación |
|---|-----------|--------|--------------|
| 4 | **Undo/Redo + Filtros** | ⬜ Próximo | Ctrl+Z/Y deshace/rehace las operaciones (hay `UndoManager` en kivy_mpbe_widgets); el `FilterService` se ata al StateManager V2 |
| 5 | Control del foco de la App | ⬜ Pendiente | El foco se coordina entre paneles (árbol, archivos, editor) y la línea/editor activos |
| 6 | Sistema de reciclado propio | ⬜ Pendiente | Sólo se realizan las líneas visibles en el viewport; scroll fluido en documentos grandes (arrastra la geometría real del StateManager) |
| 7 | Deuda técnica | ⬜ Pendiente | `hallazgos_pendientes.md`: #11b (limpieza), #12 (label de tablas), #13 (head title) |
| 8 | Componentes especiales | ⬜ Pendiente | Tablas / mermaid / bloques de código (`MDLine` multilínea) |

> **Nota de diseño (a prueba de reciclado):** todo acceso a un widget de línea
> pasa por un único helper (`get_line_widget(index)`). Hoy devuelve de la lista
> `_line_widgets`; en el **Inc 6** ese helper hará scroll + realizará el widget si
> la línea no está en pantalla. Así el reciclado toca un solo punto.

> **Referencias para el Inc 6 (reciclado propio):** hay código de reciclado viejo
> **no usado** por el coordinador V2 que se conserva a propósito como referencia:
> - `core/recycle_box_layout.py` — `RecycleBoxLayout` propio con pool de widgets,
>   placeholders y `update_visible_range()`.
> - `core/list_box_layout-VIEJA.py` — layout de lista anterior.
> - `widgets/md_line_editors(recycle).py` — fila editable con lógica de reciclado.
>
> No están cableados al flujo actual (que realiza todas las líneas en un `BoxLayout`);
> son material de consulta para diseñar el reciclado adaptado al proyecto.

### Bugs/incompletos conocidos
- ✅ ~~`populate_md_lines` y `_refresh_visible_widgets` duplican widgets~~ → resuelto en Inc 0.
- ✅ ~~`initialize_document` usa atributos no inicializados~~ → resuelto en Inc 0.
- ✅ ~~`activate_line` llama `doc_lines_layout.get_widget(index)` inexistente~~ → resuelto en Inc 1.
- `load_document()` (camino alternativo, no usado por la app) llama `state_manager._load_document(md_lines)` con argumento que ya no existe → unificar con `populate_md_lines` o eliminar (ver `hallazgos_pendientes.md` #11b).
