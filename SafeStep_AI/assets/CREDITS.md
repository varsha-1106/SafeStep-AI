# Asset credits

The 3D views on the dashboard (Shoe view and Walker view) use the assets below.
The SafeStep shoe and walker are the defaults; the legacy sneaker and Xbot stay as fallbacks
(`SAFESTEP_SHOE_MODEL` / `SAFESTEP_WALKER_MODEL`, see `utils/gait_view.py`).
Model files live in `static/models/` so Streamlit can serve them
(`server.enableStaticServing = true` in `.streamlit/config.toml`).

| File | What it is | Source | Author | License |
|---|---|---|---|---|
| `static/models/safestep_shoe.glb` | SafeStep right shoe with named sensor meshes `pad_heel`, `pad_mid`, `pad_toe` and `imu` | Original mesh and materials authored in Blender for SafeStep, modeled from an AI-generated concept sheet (OpenAI ImageGen). No third-party shoe model was used as a geometry source. | SafeStep project | Project asset |
| `static/models/safestep_walker.glb` | Xbot rig with the original clips plus `walk_cautious`, `alerted` and `stumble_catch` | Built on the Xbot from the three.js examples (https://github.com/mrdoob/three.js/blob/dev/examples/models/gltf/Xbot.glb); the example credits Mixamo (https://threejs.org/examples/webgl_animation_skinning_blending.html) | Rig and legacy clips: Mixamo / three.js; new clips: SafeStep project | See the Xbot row and notes below |
| `static/models/sneaker.glb` (legacy fallback) | High-top sneaker pair (only the right shoe is shown) | https://poly.pizza/m/2cAXk_gG3Eh (file: https://static.poly.pizza/adc3db5f-4ca5-475e-885a-d118bc7c608b.glb) | Poly by Google | CC-BY 3.0, https://creativecommons.org/licenses/by/3.0/ |
| `static/models/xbot.glb` (legacy fallback) | Rigged humanoid "X Bot" with `idle`, `walk`, `run` and additive pose clips | https://github.com/mrdoob/three.js/blob/r170/examples/models/gltf/Xbot.glb | three.js authors (character originally from Adobe Mixamo) | Distributed in the three.js repository under the MIT License, https://github.com/mrdoob/three.js/blob/r170/LICENSE |
| `assets/safestep_view.bundle.js` | Bundled three.js r170 (core, GLTFLoader, RoomEnvironment, SkeletonUtils, BufferGeometryUtils) | https://github.com/mrdoob/three.js | three.js authors | MIT |

## Attribution

- "Sneakers" by Poly by Google, via Poly Pizza, is licensed under CC-BY 3.0.
  Changes: the left shoe is removed and the materials are recoloured at load time.
  Smooth normals are generated at load time because the file has none. The file itself is unmodified.
- "X Bot" comes from the three.js examples. The walk is the file's own `walk` clip.
  When the X Bot fallback is loaded, the cautious posture is its additive `sneak_pose` clip.
  The stumble-and-catch is not a clip in that case: SafeStep layers procedural bone rotations on top of the walk (`frontend/walker_scene.mjs`).

## SafeStep Blender assets

- **SafeStep shoe** (`safestep_shoe.glb`): original mesh and materials authored in Blender for SafeStep.
  It is modeled from the accompanying AI-generated concept sheet (`safestep-shoe-reference.png`, created with OpenAI ImageGen for SafeStep).
  No third-party shoe model was used as a geometry source.
  **Sensor locations are provisional design assumptions** until a hardware sketch is available.
- **Walker** (`safestep_walker.glb`): built on the Mixamo Xbot from the three.js examples.
  Adobe documents royalty-free project use in the Mixamo FAQ (https://helpx.adobe.com/creative-cloud/faq/mixamo-faq.html).
  Public redistribution of the editable rig source has not been verified.
- **Walker clips:** `walk`, `idle`, `sneak_pose` and the other legacy actions come from the Xbot example file.
  `walk_cautious` is adapted from its walk. `alerted` and `stumble_catch` are new Blender actions authored on the Xbot rig for SafeStep.
  `stumble_catch` has had a floor-contact pass so no toe joint sinks below the floor (see `frontend/assets.test.mjs`).
- The editable Blender sources (`safestep-shoe.blend`, `safestep-walker.blend`), build scripts and previews are kept locally and are not committed.

## Notes

- The X Bot character and its animations come from Adobe Mixamo.
  The three.js repository ships the file under its MIT license, but Mixamo's own terms of use also apply to Mixamo-derived content.
  Review https://www.mixamo.com and Adobe's terms before shipping this commercially.
  A drop-in CC0 alternative is any Quaternius character with a walk clip (https://quaternius.com): replace `static/models/xbot.glb` and map the bone names in `frontend/walker_scene.mjs`.
- No third-party textures are used. The floor grid and glow sprites are drawn at runtime on a canvas.
