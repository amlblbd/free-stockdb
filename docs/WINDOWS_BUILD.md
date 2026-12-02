# Windows 本地编译与启动

## 编译环境

- Visual Studio 2022，安装“使用 C++ 的桌面开发”和 Windows SDK。
- Git，以及 VS 自带或 PATH 中的 CMake。
- 项目根目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

脚本自动查找 VS2022，使用 x64 编译，并在 `.tools/` 下安装 vcpkg、构建工具和依赖。
第一次运行需要联网；不需要将旧版 VC6 的 cl.exe 或 MinGW 加入构建环境。
依赖采用 `x64-windows-static`：LevelDB（Snappy、Zstd）、curl、OpenSSL。
`.tools/` 和 `cpp/build/` 已忽略，不提交到 Git。

生成文件位于 `cpp/build/Release/`：

- `stockdb.exe`：数据库 HTTP 服务。
- `stockdb_updater.exe`：数据库快照同步与校验工具。
- `stockdb_example.exe`：C++ 客户端示例与指标计算演示。

Debug 构建使用 `build.ps1 -Configuration Debug`。

## 启动

从项目根目录执行，保持终端打开，Ctrl+C 停止：

```powershell
.\cpp\build\Release\stockdb.exe --host 127.0.0.1 --port 7899 --data .\data
```

另开终端检查 HTTP 服务：

```powershell
Invoke-RestMethod 'http://127.0.0.1:7899/'
```

应返回 `status=ok`、`engine=StockDB/LevelDB`。首次启动可以创建空数据库，
服务启动成功不表示已经有股票行情。源码服务通过上述命令行参数配置，未读取根目录的 `stockdb.conf`。

## 同步真实行情

当前仓库的 `sync_url.txt` 只有注释，需要自行获取有效的数据镜像地址。
先停止数据库，再在该文件中加入镜像根目录，执行：

```powershell
.\cpp\build\Release\stockdb_updater.exe --sync --target .\data
.\cpp\build\Release\stockdb_updater.exe --verify --target .\data
```

两步均确认成功后，再启动数据库。镜像必须提供 `manifest.txt`，格式见 [DATA_SOURCE.md](DATA_SOURCE.md)。
更新器输出的 `Failed files` 也需要检查；当前实现的同步退出码不能单独证明全部文件成功。

## 当前源码的功能边界

编译成功不等于 README 中全部功能已经实现：

- 这些 CMake 目标不会生成 Python 的 `stockdb.pyd`，Python 原生 SDK 仍需独立获取匹配的二进制模块。
- C++ 客户端的 `get_stock_list`、`get_kdata`、`get_factors` 目前返回空集合，`connect` 未真正连接服务。
- HTTP 服务目前只实现部分命令，指标端点主要是 MA5 示例；不能据此认为完整支持 39 种指标或全部原生 SDK 协议。
- 当前 HTTP 参数解析没有 URL 解码，中文和复杂表达式查询需进一步完善。

因此可先通过 HTTP 健康检查、临时数据库读写、更新器本地快照同步验证构建产物。
