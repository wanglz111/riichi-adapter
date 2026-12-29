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

在包含 `compose.yaml` 的项目目录执行以下命令。

```sh
docker compose up -d --build
docker compose logs -f
```

Linux amd64 也可在 Releases 下载预构建镜像，放在项目目录并执行以下命令。

```sh
docker load -i riichi-adapter-docker-amd64.tar.gz
docker compose up -d --no-build
```

密钥保存在 `data/api-key`，权重保存在 `data/models/`。密钥仅文件所有者可读写，Linux 上可能需要管理员权限。停止服务使用 `docker compose down`。默认仅本机可连接。局域网部署可把端口映射左侧的 `127.0.0.1` 改为服务器的局域网 IP，原生版可传入 `--host` 和 `--port`。接口使用明文 HTTP。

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

## 从源码构建

安装 uv、Git、Rust stable、Cargo、C++17 编译器及系统 SDK，在仓库根目录运行对应启动脚本。首次构建会编译原生运行库。升级原生依赖时，先将原 `runtime/` 移到其他位置再运行启动脚本。Linux 和 macOS 可以用 `.venv/bin/python tests/native.py` 验证两个接口，Windows 使用 `.venv\\Scripts\\python.exe tests/native.py`。

项目采用 AGPL-3.0-or-later。各模型权重分别遵循[上游许可](NOTICE.md)。
