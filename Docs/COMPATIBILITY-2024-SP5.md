# SOLIDWORKS 2024 SP5 兼容矩阵

本机验收环境：

- SOLIDWORKS Premium 2024 SP5，rev `32.5.0`
- 简体中文界面
- Windows 11
- 上游基线 `hjbaard/SolidWorks-MCP v0.22.0`
- 本地版本 `0.22.0+sw2024.1`

## 已验证

| 区域 | 状态 | 证据 |
|---|---|---|
| 连接与版本识别 | 通过 | `get_status` 返回 `revision=32.5.0` |
| 零件建模 | 通过 | 自测方块、改尺寸、孔、圆角、圆柱、螺纹、材料、镜像、文字、删除特征 |
| STL 导出 | 通过 | 自测文件生成且非空 |
| STEP 零件导入 | 通过 | 自测体积 8000 mm³；无效默认模板已自动回退 |
| STEP 装配体导入 | 通过 | 两组件装配体导入后组件数量和位置保持 |
| 装配体建模 | 通过 | 完整集成测试覆盖组件、配合、运动、干涉、子装配体和测量 |
| 配合诊断 | 通过 | 2024 原生错误 51 在引用缺失时归一为 48，并保留 `solidworks_code=51`；真机回归通过 |
| 导入特征树 | 通过 | 排除导入零件中位于原点后的 `ConfigTableFolder`；STEP/X-T 真机回归通过 |
| 中文界面 | 通过 | 配合冲突断言使用实际返回的本地化配合名；真机回归通过 |
| GB 工程图模板 | 通过 | `gb_a4.drwdot` 指定模板、A4、第一角、1:2 比例出图 |
| 备份与恢复 | 通过 | 修改尺寸后关闭文档，从备份恢复并重开，体积恢复 |
| 批量计划 | 通过 | `new_part → add_box → get_mass_properties` 体积 8000 mm³ |
| 内存状态 | 通过 | 离线单测覆盖物理内存/提交量阈值和 `MEMORY_LOW`；只拦截重型操作，不拦截只读检查 |
| 计划校验 | 通过 | 未知工具、未知参数、空计划、遇错停止均有单测 |
| 备份文件格式 | 通过 | 时间戳备份、元数据、列表、确认恢复均有单测 |

## 测试统计

- 离线单元测试：`434 passed`
- SOLIDWORKS 自测：`15 / 15`
- 首轮完整集成测试：`369` 项，`364 passed / 5 failed`
- 失败项修复后真机回归：`5 passed`
- 最终完整集成测试：`369` 项，`366 passed / 3 failed`
- 最终 3 个失败项修正后真机回归：`3 passed`
- 结论：`369` 个集成用例均已验证通过（全套运行 + 修正后独立回归）

首轮 5 个失败项分别为：配合丢失面的原生错误码差异、STEP/X-T 导入各 1 个文件夹计数差异、中文配合名断言，以及低内存警告取消后的连带打开失败。修复后单独真机回归 `5 passed`。

最终回归的 3 个失败项为：批量计划测试保留空零件造成的内存干扰，以及内存保护误将只读打印/干涉检查列为重型操作。测试隔离和策略已修正，单独真机回归 `3 passed`。

## 已知限制

- 上游完整测试套件原本只在 SOLIDWORKS 2027 SP0 上运行；本分支新增 2024 SP5 真机验证。
- 长时间单个 SolidWorks 进程仍可能累积提交内存；内存保护会在重型操作前拦截，测试脚本使用每批重启规避。
- 自动备份依赖源目录可写；只读目录不会阻断建模，但显式备份会报告错误。
- 恢复备份会拒绝覆盖有未保存修改的当前文档。
- 本分支不提供任意 Python/VBA/Java 执行工具。

## 复现命令

```powershell
# 离线测试
.\.venv\Scripts\python.exe -m pytest -q -m "not solidworks" -p no:cacheprovider

# SOLIDWORKS 自测（先打开 SOLIDWORKS 2024）
.\.venv\Scripts\python.exe -m solidworks_mcp.server --selftest

# 完整集成测试，每批 8 项并重启 SOLIDWORKS
.\.venv\Scripts\python.exe scripts\run_sw2024_suite.py --batch-size 8 --output-dir _test-results
```
