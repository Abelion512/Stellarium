# Aero photo cards: verification scope

This is a partial reference-imitation implementation, not completion of the full Intelligent UI outcome. It adds `visualcard`/`visualcards` to Aero without removing the twelve `ui` kinds. No merge, permanent installation, provider activation, spending or map dependency is included.

## Source and build

- `desktop/src/aero-baseline.js` preserves the PR30 head 495624de renderer lineage. The SHA256 recorded in the original verification (`b63d27fd97b883c8acd35fc44acb1c27d57300c9297a127efbd55e88753aba0f`) is superseded by later rebuilds (choice resubmission, table/map kinds) and no longer matches the current file; hash the file for the current value.
- `desktop/src/index.mjs` calls the existing registration and adds the photo directives. Public SDK session state closes a retained viewer on navigation; renderer-owner changes and unmount also close it. X/Escape restore the original photo trigger; navigation does not restore focus to the old card.
- `tests/runtime/build-plugin.mjs` rebuilds the committed bundle. Its SHA256 at that rebuild (`55c243b9d9e7d4ec7557a2754952ebe6f3c55be3526b94c1bf9ef72680cc1f9b`) is superseded by later rebuilds; rebuild with `build-plugin.mjs` and hash the output for the current bundle. It changes only the explicit alphabetical comparator; the test harness uses deterministic session IDs. Local checks at that time: Node runtime tests (including malformed synthetic model-style inputs, not model generation), both Chromium harnesses, Python contracts and scanner groups; current defined counts are tracked in `VERIFICATION.md`. Independent targeted full-host smoke of that bundle passed: a/b photo order, legacy titles at 1280 without page overflow, viewer Escape/X restores exact trigger focus, programmatic session change clears overlay and focuses composer, and zero page errors. This narrow smoke does not repeat the full earlier matrix.
- Test harness adapters now select the `ui` registration by name rather than assuming it is the last registered directive. Existing behavioral assertions remain.

The full combined-v8 host matrix below exercised the earlier bundle SHA256 `0cfd12ee5425c82030dfb72abbcbb715251b0e25005fae622ba0388606cfb108`. It must not be attributed to later rebuilds.

## Evidence levels

| Evidence | Actual scope | Not proved |
|---|---|---|
| Python contract tests | Preserved readable `ui` source/catalog contract | Bundle behavior or new media contract |
| Original DOM interaction tests | Combined bundle, fake SDK/storage, original kinds/actions/state isolation | Real host delivery or model choice |
| Photo schema and negative-input tests | Bounds, URL refusal, required price/note pair, missing fields/types/nonplain objects/group atomic refusal/streaming status | Actual model choice/generation, remote media trust or data accuracy |
| Chromium legacy smoke + photo browser | Pinned parser, fake SDK atoms/composer;320/390/1280; viewer boundary/zoom/close/owner switch/unsafe values/zero sends | Full Hermes or live model output |
| Native-module 10-group run, private v8 candidate | Actual host Markdown/SDK module graph with cached image interception and separate focus delta | Full shell or model selection |
| Independent combined-v8 full-shell check | Manual fixture in isolated Hermes, desktop 1280 and mobile 390; all legacy types plus 2 photo cards, real touch scroll, X/Escape exact opener focus, actual SDK-state navigation closes overlay, saved combined reopen | Real model generation, every legacy action permutation, universal listener cleanup or unpatched-core compatibility |

A later combined-v8 full-shell probe individually targeted the Name and Notes fields and verified the exact structured form payload as a sent message in an unchanged owning-session hash, with zero page errors. The response was a scripted fake-provider acknowledgment, not live-model proof or a composer-prefill-only observation. Repeated reopen/close showed one viewer and no observed page errors; this is not a proof that every listener is absent. No previous isolated v7/v7.3 pass is counted as combined-v8 acceptance.

## Visual evidence

These committed images are deterministic native-module harness screenshots, not the user's account, reference conversation, full Hermes shell or model output. The family illustration is repeated deliberately and labeled, not variant-photo evidence.

![Desktop manual fixture](../tests/runtime/evidence/reference-1280.png)

[390px fixture](../tests/runtime/evidence/reference-390.png) and [390px photo/source-only viewer](../tests/runtime/evidence/photo-viewer-390.png). Original source: https://www.raspberrypi.com/products/raspberry-pi-5/ . Browser CI uses a synthetic image rather than claiming photo provenance.

## Reference and remaining gaps

The settled ChatGPT desktop reference had photos above plain titles and prices; photo click opened image/source-only viewer. Normal title click did nothing and the title was not inside a button/link in the reference. This implementation differs: the title is a button and title/body clicks open a detail dialog, while image clicks open only the viewer. The reference also has download and image-type controls which are absent here. Native-mobile reference behavior was not established; the horizontal mobile row is tested usability, not exact mobile fidelity.

Fresh varied unseen real-model selection, correct model-emitted serialization and sourced media/data have NOT been proved for this photo path. The skill documents the new directives but a skill edit is not acceptance evidence. Unknown prices/stock/tax/shipping remain visible. No purchase/winner claim is made. HTTPS validation/referrer suppression does not establish that an arbitrary media endpoint is safe or accurate.

The full-shell/native-module photo harness used an existing separate focus-retry core delta. That patch is not included or silently merged into this plugin PR; the plugin adds no new core edit. A later independent full-shell A/B check used ordinary pointer/key events with and without that delta: both opened with the zoom selector focused, restored the exact trigger after Escape/X, and showed zero page errors. The ordinary A/B sample was one run per harness variant; no ordinary visible improvement was observed. Separately, an isolated native-module adversarial race queued composer focus retries just before trigger focus or dialog close; the original host stole restored trigger focus, while the delta preserved it. The adversarial reproduction was limited, not a frequency or coverage study. This is race-hardening evidence, not proof that ordinary use fails or improves. The public composer SDK exposes no retry-cancellation/overlay-ownership API, and no safe plugin-only workaround is established. Broad unpatched-core compatibility and any separate host fix still need their own review.

Maps shipped after this photo verification as a bounded `map` kind: one keyless Google Maps embed per place by default (no API key, billing, account or paid call was activated), with an interactive OpenStreetMap pan/zoom fallback behind the "Peta statis" toggle (see `USAGE.md`). Other interaction families (video, learning flows) are not complete merely because this photo boundary works.
