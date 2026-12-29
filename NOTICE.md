# Third-party software and models

Riichi Adapter is offered under the GNU Affero General Public License v3.0 or later. See LICENSE. The release includes the adapter sources. The build recipe and pinned upstream source URLs are in build_runtime.py. Native releases contain the following components, each under its upstream license.

| Component | Source and terms |
| --- | --- |
| Mortal model code and libriichi | [Equim-chan/Mortal](https://github.com/Equim-chan/Mortal/tree/0cff2b52982be5b1163aa9a62fb01f03ce91e0d2), AGPL-3.0-or-later |
| Mikiri C API and strategy catalog | [nanomena/mikiri](https://github.com/nanomena/mikiri/tree/5437f90729039208f87f6202024e7c02d82fdf59), MIT |
| PXR | [ShintaroMinami/pxr-mahjong v1.0.1](https://github.com/ShintaroMinami/pxr-mahjong/tree/v1.0.1), MIT |
| Epsilon-Prism | [Sevoii/MahjongAgents](https://github.com/Sevoii/MahjongAgents/tree/ececdf7e776df2e53ac9e61ea766def5637026ae/agents/epsilon_prism), GPL-3.0-or-later. The packaged Python service adjusts the unused Java path for shallow installations. The Rust encoder embeds tables generated from [KoutaChan/Epsilon](https://github.com/KoutaChan/Epsilon/tree/epsilon-prism-v760). |
| uv | [astral-sh/uv 0.14.0](https://github.com/astral-sh/uv/tree/0.14.0), MIT or Apache-2.0 |

## Weights fetched at the user's request

The release and Docker image contain no model weights. The default first launch downloads **Miai Mahjong by nanomena** from [Mikiri v2613](https://github.com/nanomena/mikiri/releases/tag/v2613), together with its Miai Model License 1.0. See [Miai Mahjong](https://riichi.miai.moe/).

Optional downloads include [Mortal 582500](https://huggingface.co/Yuchen1457/mortal-582500) (community checkpoint, AGPL-3.0), [PXR 7M v1.2](https://github.com/ShintaroMinami/pxr-mahjong/blob/v1.0.1/LICENSE-WEIGHTS) (CC BY-NC 4.0, noncommercial use), and [Epsilon-Prism v760](https://github.com/KoutaChan/Epsilon/releases/tag/epsilon-prism-v760) (weights under MIT). The Epsilon converter reads the pinned upstream ZIP and JAR locally. See weights.py for file hashes and provenance.
