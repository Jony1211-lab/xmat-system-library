---
name: xmat-system-library
description: 维护 XMAT 上位机系统库 .xmatclib 和 library.data。用于新建或补齐系统库的图形化配置、系统状态、指令数据类型、ST 功能块及外部 SO 绑定，核对 IEC 61131 与 C ABI、诊断继承、隐藏属性、跨架构导出符号，生成预览包或迁移到其他总线库。适用于 ModbusLib 和采用相同序列化机制的其他 XMAT 库。
---

# XMAT 系统库维护

先识别目标库、工作目录、包、C 版本和用户授权的改动范围。仅分析时只读。修改时默认另建预览包，保留原包、未涉及的项目对象和二进制。不要把项目源码、上次导出的包、历史转译头和运行设备中加载的版本当成同一份。

## 先得到可复核的清单

`SK` 是此 SKILL.md 所在目录，`PKG` 指向用户指定的最新包。示例按已安装位置书写。用 Python 3.10+，只有 ABI 脚本需要 pyelftools。

```bash
SK="${CODEX_HOME:-$HOME/.codex}/skills/xmat-system-library"
WORK="$(mktemp -d)"
python3 "$SK/scripts/xmatlib.py" "$PKG" > "$WORK/before.json"
```

1. 看 `project`、`files`、`other_nodes` 和 `types`。核实库名、命名空间、版本、包内平台及源文件。`other_nodes` 非空时单独检查未知节点，保留未支持的对象。也能直接读取 XML 格式的 `library.data`。
2. 以当前公开头文件、运行时接口、实际调用处为 C 侧依据。上位机以同版本 IDE 的真实导出样例为准。对照 SO 的导出符号、DWARF 或同构建调试文件。三者不一致时指出冲突，避免猜测字段、基类或版本。
3. 明确改动会触及哪些数据类型、成员缓存、指令、诊断基类、配置全局变量、平台文件。读 [格式和编辑操作](references/package.md) 选择最窄的编辑方式。
4. 配置和状态按头文件依赖建立结构、枚举、联合、固定数组和指针。指令按接口、内部变量、缓存和绑定逐一核对。读 [C 与 IEC 对接](references/abi.md)。对 ModbusLib 再读 [Modbus 实例](references/modbus.md)，其他库使用自己的对照表。
5. 写入前复查改动范围。写入后重新读取新包，比较清单、原始非目标 XML 和非目标 ZIP 项的 SHA256。用下方命令核对布局。不要把发现的无关问题自动混入用户限定的修改。

```bash
python3 "$SK/scripts/xmatlib.py" "$PKG" --type Modbus_Master
python3 "$SK/scripts/check_abi.py" "$PKG" "$SK/references/modbus.json"
```

第二条仅适用于 ModbusLib 的 64 位预览。向其他系统库迁移时按 [对照表格式](references/abi.md#迁移到其他系统库) 建新 JSON，按目标构建确定 ABI。检查失败时区分原包已有问题、本次引入问题和无法验证的项目。不要用删除对照项来消除失败。

## 交付

- 写清输入与产物路径、改动清单、保留项、验证范围和异常证据。仅提供授权的交付件，不自动覆盖安装库、部署 PLC 或调整版本号。
- 建议在隔离工程导入、重新导出并复核 ID 和隐藏效果，完整编译后看真实转译头和 `SIZEOF`、成员地址差。按涉及的功能做最小联调，包括触发、完成、错误、停止再启动。逐项标明哪些已执行，哪些仍需 IDE 或设备。
- 发现结构尾部缺字段、错位、入口缺失或不匹配的诊断继承时，标明风险，避免把预览包描述为可直接上线。
