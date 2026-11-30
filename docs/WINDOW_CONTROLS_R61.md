# Window controls — R61

Title-bar close controls use the same light chrome as Navigator 3D: a transparent
27px control, with no persistent border or form-button fill. The close mark is a
small SVG cross with a 1.25px round stroke, independent of the system font.
Hover adds the shared quiet surface; keyboard focus retains an explicit accent
outline. Coarse pointers receive a 40px target while retaining the small mark.

`workspace-shell.js` decorates existing close buttons in semantic title bars,
including the Ctrl+U inspection layer. It preserves the actual button node,
listeners, disabled state, accessible label, owner close action and unsaved-data
guards. Repeated decoration does not recreate its SVG. Ordinary delete actions
and footer actions remain owned by their existing modules.

`studio-theme.css` owns the shared primitive. The explicit property resets are
necessary because older modules use ID-scoped form-button styles. Existing
component catalog source references already include both shared files, so LION
receives the actual implementation sources without new artifact identities.

R61 changes presentation only. Ctrl+U, Esc, mission binding and execution retain
their R60 contracts. The baseline for this patch is the installed R60 release.
