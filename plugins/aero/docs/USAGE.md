# Use Aero

Ask an ordinary question. The assistant uses the bundled skill to select a
supported card when a visual or interaction adds value. Examples:

- Explain this process so I can explore one stage at a time.
- Ask me which direction to explore, with clickable choices and an optional note.
- Compare these sourced quantities visually, keeping exact values and units.
- Give me a checklist that I can mark locally as I work.

Choice controls keep selections local until explicit submit; after a send, the
"sent" state lives only while the card is mounted and is not restored on remount.
Flow/chart controls
are local exploration. Only wizard completion persists per owning chat/card;
other state is temporary. Marking a checklist step is not evidence of execution.

## Listing cards (aero-listing)

The bundled `aero-listing` skill covers comparisons of two or more products or
places: it emits one fenced `listing` block with a JSON array rendered as
listing cards (needs a host build with the native listing renderer). Every
field comes from grounded sources — never invented prices, photos, pros or
links — and each card keeps its sources as link entries.

## Map cards

A `map` card takes 1-5 places (`places="name;lat;lon;note|..."`; the model
never supplies a map URL). Its **default** view embeds one keyless Google
Maps iframe per place (legacy `output=embed` endpoint: no API key, but
undocumented by Google, so it may change without notice). Rendering the card
therefore sends each place's coordinates — and the viewer's IP address — to
Google; `no-referrer` does not hide the coordinates in the embed URL. Each
place also shows a "Buka di Google Maps" link to open it on Google Maps
directly. The "Peta statis" button toggles to the fallback: an interactive
OpenStreetMap pan/zoom view (drag or wheel/buttons, labeled pins,
renderer-built tiles, no Google request). If an embed does not appear, the
card note points to that link and the "Peta statis" fallback.

## Registration, configuration and state

- Python (`__init__.py`) registers the bundled `aero` skill only. The desktop
  entry (`desktop/src/index.mjs`) registers the `ui`, `visualcard` and
  `visualcards` transcript directives. Fenced `listing` blocks are rendered
  by the host, not by Aero.
- Configuration: none. `plugin.yaml` declares `config: {}` and no plugin code
  reads config keys.
- State: only wizard completion persists, scoped per owning chat/card.
  Choice sent-state, form values and flow/chart/interview/quiz/table/map
  exploration stay in memory for the mounted card.

See the [catalog and installation](../README.md),
[model authoring guidance](../skills/aero/SKILL.md),
[design and sources](DESIGN.md) and [verification limits](VERIFICATION.md).
Unsupported clients receive a text fallback. Cards never authorize external
messages, purchases, account changes or other work on their own.
