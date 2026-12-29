# Riichi Adapter

One local CPU inference service for Akagi and MahjongCopilot. Choose a four-player riichi model in either client. The service reconstructs the hand, checks the decision against libriichi and unloads the active model after five idle minutes.

[中文说明](README.zh-CN.md) · [Download](https://github.com/wanglz111/riichi-adapter/releases/latest) · [Model licenses](NOTICE.md)

## Start on your computer

1. Download the archive for your platform from Releases and extract it into a writable folder. Keep the runtime directory next to the launcher.
2. Open `start.cmd` on Windows x64, `Start.command` on Apple Silicon, or run `./start.sh` on Linux x64. On macOS, use macOS 14 or newer.
3. On first launch, the included uv installs Python 3.12 and CPU dependencies. With an empty models folder the service downloads **Miai Mahjong by nanomena** (4P C, v2613) and its license. Internet access is needed during setup. Future launches reuse the environment.
4. Once the server reports it is listening, open the local `api-key` file and copy its contents into your client. Check [health](http://127.0.0.1:8765/healthz). Keep the terminal open. Ctrl+C stops the service.

## Docker

Save [compose.yaml](https://raw.githubusercontent.com/wanglz111/riichi-adapter/main/compose.yaml) in an empty directory, or use the root of your checkout. Run this command there with Docker Compose v2.

```sh
docker compose up -d
```

Compose pulls `ghcr.io/wanglz111/riichi-adapter:latest` anonymously from [GHCR](https://github.com/wanglz111/riichi-adapter/pkgs/container/riichi-adapter) and selects the Linux amd64 or arm64 image for your host. On first startup with an empty `data/models/` directory, the service downloads Miai Mahjong by nanomena (4P C) and its license. Follow progress with `docker compose logs -f adapter`. Connect when the [health check](http://127.0.0.1:8765/healthz) returns `ok`.

Compose publishes only on loopback and stores the key and models under `./data/`. Linux users may need elevated permissions to read the owner-only key. To publish to a trusted LAN, change the host IP on the left of the port mapping. Stop with `docker compose down`. For native installs use `--host` and `--port`. The protocol is plain HTTP.

### Upgrade or pin a version

```sh
docker compose pull
docker compose up -d
```

When a GitHub Release is published, Actions builds and tests both architectures before publishing the image under the release tag. Only the stable release marked latest on GitHub updates `latest`. To pin a version, add this line to `.env` next to `compose.yaml` and run the upgrade commands above.

```dotenv
RIICHI_IMAGE=ghcr.io/wanglz111/riichi-adapter:v0.1.0
```

## Connect a client

| Client | Configuration |
| --- | --- |
| Akagi | Select the four-player remote bot, set the base URL to `http://127.0.0.1:8765`, paste the API key and refresh models. Allow 8 seconds for cold starts. |
| MahjongCopilot | Select MJAPI, use the same base URL, choose a username and set **Secret** to the API key. Save and reload the model list. Sessions expire after one hour of inactivity. |

Akagi uses Bearer authentication for `GET /v3/key`, `GET /v3/models` and `POST /v3/react`. Send a model ID, `player_id` (0–3) and `events` from `start_game` and `start_kyoku` up to the decision. Hide opponents' tiles. After declaring riichi, include the reach event in the next request for the discard. MJAPI accepts incremental actions and batches, including retries. See [the smoke test](tests/smoke.py) for complete requests. This release covers live four-player play.

## Choose models

Place trusted checkpoints in `models/` (Compose uses `data/models/`) and restart. The filename stem is the client ID. Metadata, tensor structure and known checkpoint digests identify the backend. Use unique stems. The first model alphabetically is the default when omitted.

| Download option | Recognized checkpoint |
| --- | --- |
| `miai`, `miai-h` | Mikiri v2613 four-player safetensors, C or H |
| `mortal` | Mortal v4 with a four-player encoder and current DQN, including community checkpoint 582500 |
| `pxr` | PXR 7M v1.2, verified SHA-256. **Noncommercial weights** |
| `epsilon` | Epsilon-Prism v760 safetensors and matching JSON. The installer converts the original release locally. |

For example, add two models, then start normally. On Windows substitute `start.cmd` for `./start.sh`. The `--check` option scans the directory and exits. The first decision loads the network.

```sh
./start.sh --download mortal epsilon --check
./start.sh
```

For Compose, install into the persistent volume and restart.

```sh
docker compose run --rm adapter --download mortal epsilon --check
docker compose restart adapter
```

## Faster model switching on Linux (source builds)

If you often switch between Mortal, PXR or Epsilon, start the server with `--preload-torch`. For a Docker image built from this checkout, set `command: ["--preload-torch"]` under the Compose `adapter` service.

This imports CPU PyTorch once in a dedicated fork server at startup. Each new worker shares the runtime and loads one model on demand. After five idle minutes the worker exits and the runtime stays resident. For Miai alone, use the default settings.

## Local plugins (source builds)

Pass `--plugin my_backend` at startup to import a trusted Python module. Add its directory to `PYTHONPATH` and mount it read-only in Docker. Plugins execute Python code, so keep their directory separate from model files. Plugin mode skips the automatic default download.

- Export `MODELS`, a dictionary mapping unique model IDs to descriptions.
- Implement `load(model_id)` to load weights in the model worker and return a callable `react(seat, events)`. Return a pair of an MJAI action and a candidate list as in [policies.py](policies.py).
- Use `--default-model ID` to select a model for requests that omit the ID.

## Build from source

Install uv, Rust stable with Cargo, Git, a C++17 toolchain and the platform SDK. Run the launcher from the checkout. When `runtime/` is absent it builds pinned upstream sources with CMake and Cargo. Move an existing runtime aside to rebuild after a native dependency update. To test both HTTP protocols against every installed model run `.venv/bin/python tests/native.py` (Windows: `.venv\\Scripts\\python.exe tests/native.py`). CI exercises all five checkpoints on each platform.

## License

AGPL-3.0-or-later. The [third-party notices](NOTICE.md) list source revisions, credits and separate weight licenses. Keep keys and weights outside version control.
