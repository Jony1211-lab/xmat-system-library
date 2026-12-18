# XMAT 系统库维护 Skill

用 Codex 查看和编辑 XMAT 上位机导出的 `.xmatclib` 库包或 `library.data`，核对图形化配置、系统状态、ST 功能块和动态库接口。

## 安装

需要 Python 3.10 或更高版本。检查 ABI 时还需安装 `pyelftools`。

```bash
git clone https://github.com/Jony1211-lab/xmat-system-library.git \
  "${CODEX_HOME:-$HOME/.codex}/skills/xmat-system-library"
```

## 使用

在 Codex 中指定库包和任务，例如

> 使用 $xmat-system-library 检查当前项目的库包，对照 C 头文件和包内 SO，列出配置结构和 ST 功能块中缺失或偏移不一致的成员。

也可以在仓库根目录直接运行脚本。将 `PKG` 设为本地库包路径，`profile.json` 由目标项目提供。

```bash
PKG=./example.xmatclib
python3 scripts/xmatlib.py "$PKG"
python3 scripts/check_abi.py "$PKG" profile.json
```

- [编辑配置与指令](references/package.md) 介绍如何修改成员属性、导出配置清单和生成预览包。
- [创建 ABI 对照表](references/abi.md#创建-abi-对照表) 介绍如何映射 IEC 类型、C 结构和外部函数。自动布局检查适用于 64 位小端自然对齐，检查 SO 布局需要 DWARF 调试信息。
