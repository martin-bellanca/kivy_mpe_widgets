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
| A2 | Crear+apilar comandos en las acciones del editor + captura de texto al entrar/salir de edición | Modelo principal | `pytest` + GUI | ⬜ |
| A3 | Wiring Ctrl+Z / Ctrl+Y en `_on_window_key_down` | Modelo principal | **Usuario en la GUI** | ⬜ |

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

A detallar antes de arrancar (el usuario lo revisa con más detalle). Groundwork ya
presente en el StateManager: `set_visibility(index, visible)`, `get_visible_indices()`,
`get_visible_lines_count()`, sets `_visible_indices` / `_filtered_indices`. Falta el
"aplicar filtro en lote" + que el editor esconda/muestre filas, y el wiring del
`FilterService` (nivel app) al StateManager V2.
