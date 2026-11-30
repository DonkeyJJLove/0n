# Workspace controls — R62

The displayed workspace names are **Manual** and **Autonomy**. API names,
component IDs, tab keys and `data-workspace-mode` values remain stable. The two
component definitions have new definition revisions for their display-name
change; historical mission subjects retain their original pins.

The shared workspace decorator recognizes source-declared close and refresh
controls, including those outside headers through `data-window-control` markers.
Data-derived artifact names are not classified from their wording alone.
Close uses the R61 SVG cross;
refresh uses a circular SVG arrow with the same light styling. Original button
nodes, listeners, disabled state, form type and owner operations are retained.
Full action descriptions remain in accessible labels and hover tooltips. A
refresh action can have an existing side effect such as registry synchronization;
the icon does not turn it into a read-only operation or add automatic execution.

The projects, operation-plan and structural-geometry dialogs place their close
control in their header. The generic informational modal uses its existing
header close control and hides the duplicate footer action; editable forms
retain their Cancel and Submit actions. The artifact picker also closes from
its header. Delete-row actions are not classified as close controls.

Owners: `workspace-shell.js` and `studio-theme.css` provide common presentation;
the individual dialog modules own close/cancel behavior. `ui_components.json`
and `workspace_contracts.json` declare current display names and shared controls.
No mission, intelligence, authorization or execution semantics change in R62.
