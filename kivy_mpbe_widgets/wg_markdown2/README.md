# wg_markdown2 — Editor de Markdown V2 (Kivy)

**Última actualización:** 2026-10-12
**Estado:** ver el ledger de la app (`docs_gestion/bugs_hallazgos_pendientes_conocidos.md`).

Reescritura V2 del componente editor de `wg_markdown`. La V1 usaba un `RecycleView`
genérico que era complejo y no se adaptaba a las necesidades del proyecto; la V2 se
comporta como un **editor de texto real** (navegación con teclado, edición inline con
render en vivo, selección múltiple) sobre una arquitectura de **estado centralizado**.

> El reciclado propio de widgets es un objetivo **futuro** (Inc 6), no algo ya hecho:
> hoy todas las líneas se realizan dentro de un `BoxLayout`.

---

## Arquitectura (estado real)

Patrón: **estado centralizado + widgets que observan su estado**.

```
MDDocumentEditor (ScrollView · FocusBehavior)
    │  crea una fila por línea
    ├── BoxLayout (doc_lines_layout)
    │       └── MDDocumentLine × n   ← fila liviana, observa su LineState
    │               └── BaseMDLabel  (render markdown)  + MDLineTextInput (en edición)
    │  única fuente de verdad
    └── DocumentStateManager
            └── LineState × n         ← EventDispatcher mutable (active/editing/selected/…)
                    └── MDLine        (helpers_mpbe · compartido → editar persiste)
```

| Componente | Archivo | Rol |
|---|---|---|
| `MDDocumentEditor` | `widgets/md_document_editor.py` | Coordinador. Carga el documento, teclado a nivel `Window`, activación y edición. |
| `MDDocumentLine` | `widgets/md_document_line.py` | Fila por línea, atada a su `LineState`. Render, hover (líneas azules) y selección (verde). |
| `DocumentStateManager` | `core/state_manager.py` | Única fuente de verdad. Un `LineState` por `MDLine`, geometría y operaciones (activate/select/insert/remove/move/update_line_text). |
| `LineState` | `core/line_state.py` | Estado **mutable** de una línea (`EventDispatcher`); dispara eventos al cambiar. |
| `MDLineTextInput` | `widgets/md_inputs.py` | `TextInput` con atajos, reusado en la edición. |
| Gráficos | `kivy_mpbe_widgets/graphics/` (`GHotlightItem`, `GSelectItem`) | Hover = 2 líneas azules; selección = relleno verde animado. |

> **Nota:** `LineState` **no es inmutable** (a diferencia del diseño original) y
> **no existe** una clase `DocumentOperations`: sus operaciones viven dentro de
> `DocumentStateManager`.

---

## Estado del roadmap

**Etapa II — edición (COMPLETA):** Inc 0 (render bound) · 1 (hover + selección) ·
2 (edición inline) · 3a (navegación) · 3b (edición por teclado) · 3c (estructural) ·
3d (navegación por títulos) · 3e (selección múltiple + acciones de bloque).

**Etapa III — pendiente:** Inc 4 (Undo/Redo + Filtros — próximo) · 5 (foco de la App) ·
6 (reciclado propio) · 7 (deuda técnica) · 8 (componentes especiales: tablas/mermaid/código).

---

## Cómo correr y verificar

La app se ejecuta desde `kv_markdown_editor/kv_markdown_start_v2.py` (venv `.env314`,
`PYTHONPATH` en la raíz de la app). **La verificación funcional la hace el usuario en
la GUI** — este entorno no puede instanciar los widgets headless (Kivy necesita
display). Sí se puede verificar que los módulos **importan** sin error:

```bash
APP=/mnt/.../kv_markdown_editor_prj_v2
PYTHONPATH="$APP" KIVY_NO_ARGS=1 "$APP/.env314/bin/python" -c \
  "import os; os.environ['KIVY_NO_CONSOLELOG']='1'; \
   import kivy_mpbe_widgets.wg_markdown2.widgets.md_document_editor; print('OK')"
```

---

## Documentación

En `docs/` (Mermaid; VS Code con *Markdown Preview Mermaid Support* o GitHub):

- **`arquitectura.md`** — documento **vivo**: clases, estados de línea, secuencia de
  edición y roadmap. Se actualiza en cada incremento.
- **`tabla_eventos.md`** — spec de todas las combinaciones de teclado/mouse con estado.
- **`ref_MDDocumentLineEditor.md`** — diagrama del stack de edición viejo (piezas reusables).
- **`MDDocumentEditor_V2_Arquitectura.md`** — diseño original (rotulado como parcialmente
  desactualizado; ver `arquitectura.md` para el estado al día).
- Fuentes de diseño: `Tablas de Eventos.ods`, `*.uxf` (UMLet).

Orientación del proyecto: `HANDOFF.md` en la raíz de la app. **Estado, pendientes y
seguimiento de incrementos:** el ledger `docs_gestion/bugs_hallazgos_pendientes_conocidos.md` del repo de la app (`kv_markdown_editor_prj_v2`).
Manual de atajos para el usuario final: `docs_usuarios/teclas_rapidas.md`, en el repo de la app.
