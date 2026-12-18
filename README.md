# XMAT 系统库维护 Skill

用于维护 XMAT 上位机导出的 `.xmatclib` 和 `library.data`。可以查看图形化配置、系统状态、ST 功能块及其外部 SO 绑定，生成修改后的预览包，并核对 IEC 类型与 C 结构布局。仓库附带 ModbusLib 的对照表，其他采用相同导出格式的系统库可以建立自己的对照表。

## 安装到 Codex

```bash
git clone https://github.com/Jony1211-lab/xmat-system-library.git \
  "${CODEX_HOME:-$HOME/.codex}/skills/xmat-system-library"
```

在 Codex 中用 `$xmat-system-library` 调用，可直接指定要检查的库包和范围。

> 使用 $xmat-system-library，对照 include/export 和包内 SO，检查 ModbusLib 的配置与 ST 指令。如果发现布局差异，列出相关成员和偏移。

工作流程见 [SKILL.md](SKILL.md)。

## 在命令行检查库包

脚本需要 Python 3.10 或更新版本。`check_abi.py` 额外依赖 `pyelftools`。

从仓库根目录运行，将 `PKG` 换成实际库包路径。

```bash
PKG=./ModbusLib-0.0.0.6.xmatclib

# 查看整个包的元数据、类型和文件摘要
python3 scripts/xmatlib.py "$PKG"

# 查看指定 ST 功能块的参数、内部成员和 SO 入口
python3 scripts/xmatlib.py "$PKG" --type Modbus_Master

# 导出配置类型清单，供审查或生成预览包
python3 scripts/config_types.py "$PKG" --folder Config > config.json

# 对照包内 SO 检查 ModbusLib 的类型布局和指令入口
python3 scripts/check_abi.py "$PKG" references/modbus.json
```

可以按 JSON 清单修改注释、初始值和隐藏属性，也可以从已有模板批量补齐配置类型。写入时用 `--out` 指定新的输出路径。[包格式与编辑操作](references/package.md)

## 用于其他系统库

准备目标库的上位机导出包、对应版本的 C 头文件和 SO，根据实际类型名、诊断基类和指令入口建立 JSON 对照表。[对照表格式与校验步骤](references/abi.md#迁移到其他系统库)

自动布局校验覆盖 64 位小端自然对齐。检查包内 SO 的布局需要 DWARF 调试信息，也可用同目标编译的调试对象核对 C 侧布局。导入效果、ST 编译和运行行为由上位机及 PLC 验证。[ModbusLib 实例](references/modbus.md)
