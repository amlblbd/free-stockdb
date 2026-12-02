# ChatGPT 网页连接本地 StockDB

本目录使用 OpenAI Secure MCP Tunnel，连接本机发行版 StockDB。
本地 MCP 已验证行情和 MA 查询。账号关联和网页端调用成功后，才算完整接通。

## 每次开机一键启动

把完整运行密钥单独放在项目根目录 `tunnel_api_key.txt` 中，然后双击根目录
`start-stockdb.cmd`。密钥文件已加入 Git 忽略规则。

启动器按顺序执行：停止本项目已有的隧道与数据库；运行发行包更新器；等待启用目录获得新清单，
检查所有清单文件的大小和 SHA-256；停止常驻托盘的更新器；后台启动数据库并执行 SDK 查询；
从密钥文件加载凭据，后台启动 Tunnel，并请求 `/readyz` 验证。

显示 `READY` 后，可以关闭启动窗口，网页继续使用已添加的插件。
再次双击会先停止并重启本项目的服务；重复并发点击会被启动锁拦截。
密钥仅经子进程环境传递，不写进命令行或生成的隧道配置。

启动日志保存在 `.tools/startup/<启动时间>/`，最新成功状态在 `.tools/startup/latest.json`。
更新失败或超时会停止后续启动；Tunnel 启动失败时数据库可能已经运行，修正后可重新双击。
数据更新默认最多等待 30 分钟，如需更长可执行：

```powershell
python integrations/chatgpt/start-all.py --update-timeout 7200
```

已有 `stockdb/data/disable` 会使更新器跳过该目录，启动器尊重这个设置。
当前配置实际更新 `data1`，不会自行移除 `disable` 或改变数据源。

## 本机准备

保持 `stockdb/stockdb.exe` 运行，数据库默认端口 `127.0.0.1:7899`。
本机 Python 为 `E:/python/python.exe`（3.9）。
官方 Windows tunnel-client v0.0.21 已放在 `.tools/tunnel-client/bin/`，ZIP 已核对官方 SHA-256。

提供的工具：

- `stockdb_get_data`：股票/ETF 日、周、月、分钟行情，含复权选项。
- `stockdb_get_indicators`：MA、MACD、KDJ、RSI、BOLL，使用 SDK 默认参数。
- `stockdb_get_boards`：行业/概念映射，ETF 没有板块结果也可能是正常情况。

每次最多返回 1000 行，截断时 `truncated=true`，返回所选日期范围的最新记录，按日期升序排列。
分钟查询每次最多跨 31 天；日/周/月查询最多跨 3660 天。大范围查询需要分段。
指标只使用指定日期窗口计算，应额外包含较早日期用于预热；不足窗口的指标为 null。
本服务只查询本地行情和计算指标，不包含任意代码执行、数据库写入或完整策略回测。

## 账号端配置

1. 打开 https://platform.openai.com/settings/organization/tunnels 创建隧道。
2. 确认该隧道关联你要使用的 ChatGPT 工作区，记下 Tunnel ID。
3. 在 https://platform.openai.com/settings/organization/api-keys 创建运行密钥。
   密钥对应身份需要 Tunnels Read + Use；创建/管理隧道需要 Tunnels Read + Manage。
   不要把密钥发送到聊天，不要使用管理员密钥运行此服务。

从项目根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\integrations\chatgpt\start-tunnel.ps1
```

脚本会询问 Tunnel ID，并通过隐藏输入询问运行密钥。密钥仅传入当前进程环境，
写入 `.tools/tunnel-client/profiles/` 的配置使用环境变量引用，不包含密钥字面值。
脚本检查连接后前台启动隧道；保持窗口打开，Ctrl+C 停止。
重复运行会重建本目录专用的 `local-stockdb` 配置。

在 ChatGPT 添加自定义 MCP 服务器：

- 名称：`本地股票数据库`
- 连接方式：`Tunnel`
- 隧道：选择上面同一个 Tunnel ID。
- 本地 MCP 本身未配置 OAuth；隧道访问由 OpenAI 账号和隧道权限控制。

创建后，在目标对话中启用该工具，测试：

> 使用本地股票数据库，查询 512040 从 20261101 到 20261201 的日线，最多返回 5 条，并说明实际数据日期。必须调用 stockdb_get_data，不要使用联网搜索行情。

网页显示工具调用并返回真实结果后，连接才算完成。
如果隧道未出现在列表中，核对工作区关联和 Tunnels Read + Use 权限。

官方文档：https://developers.openai.com/api/docs/guides/secure-mcp-tunnels
