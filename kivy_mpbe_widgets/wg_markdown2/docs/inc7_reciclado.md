# Inc 7 — Sistema de reciclado propio (doc vivo de seguimiento)

**Estado:** ✅ **plan aceptado**. **R1 es lo próximo a codificar** (sin código
tocado todavía — hoy fue sólo relevamiento + propuesta). **Última actualización:**
2026-07-26.

Objetivo: que el editor sólo **realice** (instancie `MDDocumentLine` completo) las
líneas dentro del viewport ± buffer, en vez de todas las líneas del documento. Hoy
todas se realizan siempre — con documentos muy grandes pesa (cada fila liga
`Window.mouse_pos` para el hover). Es la fase más invasiva del roadmap.

> Nota histórica: `arquitectura.md`/`hallazgos_pendientes.md` todavía llaman a esto
> "Inc 6" en algunos lugares (quedaron desactualizados tras el reorden del
> 2026-07-24, cuando Búsqueda pasó a ser el nuevo Inc 6). Actualizar esas
> referencias en R5.

---

## Diagnóstico (relevamiento previo a la propuesta)

**Groundwork ya listo:**
- `DocumentStateManager.get_visible_in_viewport(scroll_y, viewport_height)` ya está
  bien implementado: usa `y_position`/`height` reales de cada `LineState` y respeta
  `_visible_indices` — una línea filtrada (Inc 4) nunca "aparece" para reciclado,
  queda integrado gratis.
- `update_line_height(index, height)` existe y recalcula toda la geometría
  correctamente, pero **nadie lo llama todavía** (`state.height` sigue en la
  estimación inicial de `_estimate_line_height` — bug #7 de
  `hallazgos_pendientes.md`).
- `get_line_widget(index)` ya es el **único punto de acceso** a widgets de línea
  (convención mantenida a propósito desde Inc 0, pensada exactamente para esto).
- `MDDocumentEditor._on_scroll` / `_on_size_changed` **ya llaman**
  `_refresh_visible_widgets()` — hoy es un no-op con el TODO explícito ("Inc 0:
  todas las filas viven en el BoxLayout... usar
  `state_manager.get_visible_in_viewport(...)` para reciclar sólo las visibles").
- Hay 3 archivos de referencia vieja conservados a propósito (ver nota en
  `arquitectura.md`): `core/recycle_box_layout.py`, `core/list_box_layout-VIEJA.py`,
  `widgets/md_line_editors(recycle).py`. Usan el widget viejo `MDDocumentLineEditor`
  (no el `MDDocumentLine` actual) — sirven como referencia **conceptual** (idea de
  pool + placeholders), no como código reusable directo.

**El punto delicado (nuevo, detectado en este relevamiento, no documentado antes):**
con Undo/Filtro/Búsqueda ya construidos (Inc 4/6), hay lugares que hoy **iteran
TODAS las líneas del documento asumiendo que todas tienen widget realizado**:
- `MDDocumentEditor._resync_line_labels` (Undo, Inc 4 A2): recorre
  `self._line_widgets` completo.
- `MDDocumentEditor.apply_search_highlight` (Inc 6 S3): llama
  `get_line_widget(i)` para **cada** línea del documento.
- `apply_filter` (Inc 4 B1) sólo toca *estado* (`set_visibility` por línea) — no es
  un problema, es justamente el patrón correcto a imitar.

Bajo reciclado, `get_line_widget(i)` de una línea fuera de pantalla devolverá
`None`. Hoy esas funciones ya tolerarían eso (early-return), **pero** cuando esa
línea vuelva a entrar en pantalla, el widget reciclado (reusado para esa línea)
tiene que "recordar" que estaba resaltada por la búsqueda — el `needle`/
`case_sensitive` no vive en el `LineState` (sólo el flag `matched_search` bool), así
que el **editor** debe cachear el último término de búsqueda para poder reaplicar
el resaltado al reciclar una línea que matchea.

---

## Decisiones de diseño (propuesta aceptada)

1. **Geometría real primero.** Cablear `label.height` → `state_manager.
   update_line_height(index, h)` en `MDDocumentLine`. Sin esto ningún cálculo de
   viewport es confiable — es la base de todo lo demás (R1).
2. **`MDDocumentLine.rebind(new_line_state)`** — nuevo método que reutiliza un
   widget para OTRA línea. Los callbacks (`on_edit_nav`, `on_edit_text`, etc.) ya
   son genéricos (reciben `index` como parámetro en cada llamada, no están atados a
   una instancia de `line_state`) — así que `rebind` sólo necesita: desbindear el
   `LineState` viejo, bindear el nuevo, y refrescar label/tipo/selección/hover/
   altura/**resaltado de búsqueda** (con el needle cacheado en el editor, ver #6).
3. **Pool + placeholders** (idea rescatada de la referencia vieja, adaptada a
   `MDDocumentLine`): el `BoxLayout` sigue teniendo un hijo por línea del
   documento (mantiene el alto total y el scroll correctos sin recalcular todo),
   pero la mayoría son `Widget(height=h)` livianos; sólo las líneas dentro del
   viewport ± buffer son `MDDocumentLine` reales.
4. **La línea activa/en edición NUNCA se recicla** (mismo criterio que la
   referencia vieja) — se "pinea" fuera del pool aunque scrollee lejos del
   viewport.
5. **Buffer generoso: ~3 pantallas** (viewport + 1 pantalla arriba + 1 abajo), en
   vez de un umbral mágico por tamaño de documento. Con documentos chicos el
   comportamiento es idéntico al actual (todo entra en el buffer) — un solo code
   path, sin gate por tamaño.
6. **Operaciones "todas las líneas"** (Undo resync, Search highlight) pasan a un
   patrón: **el estado siempre se actualiza para todas las líneas** (barato, no
   toca widgets), **el widget sólo se toca si `get_line_widget(i)` no es `None`**.
   La reaparición correcta al reciclar la cubre el punto 2 (rebind reaplica el
   resaltado si `matched_search` y hay un needle cacheado en el editor).
7. **Acceso puntual a una línea fuera de pantalla** (p. ej. `activate_line`/
   `edit_line` llamados por Undo o navegación de títulos sobre una línea no
   realizada) necesita que `get_line_widget(index)` pase a **realizar bajo
   demanda** si hace falta (hoy sólo lee de la lista `_line_widgets`).

---

## Decisiones operativas (para arrancar)

- **Documento de prueba:** sintético, generado por script — varios miles de líneas
  variadas (títulos, texto, listas, tareas). Pendiente de generar al arrancar R1.
- **Buffer:** ~3 pantallas (viewport + 1 arriba + 1 abajo).

---

## Plan por fases

| Fase | Qué | Riesgo | Estado |
|---|---|---|---|
| **R1** | Cablear geometría real: `label.height` → `update_line_height`. Verificar que `total_height`/scroll siguen viéndose igual (sin cambio de comportamiento visible, sólo que ahora los números son reales). | Bajo | ⬜ próximo |
| **R2** | `MDDocumentLine.rebind()` + refactor de `__init__` para compartir código con él. Sin activar reciclado todavía — sólo el método, probado de forma aislada. | Medio | ⬜ |
| **R3** | Pool + placeholders: `_refresh_visible_widgets` real, usando `get_visible_in_viewport`. Activa/editing pineada. El corazón del incremento — se prueba primero con buffer MUY grande (efecto nulo, para validar que no rompe nada) y se achica gradualmente hasta ~3 pantallas. | **Alto** | ⬜ |
| **R4** | Adaptar los 3 puntos delicados: `_resync_line_labels`, `apply_search_highlight` (+ cachear needle/case_sensitive en el editor para reaplicar al reciclar), y `get_line_widget` con realización bajo demanda para accesos puntuales. | Alto | ⬜ |
| **R5** | Pulido + limpieza: borrar o marcar como histórico el código de referencia viejo (`recycle_box_layout.py`, `list_box_layout-VIEJA.py`, `md_line_editors(recycle).py`), actualizar `arquitectura.md`/`hallazgos_pendientes.md` (referencias "Inc 6" desactualizadas), doc de seguimiento (este archivo). | Bajo | ⬜ |

**Verificación:** cada fase se prueba en la GUI con el documento grande sintético,
confirmando que edición, selección, undo, filtro y búsqueda siguen comportándose
igual que hoy — el reciclado no debe cambiar ningún comportamiento visible, sólo el
rendimiento.

---

## Notas de entorno (para delegación/tests)
- **Codex**: revisar si recuperó cuota (estaba sin cuota hasta ~2026-08-05 por
  usage limit de OpenAI). R1/R2 (geometría, `rebind`) son buenos candidatos a
  delegar si hay cuota — lógica bien acotada y testeable headless.
- **`pytest` NO está en el venv `.env314`.** Los tests headless se corren con un
  runner propio: importar el módulo de test y llamar cada `test_*`.
- Instanciar widgets Kivy reales (no sólo importar el módulo) falla sin traceback
  en este entorno headless (necesita display real) — verificado en Inc 6 S3/S4.
  Para lógica pura (regex, cálculos de índices) se puede probar con
  `@staticmethod`/funciones puras sin tocar Kivy, o llamando el método directo
  sobre la clase sin instanciar.
