# StockDB 服务器迁移与运行说明

适用日期：2026-12-02。本文依据当前项目已实际跑通的 Windows 发行包、Python SDK 和 ChatGPT Tunnel 编写。
Windows 本机的完整流程已验证；目标服务器尚未部署，仍需按验收步骤测试。

## 1. 选择部署方式

| 目标系统 | 当前可用程度 | 做法 |
| --- | --- | --- |
| Windows x64，带桌面环境 | 优先选择，改动最少 | 复制发行包、数据和脚本，安装 Python，运行一键启动 |
| Windows Server Core / 无交互会话 | 未验证 | GUI 更新器可能无法按当前方式运行，先验证或替换为匹配的无界面更新器 |
| Linux x64 / ARM64 | 当前包不能直接使用 | 获取匹配的 Linux 数据库、同步器和 SDK，改造启动与服务管理 |

当前在线查询链路：

```text
ChatGPT 网页插件
    ↓ OpenAI Secure MCP Tunnel
服务器 tunnel-client
    ↓ stdio
integrations/chatgpt/stockdb_mcp.py
    ↓ Python SDK，127.0.0.1:7899
stockdb/stockdb.exe → stockdb/data、data1、mydb
```

运行时使用 `stockdb/` 中下载的发行版。`cpp/build/Release/` 是之前自行编译的源码版，
功能和协议不能视为与发行版等价，本次迁移不要替换混用。

## 2. Windows 服务器准备

- 使用 x64 Windows，优先带桌面环境的 Windows Server。
- 安装 **64 位、普通 GIL 版 Python**。当前本机实测版本为 Python 3.9.4；
  服务器应选 SDK 发行方支持、且仍受维护的版本，并先验证 `.pyd` 能导入。
  不要把自由线程版 Python 与普通版 `stockdb.pyd` 混用。
- 安装或启用 Windows PowerShell、任务计划程序和 CIM 进程查询功能。
- 确保运行账号对部署目录有读写权限，且能管理该账号启动的数据库、更新器和 Tunnel 进程。
- 当前数据约 26.4 GiB。为同步临时文件、旧快照、日志和增长留空间，建议规划 80–100 GB SSD。
  可先按 2 核、8 GB 内存规划，再根据查询并发调整；这是部署建议，尚未在目标服务器压测。
- 服务所在账号应关闭休眠，并保持网络可用。

网络要求：

- 能访问 `stockdb/sync_url.txt` 中的数据源及其实际下载节点。
- 能通过 HTTPS 出站访问 `api.openai.com:443`，用于隧道轮询和结果返回。
- 数据库继续监听 `127.0.0.1:7899`，无需在云安全组或防火墙开放公网 7899 端口。
- MCP 通过 stdio 运行，无需额外开放公网 MCP 端口。

出站隧道机制和权限要求见 [OpenAI 官方文档](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。
如果本机依赖代理，服务器需单独配置可用网络；不要照搬本机的 `127.0.0.1:7890`，
除非服务器上确实运行着对应代理。

## 3. 迁移哪些文件

示例部署目录为 `D:\apps\free-stockdb`，可以换成其他路径。脚本根据自身位置定位项目，
无需在服务器创建原来的 `E:\githubProject` 路径。

必须保留的目录结构：

```text
D:\apps\free-stockdb\
├─ start-stockdb.cmd
├─ tunnel_api_key.txt                 # 完整运行密钥，单独安全传输
├─ integrations\chatgpt\
│  ├─ start-all.py
│  ├─ start-tunnel.ps1
│  └─ stockdb_mcp.py
├─ .tools\tunnel-client\bin\          # 整个 bin 目录一起复制
│  ├─ tunnel-client.exe
│  ├─ cloudflared.exe
│  └─ ...
└─ stockdb\                          # 建议完整复制发行包目录
   ├─ stockdb.exe
   ├─ 数据更新.exe
   ├─ stockdb.conf
   ├─ sync_url.txt
   ├─ pybao\                        # 包含修复过的 stock_sdk.py 和匹配的 .pyd
   ├─ data\                         # 整个 LevelDB 目录
   ├─ data1\                        # 整个 LevelDB 目录
   └─ mydb\                         # 私有数据，存在时一并迁移
```

重要事项：

1. **仅 `git clone` 不够**：发行包、行情、`.tools` 和密钥包含未跟踪或被忽略的内容。
2. `stockdb/pybao/stock_sdk.py` 已修复两处 `.do()` 查询结果读取问题，复制当前这份，
   不要用原始 ZIP 内同名文件覆盖。
3. 无需复制整套 `.tools/vcpkg`、编译依赖、下载缓存、`cpp/build` 或原始发行包 ZIP。
4. 无需复制旧 `.tools/tunnel-client/profiles` 和 `.tools/startup`；启动脚本会重新生成服务器配置和日志。
5. 密钥文件不要放进公开仓库或公开下载包。Git 忽略规则不等于备份加密；
   使用受控的文件传输，把文件读取权限限制给运行账号。
6. `mydb` 中若有私有策略或因子，按业务数据备份，不要只迁移公共行情。

## 4. 迁移前停止本机服务

先停止本机的数据更新任务、Tunnel、MCP Python 子进程和数据库，再复制数据库目录。
可在任务管理器通过进程路径确认本项目进程，并结束 Tunnel 的进程树及数据库进程。
不要按 `python.exe`、`powershell.exe` 这样的通用名称批量结束其他项目。

整目录复制 `data`、`data1` 和 `mydb`，保留 `CURRENT`、`MANIFEST-*`、`.ldb` 和日志文件。
不要只挑 `.ldb` 文件，也不要在数据库仍写入时直接复制一半文件。

保留一份停止状态下的完整备份，服务器验收通过前不要删除本机数据。

同一个 Tunnel ID 迁移到服务器时，先停止旧电脑上的 Tunnel，避免两个不同数据节点同时处理请求，
导致返回的数据来源不确定。需要长期并行运行时，为另一台机器创建独立隧道和对应插件。

## 5. 数据源与新机器授权

当前配置使用发行包的 `stockdb/sync_url.txt`。数据源可能要求设备授权；
换到服务器后，如果更新器提示“未授权”“授权过期”或展示新的硬件 ID，
需要联系数据提供方为服务器授权。复制 `cache.txt` 不代表服务器已经获得授权。

当前存在 **`stockdb/data/disable`**，更新器会跳过 `data`，实际更新 `data1`。
一键脚本保留并尊重这个设置；迁移时也要保留。

如果你希望 `data` 也更新，应先确认对应数据源权限、数据内容和磁盘容量，
再决定是否移除这个标记；不要以为一键启动会自动更新所有目录。

## 6. 服务器首次检查

在 PowerShell 中执行：

```powershell
Set-Location D:\apps\free-stockdb
python --version
python -c "import struct,sys; print(sys.executable); print(struct.calcsize('P') * 8)"
python integrations/chatgpt/start-all.py --check-only
```

应显示 64 位 Python，并找到必要文件。`--check-only` 不更新数据、不启动服务，
也不证明密钥、SDK 和网络一定可用。

密钥文件内容为完整运行密钥本身，UTF-8 文本，可有末尾换行；不要填密钥名称、
Tunnel ID、带省略号的预览，也不要写成 `KEY=...`。

当前一键脚本使用的 Tunnel ID 定义在 `integrations/chatgpt/start-all.py` 的 `TUNNEL_ID` 常量中。
继续使用原来的隧道和工作区时，无需改动网页插件；改用新的隧道时，需要修改该常量，
并在网页插件中选择新隧道。

## 7. 一键运行

双击 `start-stockdb.cmd`，或从 PowerShell 执行：

```powershell
Set-Location D:\apps\free-stockdb
python integrations/chatgpt/start-all.py
```

自动顺序：

1. 停止当前部署目录对应的旧 Tunnel、MCP 和数据库进程。
2. 运行发行包更新器；等待启用目录的新清单，校验文件大小和 SHA-256。
3. 停止更新完成后仍常驻托盘的更新器。
4. 从 `stockdb/` 作为工作目录启动数据库，验证 SDK 查询。
5. 从 `tunnel_api_key.txt` 读取密钥，经子进程环境启动 Tunnel。
6. 检查 `/readyz`，通过后显示 `READY`。

看到 `READY` 后可以关闭启动窗口；后台进程继续运行。关闭远程桌面窗口只是断开连接，
与“注销账号”不同；注销可能结束该账号的进程。当前后台启动不是 Windows 服务，
没有自动崩溃恢复或自动重启保证。

更新默认最多等待 30 分钟。首次传输或同步较慢时：

```powershell
python integrations/chatgpt/start-all.py --update-timeout 7200
```

若 `python` 不在 PATH，可用实际安装路径执行上述命令；双击启动器仍需要 PATH 中能找到 `python`。
`start-tunnel.ps1` 会使用启动器当前的 Python 路径生成配置，不需要沿用本机 `E:/python/python.exe`。

## 8. 验收服务器部署

### 8.1 本机健康检查

```powershell
Set-Location D:\apps\free-stockdb
$state = Get-Content .tools/startup/latest.json -Raw | ConvertFrom-Json
Invoke-WebRequest ($state.health_url + '/readyz') -UseBasicParsing
Test-NetConnection 127.0.0.1 -Port 7899
```

`/readyz` 应返回 HTTP 200，7899 端口应可连接。
`latest.json` 只记录最近一次成功启动；如果当前启动失败，它可能仍指向旧记录，
应同时检查本次启动输出和最新日志目录。

### 8.2 网页端实际调用

启用原有股票数据库插件，发送：

> 必须调用 stockdb_get_data，查询 512040 从 20261101 到 20261201 的日线，最多返回 5 条，列出日期和收盘价。不要使用联网搜索。

确认有工具调用，实际返回股票行情。然后关闭旧电脑上的全部本项目服务，重新查询一次，
确认结果由服务器提供。需要验证最新行情时，把测试日期范围调整为数据源实际覆盖的日期。

仅看到端口连通、进程存在或“已获取隧道信息”，都不足以证明完整链路可用。

## 9. 自动启动与每日更新

当前一键脚本每次运行都会短暂停止服务并更新数据。更新期间网页查询会中断，
应安排在不使用策略研究的时间。

Windows 任务计划程序可以调用同一个脚本。推荐先采用 **运行账号登录后启动**：

- 触发器：指定账号登录时，可延迟 1 分钟，等待网络就绪。
- 程序：服务器 Python 的绝对路径，例如 `C:\Python312\python.exe`（按实际安装修改）。
- 参数：`"D:\apps\free-stockdb\integrations\chatgpt\start-all.py"`。
- 起始于：`D:\apps\free-stockdb`。
- 使用部署目录和密钥文件的所属账号，先手动“运行”任务验收一次。
- 多实例设置选择“不启动新实例”；脚本也有启动阶段的并发锁。

需要每日更新时，额外添加一个每日触发器。按服务器的实际时区配置，
例如服务器采用中国时区时，可设为 16:30；该时间仅是运维示例，不保证数据源届时已更新。

**不要直接把这等同于“重启后无人登录也能长期运行”。** 当前发行包的更新器是 GUI/托盘程序，
其在非交互会话、服务账号或 Session 0 中的行为尚未验证。
若要求真正无人值守，应先在目标服务器测试“无论用户是否登录都运行”的计划任务；
若 GUI 更新器不能正常工作，需要匹配的无界面更新器，再将数据库、更新任务和 Tunnel
分别交由服务管理器运行，并配置失败重启。这部分不是当前脚本已经完成的能力。

## 10. 日志与排障

每次启动日志在 `.tools/startup/<时间-随机后缀>/`：

| 文件 | 含义 |
| --- | --- |
| `updater.log` | 更新器标准输出；GUI 更新器可能不输出详细日志 |
| `database.log` | 数据库进程输出；同时检查 `stockdb/log.txt` |
| `tunnel.log` | 隧道配置检查、连接和轮询日志 |
| `health.url` | 本次 Tunnel 的本机健康地址，端口每次可能不同 |

| 现象 | 排查方向 |
| --- | --- |
| 找不到文件 | 检查是否漏复制发行包、`.tools/tunnel-client/bin`，或隐藏目录未传输 |
| `.pyd` 导入失败 | 核对 Python 架构、普通/自由线程版本和发行方 SDK 兼容性；缺少运行库时安装对应依赖 |
| 数据更新一直等待 | 单独运行 `stockdb/数据更新.exe` 查看数据源网络、设备授权和下载状态；检查启用目录的新清单 |
| 提示另一个更新器正在运行 | 先确认并关闭当前部署目录的手动更新器，再重新启动 |
| `control plane API key is malformed` | 检查密钥文件是否是完整密钥，有没有复制占位符或预览 |
| 权限不足 | 确认运行密钥对应身份有 Tunnels Read + Use，且组织、工作区与隧道一致 |
| 持续 poll timeout | 检查服务器 HTTPS 出站和代理；读取到隧道名称不代表轮询链路正常 |
| 查询为空 | 核对代码、日期、数据源和 `disable` 标记，不要立即认定数据库损坏 |
| 更新成功但 Tunnel 启动失败 | 数据库可能已经启动；处理密钥或网络问题后重新运行一键脚本 |

日志不会由启动脚本主动打印密钥。分享日志前仍应检查内容，避免把密钥文件或私有策略一起打包。

## 11. 如果服务器是 Linux

当前以下组件不能直接迁移运行：

- Windows `.exe` 数据库、GUI 更新器和 Windows 版 tunnel-client。
- Windows `stockdb.pyd`、`zb_core.pyd`；需要与 Linux 架构及 Python ABI 匹配的 `.so`。
- `.cmd`、PowerShell 启动器以及依赖 `msvcrt`、CIM、`taskkill` 的 `start-all.py`。

Linux 迁移的前置工作：

1. 获取与当前发行版协议、数据格式匹配的 Linux 数据库和同步器。
2. 获取对应 Linux Python 原生 SDK；或另写兼容当前服务协议的客户端。
3. 确认数据快照、压缩算法和存储格式兼容，再迁移数据目录。
4. 获取 Linux 版官方 tunnel-client，保留 MCP 工具逻辑，替换 Windows 进程管理部分。
5. 为数据库和 Tunnel 编写 systemd 服务，为更新编写 timer，并确保更新期间先停止读写相关服务。
6. 重做完整链路验收。

仓库虽然提供 CMake 构建文件，但自行编译的示例服务不能据此保证兼容下载的发行包数据和全部 SDK 功能。
如果必须部署到 Linux，需要单独完成上述适配；本文不提供未经验证的“复制后直接启动”命令。

## 12. 回滚

如果服务器验收失败，先停止服务器上的本项目进程，再在原电脑运行原一键启动器。
同一 Tunnel ID 保持只有目标数据节点在运行。数据库若需恢复，先停服务，
再整目录恢复停止状态下的备份，不能只替换其中几张 `.ldb` 文件。
