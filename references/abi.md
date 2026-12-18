# C 与 IEC 对接

## 用三方证据核对布局

| C 含义 | IEC 常用表示 | 关键检查 |
|---|---|---|
| 单字节布尔 | BOOL | 看目标 typedef 和编译器的实际宽度 |
| 8、16、32、64 位无符号数 | USINT、UINT、UDINT、ULINT | 位串或原始数据可用 BYTE、WORD、DWORD、LWORD，保留既有接口语义 |
| 8、16、32、64 位有符号数 | SINT、INT、DINT、LINT | 同宽也需核对符号和范围 |
| 枚举 | 指定底层类型 | 核对 C 编译选项和 sizeof，枚举项按名字与数值匹配，不按行号推算 |
| 固定字节区、char[N] | ARRAY[0..N-1] OF BYTE | 长度含结束符时计入 N。确认编码，区分单字符和字符串 |
| 指针 | POINTER TO T | 依据目标指针宽度，不把指针本身当作数据或数组 |
| 嵌套结构、联合 | STRUCT、UNION | 按值成员有对齐间隙，联合各项起点为零，尾部按最大对齐补齐 |
| ANY、开放数组、VAR_IN_OUT | 取同版 IDE 的真实转译头 | 确认描述符按值还是指针传递、大小、容量、下标、生命周期 |

1. 从公开 C 定义追到实际读写点。记录条件宏、枚举值、保留区、pack、各级数组单位、输入输出方向、指针所有权，以及诊断基类自动插入的字段。继承字段在 XML 不重复声明，在 C 中显式保留相应首字段。
2. 用同目标、同宏和同工具链编译带调试信息的布局探针，在隔离目录输出 .o，引用待检查类型以防调试信息被消除。对照真实上位机转译头的 `sizeof`、`_Alignof` 和 `offsetof`。检查嵌套类型、首尾成员及数组步长。不要执行来源不明的包、SO 或编译数据库里的任意命令。
3. `check_abi.py` 读取 XML，推算 64 位小端自然对齐，比较 ELF DWARF 类型种类、尺寸、有序字段名、偏移、宽度、枚举值以及选定的动态函数符号。直接检查包时，默认对每个 .so 要求对照表中所有入口。多个 SO 分工时拆分对照表并指定 `--so`。用 `--object` 时只对照指定 .o，跳过符号检查。无 DWARF 需另取同构建调试文件，探针不能证明已打包 SO 的版本。
4. 工具不会验证同宽不同语义、指针指向、所有类型编号、函数原型、全部成员缓存、运行时提供的符号、ST 逻辑、实际 IDE 内存布局或线程安全。位域、特殊打包、32 位、非标准传参需用专门探针。缺少证据时标记未验证。
5. 在隔离工程真正测试。导入后看配置类型是否按预期隐藏，公开指令是否可用，填写必选参数、编译链接，观察单次触发与重复触发、断开、错误复位、重新启动。异步传参保持缓冲区有效到完成或取消。检查设备配置和状态数组的实际提供方，避免同时定义同名全局符号。

## 创建 ABI 对照表

每个库的对照表随项目维护。用上位机导出的库名和类型名匹配 C 头文件中的类型与函数。以下示例假设库名为 `PumpLib`，配置结构为 `PumpConfig`，功能块为 `PumpStart`。替换为目标库的定义后保存为 `profile.json`。

```json
{
  "library":"PumpLib",
  "types":{"PumpConfig":"pump_config_t","PumpStart":"pump_start_fb_t"},
  "bases":{},
  "hidden_folder":"Config",
  "symbols":{"PumpStart":"pump_start"},
  "fields":{"PumpStart":{"Ready":"bReady"}}
}
```

- `types` 逐项映射 IEC 名到 C typedef 或标签，匿名结构可用 `outer_t.member.submember`。只验证列出的类型。清单外的类型会提示未核对，审查时补全应检查的新增类型。
- `bases` 用实测 ParentID 映射继承字段序列。普通无附加字段填空数组，诊断示例为 `[["DiagSourceId","UDINT"]]`。空 ParentID 不会添加字段。
- `special` 是特殊类型的 `[字节数, 对齐]`。`enum_prefix` 按枚举名映射 C 前缀，`fields` 逐项改名，先改名再加前缀。`symbols` 列入需要核对的外部 FB 入口。`hidden_folder` 指定需要隐藏类型的目录名。
- 先跑原包留基线，再用同样的对照表跑预览包，最后对比新增和消失的异常。若新接口已确认变化，更新副本中的对照项并记录依据。

```bash
python3 "$SK/scripts/check_abi.py" "$PKG" profile.json --so so/Linux_X64/libPump_x86_64.so
python3 "$SK/scripts/check_abi.py" "$PKG" profile.json --object "$WORK/layout.o"
```
