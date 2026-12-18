---
name: xmat-system-library
description: 解析和编辑 XMAT 上位机导出的 .xmatclib 与 library.data。用于维护图形化配置、系统状态、ST 功能块及外部 SO 绑定，核对 IEC 类型与 C ABI，生成预览包。
---

# XMAT 系统库维护

## 读取库包

确认目标库、导出版本和改动范围。将 `SK` 设为本文件所在目录，`PKG` 设为用户指定的库包或 XML 格式的 `library.data`。使用 Python 3.10+。

```bash
WORK="$(mktemp -d)"
python3 "$SK/scripts/xmatlib.py" "$PKG" > "$WORK/before.json"
```

检查 `project`、`files`、`types` 和 `other_nodes`。查看单个类型时追加 `--type` 和导出的类型名。用同版 IDE 的样例确认基类与成员属性，用对应版本的 C 头文件和 SO 核实接口。

## 编辑和验证

- 仅分析时只读。修改配置或指令时按[包格式与编辑操作](references/package.md)生成新文件，保留原有对象 ID，同步嵌套成员缓存。重新读取输出，核对修改范围和未涉及文件的 SHA256。
- 检查 ABI 时使用目标项目的 JSON 对照表及 `pyelftools`。缺少对照表时，根据实际导出和 C 定义[创建 ABI 对照表](references/abi.md#创建-abi-对照表)。将 `PROFILE` 设为对照表路径，对原包和预览包分别运行下方命令。

```bash
python3 "$SK/scripts/check_abi.py" "$PKG" "$PROFILE"
```

报告产物路径、已验证范围和具体差异。区分静态布局检查、IDE 导入编译和 PLC 运行结果。
