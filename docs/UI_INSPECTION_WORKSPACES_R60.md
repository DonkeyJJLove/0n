# UI inspection and independent workspaces — R60

The studio has two independent workspaces: **manual** for operator-led analysis,
generation and configuration, and **autonomy** for existing industrial workflows.
Both use the shared Studio design tokens and fill the available viewport with a
consistent inset. Closing a workspace does not stop a backend mission. Existing
dirty-form and mission lifecycle checks remain owned by their original modules.

## Inspecting the interface

Ctrl+U toggles a default-off inspection layer. Hover highlights a DOM element;
click pins it and suppresses that element's normal action. Enter or Space pins
the focused element. The component chooser selects a containing definition;
“Poziom wyżej” selects its parent element. The HUD opens manual, the canonical
artifact in 3D, Help, or sources and relations. Esc first disables inspection;
the next Esc returns from the active dialog, subject to existing unsaved-data
checks. The accessible × buttons provide the same close path.

No persistent rhombus action buttons are injected into headings. The semantic
component registry and client mount observations remain active while inspection
is off. Ordinary artifact context menus retain Help and source/relation access.

## Identity and authority

A source-declared UI component remains the stable UI_COMPONENT artifact. A DOM
element is an addressable fragment of that definition, not a new stable catalog
entity. Its context contains component ID and definition revision, client mount
ID/epoch, tag, role, safe label and scoped locator. The server checks the component
and definition revision. Client locators are descriptive evidence, never source
paths or execution authority.

Different fragments of one component have different context/selection digests.
The manual panel's keyed state includes this fragment context. Prepared missions
freeze it; pointing elsewhere creates a different working context and does not
retarget the existing mission. The bound artifact core, LION perception packet
and historical projection preserve the fragment.

The layer never reads input values, textarea contents, or arbitrary container
text. A removed element, changed project, or stale definition blocks its pinned
action and requests a new indication. The DOM locator does not guarantee a
permanent identity after UI reconstruction; the versioned component is the stable
anchor. Elements without a registered ancestor show no actionable artifact.

## Ownership

- `ui-inspector.js/css`: keyboard, pointer isolation, temporary overlay and layout.
- `self-model.js`: canonical component/mount binding and owner navigation.
- `self_model.py`: validated fragment context and materialized UI artifact.
- `problem_selection.py`: immutable selection and perception representation.
- `communication-devices.js` / `branch-development.js`: manual context and missions.
- `control-deck.js/css`: autonomy dialog; existing execution owners stay unchanged.
- `ui_components.json` / `workspace_contracts.json`: component and workspace contracts.

The name autonomy describes the workspace. It adds no scheduler, model dispatch,
approval bypass, or new execution capability. Industrial operations still use
their existing contracts and explicit controls.
