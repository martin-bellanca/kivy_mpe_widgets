# Inc 4 — Undo/Redo + Filtros (doc vivo de seguimiento)

**Estado:** Parte A (Undo/Redo) en curso · Parte B (Filtros) a detallar antes de arrancar.
**Última actualización:** 2026-07-06

Este documento diseña y hace seguimiento del **Inc 4**. La checklist de la columna
**Cod.** se va tildando a medida que se codifica (⬜ pendiente · 🟡 en curso · ✅ hecho).

---

## Parte A — Undo/Redo

### Ámbito (definido con el usuario)

- **Undo/Redo global = a nivel visualización.** Ctrl+Z/Y operan sobre la pila de
  comandos del documento, **fuera de edición**.
- **En edición**, el undo fino (carácter por carácter) lo maneja el `TextInput`
  nativo y es **efímero**: se pierde al cambiar de línea o salir de edición. Ctrl+Z
  en edición va al TextInput, no a la pila global (gateo `not _is_editing()`).
- **Una sesión de edición = UNA acción global.** Al *entrar* a editar una línea se
  captura su texto original; al *salir* (o cambiar de línea), si cambió, se apila un
  `TextModifiedCommand(antes → después)`. Así un Ctrl+Z global recupera la línea
  completa. (Esto ya es un "coalescing por sesión".)
- **Sin coalescing entre sesiones** (por ahora): editar la línea A, salir, y volver
  a editar A deja 2 comandos en la pila (2 undos), no 1. Mejora futura; V1 tampoco
  lo hacía.

### Decisiones de diseño

- **`UndoManager` vive en `MDDocumentEditor`** (como V1), y se limpia con
  `clear_stack()` en `populate_md_lines` (cambio de documento).
- **Comandos en `core/undo_commands.py`**, expresados sobre las **4 primitivas del
  `DocumentStateManager`** (ver firmas abajo). Ventaja: las filas se sincronizan
  solas por los eventos `on_line_added/removed/moved` que el editor ya escucha (3c).
- **El comando se crea en el sitio de la acción** (método del editor), estilo V1 —
  no dentro de las primitivas. Así **1 acción del usuario = 1 paso de undo** aunque
  toque N líneas.
- **`execute()` vs `add()`** (del `UndoManager`):
  - `execute(cmd)`: ejecuta y apila. Para acciones que **aún no ocurrieron**
    (estructurales / de bloque).
  - `add(cmd)`: sólo apila. Para el **cambio de texto de edición**, que **ya ocurrió**
    en el TextInput.
- **Ctrl+Z / Ctrl+Y** en `_on_window_key_down`, gateado por `not _is_editing()`.

### Firmas de las primitivas del StateManager (para los comandos)

```python
insert_line(index: int, md_line: MDLine) -> Optional[LineState]   # reindexta + on_line_added
remove_line(index: int) -> bool                                   # reindexta + on_line_removed
move_line(from_index: int, to_index: int) -> bool                 # reindexta + on_line_moved
update_line_text(index: int, text: str) -> bool                   # rutea update_type + on_type_changed
```

- `MDLine` se construye `MDLine(md_text, None, None)` (prev/next los repone el
  StateManager en `_sync_md_lines`). Import:
  `from helpers_mpbe.markdown_document.md_document import MDLine`.
- El texto y el tipo de una línea se leen de `state.md_line.md_text` /
  `state.md_line.type` (para capturar antes de borrar).

### Comandos primitivos + compositor (checklist de codificación)

| # | Comando | Envuelve | `execute()` | `undo()` | Estado guardado | Cod. |
|---|---|---|---|---|---|---|
| 1 | `TextModifiedCommand` | cambio de texto de 1 línea | `update_line_text(index, new_text)` | `update_line_text(index, old_text)` | `index, old_text, new_text` | ✅ |
| 2 | `InsertLinesCommand` | insertar N líneas desde `index` | `insert_line()` de cada texto en orden | `remove_line()` de las N insertadas | `index, texts[, types]` | ✅ |
| 3 | `RemoveLinesCommand` | borrar N líneas (índices) | captura `(texto, tipo)` de cada una y `remove_line()` (índices desc.) | `insert_line()` reconstruyendo cada `MDLine` en su posición | `indices` (contenido capturado en `execute`) | ✅ |
| 4 | `MoveLinesCommand` | mover bloque | `move_line(from, to)` | `move_line(to, from)` | `from_index, to_index` (o `indices, target`) | ✅ |
| 5 | `MacroCommand` | agrupa sub-comandos | ejecuta la lista en orden | deshace la lista en orden **inverso** | `list[Command]` | ✅ |

> `Command` base (con `execute()`/`undo()`) y `UndoManager` ya existen en
> `kivy_mpbe_widgets/wg_undo/undo_manager.py`. Los comandos nuevos heredan de `Command`.

### Mapeo acción V2 → comando

| Acción del editor | Comando |
|---|---|
| Edición de texto (sesión) | `TextModifiedCommand` |
| Shift+Enter (insertar arriba) · Ctrl+V insertar · Ctrl+D duplicar | `InsertLinesCommand` |
| Delete/Backspace bloque · Ctrl+X cortar | `RemoveLinesCommand` |
| Alt+↑↓ (mover línea o bloque) | `MoveLinesCommand` |
| Tab/Shift+Tab · Ctrl+T/L · Ctrl+Espacio bloque | `MacroCommand([TextModifiedCommand…])` |
| Enter (partir línea) | `MacroCommand([TextModified(prefijo), InsertLines(sufijo)])` |
| Backspace/Delete (unir líneas) | `MacroCommand([TextModified(unido), RemoveLines(víctima)])` |
| Ctrl+V que reemplaza la selección | `MacroCommand([RemoveLines(sel), InsertLines(pegado)])` |

### Plan de fases (Parte A)

| Fase | Qué | Quién | Verificación | Estado |
|---|---|---|---|---|
| A0 | Diseño (este doc) | Modelo principal | Aprobado por el usuario | ✅ |
| A1 | `core/undo_commands.py` (5 clases) + tests headless en `tests/` | **Codex** | 5/5 tests verdes (worktree `inc4-a1`) | ✅ |
| A2.1 | Undo/Redo de **edición de texto** + `UndoManager` en el editor + wiring **Ctrl+Z/Y** (absorbe A3) | Modelo principal | ✅ verificado en GUI | ✅ |
| A2.2 | **Estructural de edición**: Enter parte · Shift+Enter inserta arriba · Backspace/Delete unen | Modelo principal | ✅ verificado en GUI (ver A2.x) | ✅ |
| A2.3a | **Bloque estructural**: delete · cortar · pegar · duplicar · mover | Modelo principal | ✅ verificado en GUI | ✅ |
| A2.3b | **Bloque de texto**: indentar · transformar (tarea/lista) · toggle tarea (línea y bloque) | Modelo principal | ✅ verificado en GUI | ✅ |

> **Parte A (Undo/Redo) COMPLETA.** Toda mutación de texto/estructura del usuario
> entra a la cadena de undo. Helpers: `_apply_undo` (undo/redo + labels + re-selección
> de la línea afectada), `_apply_block` (execute + labels para acciones de bloque),
> `_apply_text_changes` (Macro de TextModified para acciones de texto de bloque),
> `_suppress_commits` (op estructural en edición). Sigue la **Parte B (Filtros)**.
| A2.x | **Fix selección post-undo/redo**: re-seleccionar la línea afectada por el comando (activa siempre válida) | Modelo principal | ✅ verificado en GUI | ✅ |

**A2.2 — detalle de implementación:**
- `InsertLinesCommand` deriva el tipo (`update_type()`) al insertar.
- Editor: flag `_suppress_edit_commit` + context manager `_suppress_commits()` (cubre
  el `edit_line` que saca el foco de la línea truncada); los 4 handlers estructurales
  (`_on_line_edit_split/insert_above/merge`) reescritos a **command-driven**
  (`undo_manager.execute(MacroCommand([...]))`), y `_apply_undo` unifica los 3
  disparadores (undo/redo + `_resync_line_labels`).
- `MDDocumentLine.reset_edit_baseline()` para Delete-merge (la línea sigue en edición).

**A2.x — fix de selección post-undo/redo (✅):** tras cada undo/redo, `_apply_undo`
asoma el comando aplicado (pila del `UndoManager`), deriva la línea afectada con
`_undo_focus_index` (por tipo de comando, usando sus atributos; no toca el módulo de
comandos) y `_reselect_after_undo` la re-selecciona limpio. Resuelve el desfasaje de la
línea verde y, al dejar la activa **siempre válida**, evita que ↑/↓ salte a la última
cuando el undo borró la línea activa. (Un intento previo de "re-sincronizar la copia
stale `_selected_set`" se descartó por no cubrir el caso de activa=None.)

**A2.1 — detalle de implementación (código):**
- `MDDocumentEditor`: `self.undo_manager = UndoManager()` (init); `clear_stack()` en
  `populate_md_lines`; `_on_line_edit_commit(index, old, new)` apila
  `TextModifiedCommand` con `add()` si el texto cambió; `_resync_line_labels()` tras
  undo/redo; Ctrl+Z/Y en `_on_window_key_down` (`_K_Z=122`, `_K_Y=121`).
- `MDDocumentLine`: el enganche del comando está en `_on_editing(False)` (salida de
  edición por **cualquier** camino: Enter, foco perdido, F2, o al activarse otra línea
  por flecha/click → `deactivate_line` pone `editing=False`). Reusa `self._edit_original`
  como texto previo; en Escape el texto ya se restauró → `old==new` → no apila.
- **Atajos undo/redo:** en **visualización** funcionan `Ctrl+Z/Y` y `Ctrl+Shift+Z/Y`
  (el chequeo es `'ctrl' in mods`). En **edición**, `Ctrl+Shift+Z/Y` se intercepta en el
  input (`_request_edit_undo`, diferido un frame), sale de edición confirmando y aplica
  undo/redo global; `Ctrl+Z/Y` sin Shift queda para el undo fino nativo del `TextInput`.

### Referencia V1 (rastreada por el subagente `explorador`)

En `kivy_mpbe_widgets/wg_markdown/md_recycleview_document_editor.py`:
- Comandos: `_RemoveLinesCommand` (2108), `_InsertLinesCommand` (2142),
  `_MoveLinesCommand` (2172), `_TextModifiedCommand` (2187), `_EnterInEditionCommand`
  (2211), `_DeleteOnEndLineCommand` (2295), `_BackspaceOnStartLineCommand` (2336).
- `UndoManager` creado en `__init__` (197), `clear_stack()` al cargar documento (226).
- Patrón de texto: captura `_old_text_line` al activar; en `in_editing(False)` (767)
  hace `undo_manager.add(_TextModifiedCommand(...))` sólo si cambió.
- Ctrl+Z/Y en `_on_keyboard_up` (976/981), sólo `not in_edition`.
- **No había macro ni coalescing**; el ajuste de índices en borrado múltiple se hace
  ordenando los índices (acá lo resolvemos borrando de mayor a menor índice).

---

## Parte B — Filtros

**Diseño (aprobado):** el filtro es una operación de **VISTA**, no del documento →
**no** entra al undo. El app (barra `InputSearchOrFilter`) llama a
`doc_editor.apply_filter(filter_text, include_parents)` / `clear_filter()` al togglear
(esos métodos no existían; "FilterService" es un nombre heredado de V1, no hay tal clase).
Matching por **substring case-insensitive**; ocultar = fila colapsada (alto 0 + opacity 0).

| Fase | Qué | Estado |
|---|---|---|
| B1 | Render de visibilidad (la fila reacciona a `visible`) + `apply_filter`/`clear_filter` con matching por substring | ✅ verificado en GUI |
| B2 | `include_parents` (títulos ancestros) + reposicionar la activa al primer match + scroll al tope + toggle padres en vivo | ✅ verificado en GUI |
| B3 | Navegación salta las líneas ocultas (`next_visible_index`) | ✅ verificado en GUI |

> **Parte B (Filtros) COMPLETA.** Con esto el **Inc 4 completo** (A + B).

**B3 — detalle:**
- `DocumentStateManager.next_visible_index(from_index, direction, count=1)`: índice de
  la línea visible a `count` pasos visibles en `direction`, salteando ocultas y
  clampando al borde; `from_index=None` arranca en el borde; None si no hay visibles.
  Tests headless en `tests/test_next_visible_index.py` (8/8).
- Editor: `_navigate` (↑/↓, PageUp/Down) cuenta pasos **visibles**; `_go_to_line`
  (Ctrl+Home/End, y lo usa `_navigate`) salta al visible más cercano si el destino
  está oculto. Sin filtro todo es visible → navegación idéntica.
- **Nota Codex:** el helper iba a delegarse a Codex, pero se agotó la cuota OpenAI
  (usage limit); se hizo con el modelo principal + tests propios.

**B3.x — retoque de navegación con filtro (✅):** cerrada la limitación anterior.
Con filtro activo:
- **Navegar títulos** (Ctrl+↑↓, Ctrl+Shift+↑↓, Alt+Shift+↑↓): `find_title_index`
  acepta `visible_only=True` (lo pasa `_go_to_title`) → salta los títulos ocultos.
- **Extender selección** (Shift+↑↓): el extremo activo salta a la siguiente línea
  visible (`next_visible_index`); el rango contiguo puede incluir ocultas en el medio.
- **Mover** (Alt+↑↓, bloque y línea): **deshabilitado** con filtro activo
  (`_is_filtered()` → no-op), porque "saltar ocultas" al mover reordenaría el
  contenido oculto de forma impredecible (decisión: opción (a)).

**B2 — detalle:**
- `_ancestor_titles(index)`: cadena de títulos contenedores de nivel decreciente
  (usa `LineState.is_title()`/`get_title_level()` + `find_title_index`).
- `_reposition_active_after_filter`: si la activa quedó filtrada, salta al primer
  match (reusa `_select_only`, antes `_reselect_after_undo`).
- **Scroll/anclado:** la lista filtrada arranca arriba. El ScrollView ancla al fondo
  el contenido menor al viewport; se resolvió con un **espaciador inferior**
  (`_bottom_spacer`) dentro de `_scroll_content` = [líneas, espaciador] que absorbe
  el sobrante y empuja las líneas arriba (`_sync_bottom_spacer`). `doc_lines_layout`
  sigue con SOLO filas (índices intactos). Bonus: documentos cortos también arriba.
- **Toggle "incluir padres" en vivo (app):** `include_parents_toggle.state` bindeado a
  `_on_include_parents_change`, que reaplica el filtro si está activo.

**B1 — detalle:**
- `MDDocumentLine`: bind `visible=_on_visible`; al filtrar colapsa (alto 0 + opacity 0),
  al mostrarse recupera altura. Guard en `_apply_row_height` (fila oculta ignora reflows).
- `MDDocumentEditor.apply_filter(filter_text, include_parents=False)`: `set_visibility(i,
  match)` por línea (substring). `clear_filter()`: todo visible. Sin undo.

Groundwork del StateManager (ya existía): `set_visibility`, `get_visible_indices`,
`get_visible_lines_count`, sets `_visible_indices`/`_filtered_indices`, `group`.
