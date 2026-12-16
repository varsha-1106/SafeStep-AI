# Third-party assets

The 3D views on the dashboard (Shoe view and Walker view) use the assets below.
Model files live in `static/models/` so Streamlit can serve them
(`server.enableStaticServing = true` in `.streamlit/config.toml`).

| File | What it is | Source | Author | License |
|---|---|---|---|---|
| `static/models/sneaker.glb` | High-top sneaker pair (only the right shoe is shown) | https://poly.pizza/m/2cAXk_gG3Eh (file: https://static.poly.pizza/adc3db5f-4ca5-475e-885a-d118bc7c608b.glb) | Poly by Google | CC-BY 3.0, https://creativecommons.org/licenses/by/3.0/ |
| `static/models/xbot.glb` | Rigged humanoid "X Bot" with `idle`, `walk`, `run` and additive pose clips | https://github.com/mrdoob/three.js/blob/r170/examples/models/gltf/Xbot.glb | three.js authors (character originally from Adobe Mixamo) | Distributed in the three.js repository under the MIT License, https://github.com/mrdoob/three.js/blob/r170/LICENSE |
| `assets/safestep_view.bundle.js` | Bundled three.js r170 (core, GLTFLoader, RoomEnvironment, SkeletonUtils, BufferGeometryUtils) | https://github.com/mrdoob/three.js | three.js authors | MIT |

## Attribution

- "Sneakers" by Poly by Google, via Poly Pizza, is licensed under CC-BY 3.0.
  Changes: the left shoe is removed and the materials are recoloured at load time.
  Smooth normals are generated at load time because the file has none. The file itself is unmodified.
- "X Bot" comes from the three.js examples. The walk is the file's own `walk` clip.
  The cautious posture is the file's additive `sneak_pose` clip.
  The stumble-and-catch is not a clip: SafeStep layers bone rotations on top of the walk (`frontend/walker_scene.mjs`).

## Notes

- The X Bot character and its animations come from Adobe Mixamo.
  The three.js repository ships the file under its MIT license, but Mixamo's own terms of use also apply to Mixamo-derived content.
  Review https://www.mixamo.com and Adobe's terms before shipping this commercially.
  A drop-in CC0 alternative is any Quaternius character with a walk clip (https://quaternius.com): replace `static/models/xbot.glb` and map the bone names in `frontend/walker_scene.mjs`.
- No third-party textures are used. The floor grid and glow sprites are drawn at runtime on a canvas.
