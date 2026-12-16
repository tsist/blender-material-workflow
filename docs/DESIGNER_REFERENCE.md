# Designer reference graph source

This draft adds the standalone CPU reference modules for typed material graphs, linear graph evaluation, local PNG16 cook, explicitly pinned incremental reuse, and verification of a portable six-role fill bundle. These modules are library code for review. The extension does not register a new Blender operator, UI panel, or shared CLI action.

| Module | Responsibility |
| --- | --- |
| `author_graph.py` | Validate typed graphs, manage graph revisions, evaluate periodic nodes, and derive tangent-space normals from height. |
| `author_graph_io.py` | Read/write graph snapshots and cook bounded linear data or sRGB color to PNG16. Local writers use Linux filesystem primitives. |
| `author_graph_increment.py` | Reuse an earlier cook only when graph, parameters, role dependencies, and the execution fingerprint match. |
| `author_graph_publish.py` | Freeze and verify a local fill with all six expected roles and exact image hashes. |

This source follows the repository's GPL-3.0-or-later license. No existing implementation is replaced. The draft adds no fixture, recipe, image, capture, runtime dependency, or public release. Painter-side reception and downstream software are outside this source review. A locally verified fill is not a Blender render or a visual quality result.
