# SolidWorks 2024 SP5 MCP 本地分支验收说明

## 1. 项目位置与基线

- 项目目录：本地 clone 目录（发布版本不记录本机路径）
- Git 分支：`sw2024`
- 上游基线：`hjbaard/SolidWorks-MCP` 的 `v0.22.0`（提交 `ae04021`）
- 本地版本：`0.22.0+sw2024.1`
- 本机环境：Windows 11、SOLIDWORKS Premium 2024 SP5（rev `32.5.0`）、简体中文界面
- Python：项目虚拟环境 `.venv\Scripts\python.exe`（3.12.15）

这是上游的社区 fork，只发布在 GitHub：<https://github.com/VincentLF0615/solidworks-mcp-2024>（分支 `sw2024`）；没有发布到 PyPI 或 MCP Registry，也没有改动上游仓库。

选择该上游作为基线的主要原因：COM 接口有类型库绑定、建模结果回读几何验证、失败自动回滚、没有任意代码执行工具，并且已有 2024 SP5 自测记录。

## 2. 本次修复的关键问题

### STEP 导入失败

现象：上游自测 `STEP export and import` 失败，返回 `error 1, no reason given`。

根因：SOLIDWORKS 2024 的默认零件/装配体模板路径指向不存在的文件：

- `...\templates\零件.prtdot`
- `...\templates\装配体.asmdot`

`NewPart()` / `NewAssembly()` 会静默回退，但 `LoadFile4()` 不会回退，直接返回通用错误 1。

修复：导入前临时把无效的默认模板路径替换为磁盘上真实存在的模板，导入后恢复用户原设置。已实测：

- 零件 STEP：导入成功，体积 8000 mm³
- 装配体 STEP：导入成功，组件数量和位置保持
- 3D Interconnect 开/关两种情况均可导入

### 2024 特征树与配合诊断差异

- 导入零件时，2024 可能把 `ConfigTableFolder` 放在原点之后；`list_features` 现在排除文件夹，只报告真实建模特征。
- 配合丢失面时，2024 可能返回原生错误 51；服务会检查配合实体的引用，确认缺失后返回统一的 48/`gone` 诊断，同时保留 `solidworks_code=51`。
- 中文界面的配合名是本地化名称；冲突诊断保留真实名称，验收断言不再硬编码英文 `Angle1`。

## 3. 新增能力

| 能力 | 说明 |
|---|---|
| 内存保护 | 监控物理内存和 Windows 提交量；重型操作前提交量过低时返回 `MEMORY_LOW`，避免 SolidWorks 弹“系统内存极低”警告 |
| 空闲文档清理 | `close_idle_documents(confirm=true)` 只关闭已保存、非当前、非活动、可见的文档；脏文档和隐藏组件保留 |
| 自动备份 | 首次修改已保存文档前，自动在源文件旁的 `.solidworks-mcp-backups\` 创建带时间戳的备份 |
| 备份管理 | `backup_current_document`、`list_backups`、`restore_backup` |
| 批量计划 | `execute_plan` 按顺序执行普通 MCP 工具，支持 `dry_run` 和遇错停止；没有任意代码执行步骤 |
| GB 工程图 | `list_drawing_templates` 列出真实模板；`make_drawing` 支持指定 `.drwdot`、A0–A4、第一/第三角、比例 |
| 分批测试脚本 | `scripts/run_sw2024_suite.py` 每批启动新的 SolidWorks，避免长时间运行导致提交内存累积 |

## 4. 快速验收

### 4.1 启动 SolidWorks

先手动打开 SOLIDWORKS 2024，并保持运行。MCP 连接的是正在运行的实例，不会自动启动它。

### 4.2 运行自测

在项目目录执行：

```powershell
.\.venv\Scripts\python.exe -m solidworks_mcp.server --selftest
```

预期最后一行：

```text
15 of 15 checks passed.
```

自测会创建临时零件并和手算体积比对，最后不保存关闭。

### 4.3 检查 ZCode MCP

ZCode 用户配置已加入 `solidworks-2024`：

- 配置文件：ZCode 用户级 MCP 配置（具体路径因用户环境而异）
- 启动器：项目 `.venv\Scripts\python.exe -m solidworks_mcp.server`

如果 ZCode 已经打开，需要重启 ZCode 或重新加载 MCP 配置。连接后应先调用 `get_status`，确认：

```json
{
  "ok": true,
  "connected": true,
  "revision": "32.5.0",
  "active_document": "..."
}
```

`client-config.json` 用 `uvx` 直接从 GitHub 仓库启动，可复制到其他 MCP 客户端。

### 4.4 推荐验收用例

1. **基础建模**
   - `new_part`
   - `add_box(40, 20, 10)`
   - `add_hole(6, 10, 10)`
   - `get_mass_properties` 应返回约 `7717.257 mm³`

2. **STEP 导入**
   - 创建一个方块并 `export` 为 `.step`
   - `close_part`
   - `open_part` 导入该 STEP
   - 检查 `solid_bodies == 1`、体积约 `8000 mm³`

3. **GB 工程图**
   - 保存零件
   - `list_drawing_templates` 应列出 `gb_a0.drwdot`–`gb_a4p.drwdot`
   - `make_drawing(path, paper_size="A4", first_angle=true, scale=0.5)`
   - 返回 `projection == "first-angle"`、`scale == "1:2"`

4. **批量计划**
   ```json
   [
     {"tool": "new_part", "args": {}},
     {"tool": "add_box", "args": {"width_mm": 40, "height_mm": 20, "depth_mm": 10}},
     {"tool": "get_mass_properties", "args": {}}
   ]
   ```

5. **备份恢复**
   - 保存零件
   - `backup_current_document`
   - 修改尺寸
   - 关闭文档
   - `restore_backup(backup_path, confirm=true)`
   - 重新打开后体积应恢复

### 4.5 完整集成测试

先关闭所有 SolidWorks 窗口，再执行：

```powershell
.\.venv\Scripts\python.exe scripts\run_sw2024_suite.py --batch-size 8 --output-dir _test-results
```

脚本会自行启动和关闭测试用 SolidWorks；如果检测到已有实例，会直接拒绝运行。

## 5. 测试结果

- 离线单元测试：`434 passed`
- SOLIDWORKS 自测：`15 of 15 checks passed`
- 新增功能真机测试：装配体 STEP、GB 工程图、备份恢复、批量计划均通过
- 首轮完整 SolidWorks 集成测试：`369` 项，`364 passed / 5 failed`
- 5 个失败项修复后真机回归：`5 passed`
- 最终完整 SolidWorks 集成测试：`369` 项，`366 passed / 3 failed`
- 最终 3 个失败项修正后真机回归：`3 passed`
- 结论：`369` 个集成用例均已验证通过（全套运行 + 修正后独立回归）

完整测试采用每批 8 个测试、每批重启 SolidWorks 的方式，避免单次长时间运行触发低内存警告。

## 6. 已知限制

- 上游仍是 `0.x`，工具名和参数约定未来可能变化；本分支固定在 `v0.22.0` 基线上。
- MCP 需要 SOLIDWORKS 已手动启动，并且当前 Windows 用户已登录桌面。
- 没有“执行任意 Python / VBA / Java”工具；计划执行也只能调用白名单内的普通工具。
- 自动备份失败（例如源目录只读）不会阻断建模，但显式 `backup_current_document` 会报告错误。
- `restore_backup` 会拒绝覆盖有未保存修改的当前文档；先保存或关闭再恢复。
- 内存保护阈值针对本机 32 GB 内存、4 GB 分页文件的环境设置，可通过环境变量调整：
  - `SOLIDWORKS_MCP_MEMORY_MIN_FREE_MB`
  - `SOLIDWORKS_MCP_MEMORY_CRITICAL_FREE_MB`

## 7. 常用文件

- `src/solidworks_mcp/session.py`：SolidWorks COM 操作、模板回退、备份、内存状态
- `src/solidworks_mcp/server.py`：MCP 工具入口和批量计划白名单
- `src/solidworks_mcp/memory.py`：内存/提交量探测与保护
- `src/solidworks_mcp/backups.py`：备份、列表、恢复
- `src/solidworks_mcp/planning.py`：批量计划校验与执行
- `scripts/run_sw2024_suite.py`：分批集成测试
- `client-config.json`：可复制到其他 MCP 客户端的配置
