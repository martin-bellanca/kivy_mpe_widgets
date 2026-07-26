# Inc 6 — Búsqueda (+ guardar) (doc vivo de seguimiento)

**Estado:** ✅ **COMPLETO** (S1–S4 hechos y verificados en GUI). **Última
actualización:** 2026-07-26.

Objetivo: implementar la búsqueda real (hoy `Ctrl+B`/`on_search` sólo despachan el
evento; `_on_search_event` es un TODO), separando el widget de filtro del de
búsqueda, con resaltado de coincidencias y navegación por teclado sensible al modo
(visualización/edición). De paso, atajo para guardar (`Ctrl+S`).

---

## Hallazgos del relevamiento

- **Diseño original** (`docs/MDDocumentEditor_V2_Arquitectura.md` §4.7 "Búsqueda —
  Navegar a Coincidencia"): buscar es saltar a la próxima línea que contiene el
  texto (activarla + scrollear), mismo mecanismo que un click. Se amplía acá con
  resaltado + comportamiento por modo (decisión del usuario).
- **Groundwork sin usar** en el StateManager: `LineState.matched_search` (bool) y
  `_search_matches` (set), ya mantenidos correctamente al insertar/borrar/mover
  líneas (reindexado, `_rebuild_index_sets`). Se van a usar acá.
- **Pipeline de render de texto**: `MDTextLabel.update()` hace
  `self.text = self._translate.translate(self.md_text)` (label con `markup=True`,
  Kivy soporta `[color]`/`[b]`/`[u]`/etc. — BBCode-like). El resaltado se aplica
  post-traducción, sobre `label.text` (no sobre `md_text`), para no interferir con
  el traductor markdown→markup.
- **Kivy NO tiene tag de fondo de texto** (confirmado por el usuario) — de ahí que
  el resaltado sea de **texto** (color+negrita+subrayado), no de fondo.
- **Widgets de input**: `InputSearch` (texto + lupa, con `on_search`/`text`) ya
  existe en `wg_inputs/inputs.py`, **sin usar** en ningún lado — sirve tal cual para
  la búsqueda. `InputFilter` no existe: se extrae de `InputSearchOrFilter` (texto +
  toggle padres + toggle filtro), que se deja de usar en el app (queda en la
  librería, intacto, por si algo más lo usa).
- **Guardar**: `KVMarkdownEditorApp.save_file()` ya existe y funciona (delega a
  `project_manager.save_file()`); hoy sólo lo dispara el ícono de guardar de la fila
  de un archivo modificado en la lista (`FileListView`).

---

## Diseño (aprobado)

### Resaltado — estilo elegido
**Color + negrita + subrayado** sobre la palabra encontrada (case-insensitive,
mismo criterio de substring que el Filtro). Se envuelve la coincidencia en
`[color=#RRGGBB][b][u]...[/u][/b][/color]` dentro de `label.text` (ya traducido),
con un split **tag-aware** (no tocar el contenido de tags `[...]` existentes, sólo
los segmentos de texto plano) para no romper el markup del renderer de markdown.

### Filtro + Búsqueda separados (S2)
Dos widgets, dos filas en la barra lateral (cada uno con su propio texto):
- **`InputFilter`** (nuevo, extraído de `InputSearchOrFilter`): toggle padres +
  texto + toggle filtro. Mismo comportamiento que hoy.
- **`InputSearch`** (ya existe, se reusa): texto + lupa.

Permite buscar **sobre** un filtro ya aplicado (la búsqueda saltea líneas ocultas,
igual que la navegación de Inc 5).

Cadena de Tab (Inc 5 F2) se extiende: **editor → filtro → búsqueda → árbol → lista**
(y vuelve). Hay que revisar/actualizar el coordinador de foco (F1) y los atajos F4
que usaban `search_filter_bar` (Ctrl+F/Ctrl+P ahora contra `filter_bar`).

### Case-sensitive en la búsqueda (agregado durante S2)
`InputSearch` suma un tercer elemento: **`ToggleIcon` (`case_sensitive_toggle`,
ícono `case-sensitive-alt` — el "Aa" clásico) antes del cuadro de texto**, con la
propiedad `case_sensitive_state` ('toggled'/'untoggled'). Sólo agrega el control de
UI en S2; S3/S4 deben leer este estado para decidir si el matching de búsqueda es
case-sensitive o case-insensitive (el Filtro sigue siendo siempre case-insensitive,
sin cambios).

### S3 — implementación
- `DocumentStateManager.set_search_match(index, value)` / `get_search_matches()`:
  análogos a `set_visibility`/`get_visible_indices`. Necesarios porque el handler
  `_on_line_state_matched_search` sólo re-emite el evento consolidado, NO mantiene
  `_search_matches` por su cuenta (a diferencia de `set_visibility`, que sí
  actualiza `_visible_indices`/`_filtered_indices` directamente).
- Editor: `apply_search_highlight(needle, case_sensitive=False)` — recorre las
  líneas, marca `matched_search` y refresca el label de cada una
  (`_refresh_line_label`); `clear_search_highlight()` limpia todo.
- `_highlight_matches(markup_text, needle, case_sensitive)`: split tag-aware con
  `re.split(r'(\[[^\]]*\])', ...)` — sólo envuelve los segmentos de texto plano
  (pares), nunca el contenido de un tag `[...]` existente (evita romper
  `[b]`/`[i]`/`[ref=...]` del traductor markdown→Kivy). Envuelve con
  `[color=#FF5722][b][u]...[/u][/b][/color]` (color fijo, no depende del tema —
  mismo criterio que `_FOCUS_RGBA` de Inc 5 F1).
- **Guard importante:** `MDSeparatorLabel` (líneas `---`) es un `Widget` sin
  `.text` (no es `Label`) — `_refresh_line_label` chequea `hasattr(w.label,
  'text')` antes de tocarlo, si no una búsqueda que matchee un separador reventaba.
- Wiring mínimo para poder verlo: `_on_search_event` (app) llama
  `apply_search_highlight(text, case_sensitive=...)` leyendo el nuevo toggle. Sin
  navegación todavía (eso es S4): sólo resalta.

### Ctrl+B / Ctrl+Shift+B — comportamiento por MODO
- **Visualización**: selecciona (activa + scrollea) la próxima/anterior línea con
  coincidencia (wrap-around). Como el diseño original.
- **Edición**: mueve el **cursor** a la próxima/anterior coincidencia. Primero
  busca dentro de lo que queda de la línea actual (después/antes del cursor); si no
  hay más ahí, salta a la próxima/anterior línea con coincidencia y entra en
  edición con el cursor al **inicio** de la coincidencia encontrada.
- Repetir cicla por todas las coincidencias (wrap-around). Sin coincidencias/texto
  vacío → aviso en log, sin mover nada.

### Ctrl+S — guardar
Llama a `self.save_file()` (ya existe), mismo try/except que usa hoy
`_on_save_file`. Funciona desde cualquier panel (atajo global, como los de F4).

---

## Plan por fases

| Fase | Qué | Estado |
|---|---|---|
| S1 ✅ | **Ctrl+S** guarda el archivo actual, desde cualquier panel | ✅ verificado en GUI |
| S2 ✅ | Separar **`InputFilter`** (extendido con `include_parents_toggle`) / **`InputSearch`** (reusado); actualizar UI builder, todas las refs del app, cadena de Tab (F2), coordinador de foco (F1) | ✅ verificado en GUI |
| S3 ✅ | **Resaltado** de coincidencias (color+negrita+subrayado) sobre `label.text`, tag-aware; usa `matched_search`/`_search_matches` del StateManager | ✅ verificado en GUI |
| S4 ✅ | **Ctrl+B / Ctrl+Shift+B** con comportamiento por modo (visualización: seleccionar línea; edición: mover cursor) | ✅ verificado en GUI |

### S4 — implementación
- `DocumentStateManager.next_search_match_index(from_index, direction)`: análogo a
  `find_title_index`/`next_visible_index` pero **con wrap-around** (necesario para
  ciclar por las coincidencias). Si `from_index` es la única línea con match, se
  devuelve a sí misma.
- Editor: `search(text, case_sensitive, direction)` — punto de entrada único
  (recalcula el resaltado + navega según `_is_editing()`):
  - Visualización → `_search_select_next_line(direction)`: activa + scrollea a la
    próxima/anterior línea con match (como `_go_to_title`).
  - Edición → `_search_move_cursor(direction, needle, case_sensitive)`: busca
    primero en lo que queda de la línea actual (`_find_in_text`, desde/hasta el
    cursor, SIN re-matchear la posición actual — arranca en `cursor_col+1` /
    termina en `cursor_col`); si no hay, salta a la próxima/anterior línea con
    match (`next_search_match_index`) y entra en edición con el cursor al inicio
    de la coincidencia (`edit_line(target, cursor_col=col)`). Si la línea destino
    es la misma activa (única coincidencia), sólo reposiciona el cursor sin pasar
    por `edit_line` (evita depender de su comportamiento re-entrante).
- App: `_on_search_event` (click/lupa) y `Ctrl+B` llaman `search(..., direction=1)`;
  `Ctrl+Shift+B` llama `search(..., direction=-1)` (directo, sin pasar por el
  evento `on_search`, que no lleva dirección).
- Verificado en Python puro (sin Kivy): `next_search_match_index` y el estático
  `_find_in_text` (éste se pudo probar como `@staticmethod` sobre la clase, sin
  instanciar el widget).

---

## Notas de entorno (para delegación/tests)
- **Codex sin cuota** (OpenAI usage limit) hasta ~**2026-08-05**. Hasta entonces,
  hacer con el modelo principal o el subagente `implementador` (Sonnet).
- **`pytest` NO está en el venv `.env314`.** Los tests headless se corren con un
  runner propio: importar el módulo de test y llamar cada `test_*`.
