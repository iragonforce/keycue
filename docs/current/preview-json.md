# Preview JSON requested app and global fallback

- Verified: KeyCue preview JSON reports `requested_scope=app:ghostty` and `matched_scope=global` when Ghostty has no exact SUPER layer. The global demo frame contains V, T, and F, and the offline CLI test fails if preview attempts HID discovery or writes.

Run `python3 -m keycue preview --app ghostty --modifiers SUPER --format json`
with the bundled profile to inspect both fields. Consumers can retain the
requested application while labeling the frame with the matched layer.
