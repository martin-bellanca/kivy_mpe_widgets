# Hallazgos, bugs y pendientes — chequeo del proyecto

**Origen:** revisión completa del módulo `wg_markdown2` (core + widgets + gráficos)
e integración en la app, previa al Inc 3b. **Fecha del chequeo:** 2026-07-03.
**Documento de seguimiento:** acá se registran bugs/hallazgos/deuda técnica con su
estado. Actualizar al corregir o al descubrir nuevos.

**Leyenda:** ✅ corregido · ⬜ pendiente (con incremento sugerido)

---

## Corregidos (2026-07-03)

### ✅ 1. Binds del StateManager a LineState eran no-ops silenciosos
- **Dónde:** `core/state_manager.py` (`_load_document` y `insert_line`).
- **Qué:** se usaba `bind(on_active=...)` para **propiedades** de Kivy. `bind(on_x=...)`
  sólo aplica a *eventos registrados*; para propiedades es `bind(x=...)`. Kivy ignora
  en silencio los `on_*` inexistentes (verificado empíricamente). De los 9 binds sólo
  funcionaba `on_type_changed`; todos los handlers `_on_line_state_*` eran código
  muerto y el flujo "LineState → StateManager re-emite `on_line_state_changed`" no
  operaba.
- **Fix:** binds por nombre de propiedad (`active=...`, `selected=...`, etc.). Las
  firmas `(instance, value)` ya coincidían. Verificado con smoke test headless:
  cambios directos de propiedad ahora re-emiten `on_line_state_changed`.

### ✅ 2. `widget_type` nunca se inicializaba según el tipo de línea
- **Dónde:** `core/line_state.py` (`__init__`), `widgets/md_document_line.py`.
- **Qué:** `_widget_type` nacía siempre `MDTextLabel` y `LineState.update_type()` no
  se llamaba desde ningún lado → TODAS las filas se creaban como `MDTextLabel`
  (`WIDGETS_LABELS` sin uso; separadores como texto "---"). Además, al editar,
  `_on_editor_text` llamaba `md_line.update_type()` directo (no el del LineState),
  con lo que `on_type_changed` nunca disparaba y el label no cambiaba de clase al
  cambiar el tipo tipeando.
- **Fix:** `LineState.__init__` inicializa `_widget_type` desde `WIDGETS_LABELS` según
  `md_line.type`; la edición (texto y Escape) pasa por `line_state.update_type()`; y
  `MDDocumentLine` bindea `on_type_changed` y reemplaza el label en vivo (conservando
  posición y z-order bajo el editor).
- **Descubierto al implementar:** ver pendientes 12 y 13 (labels stub).

### ✅ 3. Fuga de binds de `Window.mouse_pos` (hover) al repoblar
- **Dónde:** `graphics/items_graphics.py` (`GHotlightItem`),
  `widgets/md_document_line.py`, `widgets/md_document_editor.py`.
- **Qué:** cada fila bindeaba `Window.mouse_pos` y nunca se desbindeaba. Al abrir otro
  archivo los binds quedaban vivos: cada movimiento del mouse recorría los hotlight de
  todos los documentos abiertos en la sesión (CPU creciente + callbacks sobre widgets
  muertos).
- **Fix:** `GHotlightItem.release()` (desbindea Window y pos/size), `MDDocumentLine.release()`
  (hotlight + `Window.on_key_down` de edición + binds al LineState) y
  `MDDocumentEditor._release_line_widgets()` llamado desde `initialize_document` y
  `populate_md_lines`.

### ✅ 4. App: `NameError` en primera ejecución (sin sesión previa)
- **Dónde:** `kv_markdown_editor_main_rv_v2.py` (`on_start`).
- **Qué:** `except FileNotFoundError:` sin `as e`, pero el mensaje de log usaba `{e}`.
- **Fix:** `except FileNotFoundError as e:`.

### ✅ 5. Referencias colgadas al repoblar el documento
- **Dónde:** `widgets/md_document_editor.py` (`populate_md_lines`).
- **Qué:** no reseteaba `active_line_widget` (quedaba apuntando a una fila del
  documento anterior; `get_active_line_index()` mentía) ni `_kbd_active`.
- **Fix:** `_release_line_widgets()` resetea `active_line_widget`; `populate_md_lines`
  resetea `_kbd_active = False` (el teclado se re-activa al activar una línea del
  documento nuevo).

### ✅ 6. `LineState.update_type()` crasheaba con `md_line=None`
- **Dónde:** `core/line_state.py`.
- **Qué:** al guard le faltaba el `return`; seguía y hacía `self.md_line.update_type()`
  → `AttributeError`. Latente (no se llamaba, ver #2).
- **Fix:** `return None` temprano.

### ✅ 11a. Imports basura en `md_document_editor.py`
- **Qué:** `from pygments.unistring import No` (autocompletado accidental) y
  `from logging import ERROR` sin uso. Eliminados.

---

## Pendientes

### ⬜ 7. Geometría del StateManager desconectada de la realidad → **Inc 6**
- `state.height` queda en la estimación inicial (`_estimate_line_height`); nadie llama
  `update_line_height` cuando el label real cambia de altura. `y_position`,
  `total_height` y `get_visible_in_viewport()` — la base del reciclado propio —
  devuelven valores irreales. Hoy no afecta (el BoxLayout mide solo).
- **Acción:** cablear la altura real de `MDDocumentLine` al estado (ya bindea
  `label.height`; falta propagar a `state_manager.update_line_height`) antes o al
  comenzar el Inc 6.
- **Referencia:** hay código de reciclado viejo (no usado) conservado a propósito
  como consulta para el Inc 6: `core/recycle_box_layout.py`,
  `core/list_box_layout-VIEJA.py` y `widgets/md_line_editors(recycle).py`. Ver la
  nota "Referencias para el Inc 6" en `arquitectura.md`.

### ✅ 8. `move_line` no reindexaba los sets intermedios (Inc 3c.0)
- `move_line` ahora reconstruye los sets desde los flags de cada LineState
  (`_rebuild_index_sets`), a prueba del corrimiento de índices de las líneas
  intermedias. Verificado: selección múltiple sobrevive al move.

### ✅ 9. El editor no escuchaba los eventos estructurales (Inc 3c.0)
- El editor bindea `on_line_added/removed/moved` y mantiene filas + BoxLayout en
  sync (`_on_line_added/removed/moved`); `_line_widgets` pasó de dict a lista;
  `MDDocumentLine.index` sigue a `line_state.index`.

### ✅ 10. La edición ruteaba fuera del StateManager (Inc 3c.0)
- El tipeo en vivo y el Escape pasan por `state_manager.update_line_text`
  (embudo único, callback `on_edit_text`); `update_line_text` rutea por
  `LineState.update_type()` para disparar `on_type_changed`.

### ✅ A. MDDocument sin API estructural; el StateManager orquesta (Inc 3c.0)
- Había **dos colecciones paralelas**: `md_document._md_lines` (guardable) y
  `state_manager._line_states`; las operaciones estructurales sólo tocaban la
  segunda → data loss al guardar. Además la API estructural de MDDocument estaba
  muerta y buggy.
- **Resuelto:** se removió la API estructural de MDDocument (queda como capa de
  lectura/escritura); `insert_line/remove_line/move_line` del StateManager
  sincronizan `md_document._md_lines` + links + num_line (`_sync_md_lines`).
  Verificado: split/insert/remove/move dejan el documento guardable y coherente.
- **Pendiente derivado:** la navegación por títulos (que usa `MDLine.prev/next`)
  se reimplementará sobre el orden del StateManager en **Inc 3d**.

### ⬜ 11b. Menores / limpieza
- `md_inputs.py`: el kv declara `<MDLineTextInput@TextInput>` como *dynamic class*
  duplicando la clase Python homónima (frágil; `multiline` definido en ambos lados).
- `md_document_editor.load_document()`: camino muerto y roto (llama
  `state_manager._load_document(md_lines)` con un argumento que ya no existe).
  Unificar con `populate_md_lines` o eliminar. (Ya anotado en arquitectura.md.)
- `__repr__` del editor nunca sale de "initializing..." vía `populate_md_lines`
  porque `self.md_document` sólo se setea en el camino muerto `load_document()`.
- Hover puede activarse en filas scrolleadas fuera del viewport (colisión por
  coordenadas de ventana; el stencil del ScrollView oculta el dibujo, pero el estado
  `hotlight` cambia). Se resuelve naturalmente con el reciclado (Inc 6).

### ⬜ 14. El cursor de teclado de la lista de archivos usa la SELECCIÓN → **cursor propio**
- **Dónde:** `wg_recycle_list_view/recycle_list_view.py` (`_move_selection_to`, Inc 5 F3).
- **Qué:** la navegación con flechas mueve la **selección** real del item (verde) como si
  fuera un cursor. Debería tener un **cursor propio**, visualmente distinto: un color
  **más claro** que el de la selección y **sin ningún hot-icon** (renombrar/duplicar/
  borrar/guardar). Hoy, como reusa la selección, hay que limpiar los botones del hotlight
  a mano (`_clear_hotlight_buttons`) y el "cursor" se confunde con lo seleccionado.
- **Acción:** agregar un estado `cursor` propio al item (flag en los datos + gráfico
  claro), dejar la selección sólo para lo confirmado con Enter/click, y quitar los
  workarounds que hoy compensan el solapamiento.

### ✅ Abrir un archivo VACÍO reventaba (helpers_mpbe)
- `MDDocument.load_doc` hacía `self._md_lines[0].num_line = 1` sin verificar que hubiera
  líneas → `list index out of range` con cualquier archivo vacío; y el `except` repetía
  la misma línea, enmascarando el error original.
- **Fix:** guard `if self._md_lines:` y `except` que ya no re-explota (`return False`).
  Verificado: vacío → abre con 0 líneas; normal → sin regresión; inexistente → False.

### ⬜ 12. `MDTableLabel` no es instanciable desde las filas → **portar label**
- `md_labels.py`: su `__init__` sólo recibe `html_table` (no `md_text`) → `TypeError`
  al usarlo como los demás labels (verificado). Mientras tanto `WIDGETS_LABELS` mapea
  `TABLE → MDTextLabel` (mismo aspecto que antes del fix #2).
- **Acción:** portar/adaptar el label de tablas y restaurar el mapeo.

### ⬜ 13. `MDHeadLabel` era un stub sin render → **mejora visual pendiente**
- Era `Label + BaseMDLabel` con `pass`: no traducía markdown (mostraba texto vacío) y
  un cambio de `md_text` crasheaba (`update()` abstracto). Se lo hizo heredar de
  `MDTextLabel` (funcional, renderiza como texto). Falta el diseño real ("resaltar
  fondo" del head title).
