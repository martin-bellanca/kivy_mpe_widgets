# Inc 5 — Control del foco de la App (doc vivo de seguimiento)

**Estado:** ✅ **COMPLETO** (F1–F5 hechos y verificados en GUI). **Última actualización:**
2026-07-24. Sigue el **Inc 6 (Búsqueda)**.

Objetivo: coordinar el foco entre los paneles (árbol de carpetas, lista de archivos,
editor) y la barra de filtro, de modo que **solo un panel responda al teclado a la vez**,
con navegación por Tab y atajos globales.

---

## Propuesta adoptada (Propuesta 2)

- **Tab** navega entre widgets en orden:
  `editor → barra de filtro (btn padres → text input → btn filtrar → btn buscar) →
  árbol de directorios → lista de archivos` (y vuelve).
- **En el editor, Tab indenta si hay bloque seleccionado; si no, mueve el foco**
  (el handler de indent ya está gateado por `self._selected_set`, así que el conflicto
  es chico). Ídem Shift+Tab (desindenta / foco previo).
- **Ctrl+Tab → siempre al editor.**
- **Atajos globales** (a nivel Window, el app hoy NO tiene ninguno):
  - **Ctrl+N / Ctrl+O / Ctrl+H** → nuevo proyecto / abrir / ayuda (sacados del Tab).
  - **Ctrl+F** → aplica/saca el filtro.
  - **Ctrl+P** → muestra/esconde los títulos padre.
  - **Ctrl+B** → aplica la búsqueda → **DIFERIDO al nuevo Inc 6** (la búsqueda no está
    implementada; `_on_search_event` es un TODO).
- **Sacar de la UI los 3 botones de debug** (`build_debug_buttons`: btn_mdline1,
  btn_mdline, btn_mdtitle).

**Sin conflictos de atajos:** el editor usa Ctrl+C/X/V/D/Z/Y/T/L/Espacio/Home/End/↑↓;
los nuevos (N/O/H/F/P/B) no chocan. (La Propuesta 1 chocaba en Ctrl+D y Ctrl+L.)

### Reordenamiento del roadmap (por diferir Búsqueda)
Búsqueda pasa a ser el **nuevo Inc 6**; se corren: reciclado 6→7, deuda 7→8,
especiales 8→9. (Reflejar en `HANDOFF.md` al documentar.)

---

## Hallazgos del relevamiento (clave para F1)

- El proyecto tiene su sistema de foco en `kivy_mpbe_widgets/base_widgets.py`:
  **`FocusedWidget(FocusBehavior, ThemeWidget)`** con `actual_focus` (global) y
  `focus_next`/`focus_previous`. `FrameFocused` agrega el marco de foco (`GFocus`).
  El árbol (`FileTreePanel(FrameFocused)`) y la barra de filtro lo usan.
- El **editor `MDDocumentEditor` también hereda `FocusBehavior` de Kivy** → comparte el
  mismo mecanismo de foco. **Kivy permite un solo foco a la vez** → cuando otro panel
  gana foco, el editor se des-enfoca solo (coordinación casi gratis).
- Hoy `_kbd_active` se prende al activar línea (`activate_line`, `extend_selection_to`,
  `_on_line_edit_move_line`) y **nunca se apaga** salvo en `populate_md_lines`. El editor
  NO usa su `focus` de Kivy para el teclado; todo va por el handler a nivel Window
  (`_on_window_key_down`), gateado por `_kbd_active` y `not _is_editing()`.
- Hay un Tab-traversal **comentado** en `base_widgets.py` (keycode 9 →
  `get_focus_next()/previous()` → `ne.focus=True`) — referencia para F2.
- La **lista de archivos** (`FileListView`, `wg_lists/`) probablemente **no** tiene
  navegación por teclado (hay un `keyboard_on_key_down` comentado). El usuario pidió
  agregarla en el código del widget (F3).

---

## Plan por fases

| Fase | Qué | Verificación |
|---|---|---|
| **F1** ✅ | Coordinador de foco base: el editor expone `deactivate_keyboard()` + marco de foco; gana foco (click/Tab) → `_kbd_active=True`. Coordinador en el app bindea el foco de **todos** los focusables (input de filtro + toggles/botones, árbol, lista) → apagan el editor. | ✅ verificado en GUI |
| **F2** ✅ | Cadena de Tab `focus_next`/`focus_previous`: **editor → input filtro → árbol → lista** (wrap). Toggles/buscar NO son focusables (ToggleIcon/ClickIcon sin FocusBehavior) → fuera del Tab, se usan por mouse/atajos. Tab en editor: indenta si hay bloque **múltiple** (línea activa sola NO cuenta), si no mueve foco (a nivel Window, anda con o sin foco de Kivy). `keyboard_on_key_down` consume Tab para evitar doble efecto. `write_tab=False` en el input. | ✅ verificado en GUI |
| **F3** ✅ | Navegación por teclado de la **lista de archivos** (`RecycleListView._on_keyboard_down`): ↑/↓ mueven la selección **sin abrir** (por datos, a prueba del reciclado) + scroll propio; **Enter** abre. Gateado por `self.focus`. | ✅ verificado en GUI |
| **F4** ✅ | Handler global a nivel Window en el app: Ctrl+Tab→editor, Ctrl+F (filtro), Ctrl+P (padres), Ctrl+O (abrir), Ctrl+B (búsqueda→Inc 6), Ctrl+N/Ctrl+H (stubs). Tras cada atajo el foco vuelve al editor (Tab sigue andando). El editor ignora Tab con Ctrl. | ✅ verificado en GUI |
| **F5** ✅ | Limpieza: sacar botones de proyecto del Tab (`is_focusable=False`), borrar los 3 de debug (código + UI), actualizar `HANDOFF.md` (roadmap corrido: Búsqueda = nuevo Inc 6). | ✅ hecho |

> **Inc 5 (Control del foco de la App) COMPLETO.** Sigue el **Inc 6 (Búsqueda)**.

**F3 — detalle:**
- `_on_keyboard_down` (estaba vacío: `pass` + 47 líneas comentadas) + helpers
  `_move_selection_to`, `_scroll_to_index` (cálculo propio: `goto_view` del layout
  manager no mueve el RecycleView) y `_clear_hotlight_buttons`.
- **3 bugs preexistentes** que la navegación por teclado destapó y se corrigieron:
  1. `data_items.refresh_view_attrs` creaba y agregaba un `ClickIcon` de guardar en
     CADA refresh (guard `and not self.btn_save` estaba comentado) → se acumulaban
     botones hasta tapar el renglón.
  2. Los botones de acción del hotlight son instancias ÚNICAS: al reciclar los items
     quedaban sobre la fila equivocada (parecían "saltar al azar").
  3. `on_touch_up` saltea `unselect_item` si el item previo no está realizado
     (`if self._item_selected:`) → quedaba una selección fantasma en los datos.
     Se limpia ahora en `select_item`.
- De paso, se corrigió un bug de **`helpers_mpbe`**: abrir un archivo VACÍO reventaba
  (`MDDocument.load_doc` indexaba `_md_lines[0]` sin verificar que hubiera líneas).

> **Pendiente (anotado en `hallazgos_pendientes.md` #14):** el cursor de teclado reusa
> la **selección**; debería tener un **cursor propio** (color más claro que la selección
> y sin hot-icons). Al separarlos se pueden quitar los workarounds actuales.

**F4 — detalle:**
- Handler `_on_window_key_down` en el app (antes no había ninguno a nivel Window).
  Todos los atajos usan Ctrl; los toggles se accionan por el **widget** del toggle
  (`filter_toggle`/`include_parents_toggle`), así el botón cambia de estado y dispara
  sus handlers. Al terminar, `doc_editor.focus = True` (si no, se perdía el foco y el
  Tab dejaba de funcionar).
- Editor: el branch de Tab ignora `Ctrl` (`'ctrl' not in mods`) para no pisar Ctrl+Tab.
- **Cableados aunque no estén implementados** (para que anden apenas existan): Ctrl+N /
  Ctrl+H → stubs `_on_new_prj`/`_on_help` (log de aviso), y se bindeó `on_click` de los
  botones de nuevo/ayuda a esos mismos handlers (antes no tenían acción). Ctrl+B dispara
  `on_search` (la búsqueda en sí es Inc 6).

**F5 — detalle:**
- `ui_builder_v2.py`: se eliminó `build_debug_buttons()` y el parámetro
  `include_debug_buttons` de `build_complete_ui()` (import `ClickButton` sin uso
  también se sacó); los botones de proyecto (`btn_new_prj`/`btn_open_prj`/`btn_help`)
  quedan `is_focusable = False` (se accionan por mouse o Ctrl+N/O/H, no por Tab).
- App: se sacó el bind y los 3 handlers de debug (`_on_btn_mdline1_test`,
  `_on_btn_mdline_test`, `_on_btn_mdtitle_test`) y la llamada con
  `include_debug_buttons=True`.
- `HANDOFF.md`: Inc 4 e Inc 5 marcados completos; roadmap reordenado (Búsqueda = Inc 6,
  reciclado→7, deuda→8, especiales→9).

---

## F1 — diseño detallado (histórico, ya implementado)

**Editor** (`widgets/md_document_editor.py`):
1. Bindear `self.focus` (Kivy) → al **ganar** foco: `_kbd_active=True` + mostrar marco.
2. Método `deactivate_keyboard()`: `_kbd_active=False` + ocultar marco. Lo llama el
   coordinador.
3. Marco de foco visual (borde) cuando el editor está activo.

**App** (`kv_markdown_editor/kv_markdown_editor_main_rv_v2.py`):
4. Bindear el `focus` del **árbol** y del **input de filtro** → al ganar foco, llamar
   `editor.deactivate_keyboard()`. (La lista se suma en F3.)

**Clave / por qué así (no `_kbd_active = self.focus` directo):** al editar, el foco pasa
al `TextInput` inline; al salir con Escape no queda ningún widget con foco → si
`_kbd_active` siguiera al foco, las flechas se romperían tras Escape (bug ya resuelto en
el pasado). Bindeando **solo los otros paneles** para apagar, la edición no se afecta.
NO bindear el input inline del editor (es "parte del editor").

---

## Notas de entorno (para delegación/tests)
- **Codex sin cuota** (OpenAI usage limit) hasta ~**2026-08-05**. Hasta entonces, hacer
  con el modelo principal o el subagente `implementador` (Sonnet).
- **`pytest` NO está en el venv `.env314`.** Los tests headless se corren con un runner
  propio: importar el módulo de test y llamar cada `test_*` (ver cómo se hizo en A1/B3).
