# Preview JSON fallback regression

- Verified: The offline KeyCue CLI regression covers a Ghostty SUPER request falling back to the global demo layer and checks both JSON scope fields, the V/T/F key set, and the absence of HID discovery or writes.

The test is in `tests/test_layers.py`. Current behavior and a reproduction
command are documented in `docs/current/preview-json.md`.
