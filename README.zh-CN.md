# Riichi Adapter

在本机或家庭服务器上运行四人日麻 AI。Akagi 和 MahjongCopilot 可以共用一个服务，在客户端选择模型。服务按需加载一个模型，切换模型或空闲五分钟后释放旧模型。每次决策都通过 libriichi 检查动作是否合法。

[English](README.md) · [下载发行版](https://github.com/wanglz111/riichi-adapter/releases/latest) · [模型来源与许可](NOTICE.md)

## 下载后启动

从 Releases 选择对应系统的压缩包，解压到可写目录。

| 系统 | 启动方式 |
| --- | --- |
| Windows x64 | 双击 `start.cmd` |
| macOS 14 及以上，Apple Silicon | 打开 `Start.command` 或在终端运行 `./start.sh` |
| Linux x64 | 终端运行 `./start.sh` |

首次启动需要联网。随包附带的 uv 会准备 Python 3.12 和 CPU 依赖。如果 `models/` 是空目录，服务会从上游下载 Miai Mahjong by nanomena 的四麻 C 版及其许可证。下次启动复用已安装的环境和权重。

终端显示监听地址后，打开 [健康检查](http://127.0.0.1:8765/healthz)，将同目录 `api-key` 文件中的内容填入客户端。运行期间保持终端开启，按 Ctrl+C 停止。

## Docker 部署

下载 [compose.yaml](https://raw.githubusercontent.com/wanglz111/riichi-adapter/main/compose.yaml) 到一个空目录，在该目录运行以下命令。已克隆仓库的用户可直接在项目根目录运行。

```sh
docker compose up -d
```

Compose 会从 [GitHub Container Registry](https://github.com/wanglz111/riichi-adapter/pkgs/container/riichi-adapter) 匿名拉取 `ghcr.io/wanglz111/riichi-adapter:latest`，自动选择 Linux amd64 或 arm64 镜像。首次启动时，如果 `data/models/` 为空，服务会下载 Miai Mahjong by nanomena 四麻 C 版及许可证。用 `docker compose logs -f adapter` 查看进度，等[健康检查](http://127.0.0.1:8765/healthz)返回 `ok` 后即可连接客户端。

密钥保存在 `data/api-key`，权重保存在 `data/models/`。密钥仅文件所有者可读写，Linux 上可能需要管理员权限。停止服务使用 `docker compose down`。默认仅本机可连接。局域网部署可把端口映射左侧的 `127.0.0.1` 改为服务器的局域网 IP，原生版可传入 `--host` 和 `--port`。接口使用明文 HTTP。

### 升级或固定版本

```sh
docker compose pull
docker compose up -d
```

GitHub Release 发布后，Actions 会构建两个架构的镜像，分别完成推理测试后推送同名版本标签。只有 GitHub 标为最新的正式版会更新 `latest`。如需固定版本，在 `compose.yaml` 同目录的 `.env` 文件中加入以下一行，再运行上述命令。

```dotenv
RIICHI_IMAGE=ghcr.io/wanglz111/riichi-adapter:v0.1.0
```

## 连接客户端

- **Akagi** 选择四人远程 Bot，地址填 `http://127.0.0.1:8765`，API Key 填密钥，再刷新模型。首次推理需加载权重，请求超时建议设为 8 秒。
- **MahjongCopilot** 选择 MJAPI，地址同上。用户名自定，Secret 填密钥，保存后刷新模型列表。登录会话空闲一小时后过期。

异机连接时将地址中的 `127.0.0.1` 替换成服务器地址。支持 Akagi 的模型、密钥、单局决策接口和 MJAPI 的登录、单步、批量事件、重试与立直后弃牌。完整请求可参考 [接口测试](tests/smoke.py)。

## 添加模型

将可信权重放进模型目录后重启。文件名去掉最后一个扩展名就是客户端看到的模型 ID。请使用不同的名字。服务按文件头、张量结构和已知摘要识别后端，启动日志会列出跳过的文件及原因。未指定模型时按文件名字母顺序选择第一个可用模型。

| 下载参数 | 模型与要求 |
| --- | --- |
| `miai`、`miai-h` | Mikiri v2613 四麻 C 和 H 版，safetensors |
| `mortal` | Mortal v4 四麻权重，自动下载的是社区版 582500 |
| `pxr` | PXR 7M v1.2，按 SHA-256 校验，权重仅限非商业用途 |
| `epsilon` | Epsilon-Prism v760，安装程序从上游下载后在本机转换。手动放入时需要同名 JSON |

例如安装 Mortal 和 Epsilon。Windows 请把 `./start.sh` 换成 `start.cmd`。`--check` 用于扫描后退出，首次实际请求才会加载模型。

```sh
./start.sh --download mortal epsilon --check
./start.sh
```

Docker 使用同样的模型参数。

```sh
docker compose run --rm adapter --download mortal epsilon --check
docker compose restart adapter
```

## 加快 Linux 上的模型切换（源码版）

如果经常切换 Mortal、PXR 或 Epsilon，可以在启动时加上 `--preload-torch`。用当前源码构建 Docker 镜像时，在 Compose 的 `adapter` 服务下设置 `command: ["--preload-torch"]`。

服务启动时会在一个独立进程中导入 CPU 版 PyTorch。每次切换模型时，新的推理进程复用已导入的运行库，按需加载一份权重。空闲五分钟后，推理进程退出，运行库继续驻留。只使用 Miai 时可保持默认设置。

## 本地插件（源码版）

在启动时通过 `--plugin my_backend` 显式加载可信的 Python 模块。将模块所在目录放入 `PYTHONPATH`，使用 Docker 时可以只读挂载。插件会执行 Python 代码，请把模块和权重分目录存放。启用插件后，空模型目录会跳过默认下载。

- `MODELS` 是模型 ID 到描述字符串的字典，ID 需要与已有模型区分。
- `load(model_id)` 在独立推理进程中按需加载模型，返回 `react(seat, events)`。该函数返回一对值，分别为 MJAI 动作和候选列表。候选格式见 [policies.py](policies.py)。
- 传入 `--default-model 模型ID` 可以指定省略模型时使用的默认值。

## 从源码构建

安装 uv、Git、Rust stable、Cargo、C++17 编译器及系统 SDK，在仓库根目录运行对应启动脚本。首次构建会编译原生运行库。升级原生依赖时，先将原 `runtime/` 移到其他位置再运行启动脚本。Linux 和 macOS 可以用 `.venv/bin/python tests/native.py` 验证两个接口，Windows 使用 `.venv\\Scripts\\python.exe tests/native.py`。

项目采用 AGPL-3.0-or-later。各模型权重分别遵循[上游许可](NOTICE.md)。
