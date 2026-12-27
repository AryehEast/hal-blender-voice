# Hal Voice Studio for Blender

A native, conversational Blender assistant for macOS. Speak naturally in the Blender sidebar, inspect your scene, and make precise, reversible edits to a working copy. No browser tab or local web server required.

**Early preview (v0.5.1).** Developed and tested on Blender 5.2.1 on Apple silicon. Other Blender versions, Intel Macs and audio interfaces have not been validated. Windows and Linux are not supported by the native helper.

## What it does

- 32 bounded scene tools for finding and inspecting objects, dimensions, geometry, modifiers, materials, shader inputs, camera, lights, animation and render settings.
- Precise scene edits: move, resize, rotate, bevel, create and duplicate primitives, rename, change visual materials, add or configure non-destructive modifiers, and insert transform keyframes.
- Select microphone and speaker devices directly in Blender; local audio test, live microphone meter, interrupt and stop controls.
- Protected source files are read-only for geometry/material edits. **Create working copy** saves a separate copy in `~/Desktop/Voice Playground`. Use Blender Undo (Cmd-Z) to review or reverse changes; always save your own checkpoints.

Scene units are converted to inches for tool operations; you can speak dimensions in millimeters and the assistant converts them. Bounding-box clearance is approximate, not an engineering or collision certification.

## Build and install

Requirements: macOS, Blender, Xcode Command Line Tools, and an OpenAI project API key with access to the Realtime model used by the helper (`gpt-realtime-2.1`). API usage is billed separately from a ChatGPT subscription.

For Apple silicon, the Releases page contains a locally built, ad-hoc-signed installer ZIP. It is not Apple-notarized. If macOS blocks it, build from source using the steps below rather than disabling security protections.

1. Clone or download this repository.
2. In Terminal, run `xcode-select --install` if needed, then run `./build-macos.sh` from the repository root. It builds the two native Swift helpers and a ZIP in `dist/`.
3. In Blender, open **Edit → Preferences → Add-ons → Install from Disk** (the drop-down menu), select the generated ZIP and enable **Hal Voice Studio (Native)**.
4. In the 3D viewport press **N**, then choose **Hal**.
5. Select your microphone and speakers. Try **Test audio locally (no API)**, stop it, then click **Start conversation** and enter your own key. Grant microphone permission if macOS prompts you.
6. For edits, choose **Create working copy** first. Try “What are the dimensions of the selected object?” Then, on the copy, try “Move this object one millimeter along X.”

The prototype stops voice sessions after ten minutes. Restart when needed. The key can optionally be saved in macOS Keychain; otherwise it is retained only in Blender process memory. **Forget key** stops the session and clears the stored credential. Do not share your key in chat or commit it to the repository.

## Privacy and limitations

Voice audio is sent to the OpenAI Realtime API during an active conversation. Tool responses containing requested scene metadata (names, dimensions, geometry, material and animation details) are also sent to the API; do not use sensitive projects unless that disclosure is authorized. The add-on does not upload whole Blender files or images, and does not expose arbitrary Python execution, shell commands, filesystem access, or direct deletion tools to the model. Local working-copy and Keychain operations are initiated by the user through Blender controls. Inspect proposed changes before saving or using them in production. See [OpenAI API data controls](https://platform.openai.com/docs/guides/your-data).

No API key, personal asset, proprietary design or pre-existing private project history is included. This is an independent experimental project, not an official Blender or OpenAI product.

## Tests

`./build-macos.sh` runs the native PCM, resampling and playback-buffer self-test without an API session. To run the synthetic scene tests:

```sh
/Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup --python tests/scene_smoke.py
```

The legacy Blender ZIP installer can drop executable permissions. The add-on restores the owner-execute bit on its two packaged helpers; it never removes quarantine flags or changes macOS security settings. Live microphone permissions, hardware routing, and paid Realtime sessions must be tested manually by the person installing the add-on.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE). The Blender add-on and native helper source are provided so users can inspect, modify and rebuild the tool. Install ZIPs include the GPL notice and a pointer to the matching tagged source.
