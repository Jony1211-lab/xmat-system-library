# ModbusLib 实例

使用 [modbus.json](modbus.json) 作 0.0.0.6 配置预览包的 64 位对照基线。后续版本先重新核对当前文件。以项目根目录为起点，确认手工样本 `temp/ModbusLib-0.0.0.6.xmatclib` 和补全版 `temp/配置预览/ModbusLib-0.0.0.6.xmatclib` 的区别。旧 `temp/sys_define_types.h` 已过时。包版本、SO 版本和 `XMAT_CONFIG_VERSION` 分别维护。

## 配置和状态

| 目录 | 基线数量 | 重点 |
|---|---:|---|
| ComConfig | 10 | `com_config.h`，串口模式、角色、物理参数、自由格式、协议联合。parity 是 ASCII 字节 |
| NetConfig | 9 | `net_config.h`，网卡信息、端点、TCP 和 UDP 参数、协议联合 |
| IOConfig | 3 | `xmat_io_span.h`，本地区域、访问单位，BIT 偏移按位，其余按字节 |
| TransportConfig | 5 | `xmat_modbus_types.h`、`mbg_config.h`，传输类型和 TCP、串口参数，含匿名结构与联合 |
| MbgConfig | 7 | `mbg_config.h`，功能码、触发策略、远端范围、通道、设备、设备列表 |
| PortConfig | 3 | `xmat_modbuslib_config.h`，模式和两类端口配置，核对 version、size、reserved |
| SystemStatus | 7 | `xmat_modbuslib_sysvar.h`，通信状态、设备状态和端口状态，单独核对发布者和刷新时点 |

上述头文件在 `include/export`。44 个隐藏类型包括 13 个枚举、28 个结构和 3 个联合。本次 64 位样本中 COM 与 NET 配置分别为 352 和 96 字节，图形化设备和通道分别为 280 和 136 字节。`channels`、`devices`、`slave_status` 指向数组，`binding_id` 表示绑定地址。核对长度单位、数组有效期和任务绑定。

- 普通 `_.__BUS_STRUCT` 及诊断 `_.__BUS_DIAG_STRUCT` 的真实 ID 见对照表。`mbg_device_config_t`、`xmat_modbuslib_com_config_t`、`xmat_modbuslib_net_config_t` 使用诊断基类，上位机自动插入 `DiagSourceId`，C 首字段显式写 `RTS_UI32 DiagSourceId`。
- `include/xmat_modbuslib_init.h` 声明 `xmat_modbuslib_com_config_src[10]`、`xmat_modbuslib_net_config_src[5]`。`include/xmat_modbuslib_resource.h` 定义端口数。5 组状态符号为 `_XJ_COM_Modbus_Master`、`_XJ_COM_Modbus_Slave`、`_XJ_COM_Free`、`_XJ_NET_Modbus_Master`、`_XJ_NET_Modbus_Slave`。上位机提供这些实例，添加类型本身不会创建它们。
- 从完整预览导出配置清单，审查后可用 `config_types.py --apply` 应用到同库的最小样本包。不要将完整历史清单直接灌入新版本。

## 指令

`CommandDataType` 有 19 个依赖类型。重点查看 `MB_OPTION`、`MB_SESSION`、`MB_REQUEST`、`MB_ASYNC_TASK`、`MB_ASYNC_STATE`、`FB_State` 和各指令枚举。关联 `include/export/command_config.h`、`xmat_async_task.h`、`src/command/fb_layout_check.c` 与实际函数实现。后者的手写布局断言仍要对照真实导出。

| FB | 实际核对项 |
|---|---|
| Modbus_Connect、TCP_Connect | Enable、参数、Ready、InstanceID、掉线再连接，TCP IP 固定数组 |
| Modbus_Master、TCP_Client | Execute 上升沿，Option、Size、Data、Done/Busy/Error、异步内部状态和缓冲区寿命 |
| Modbus_Slave、TCP_Server | Enable、句柄、站号、四区指针与数量。用真实读写验证，Ready 单独无法证明映射正确 |
| SerialSend、SerialRcv | 端口、长度、超时、收发状态、_ticket，开放数组 VAR_IN_OUT |
| ETH_Send、ETH_Rcv | `src/command/Command_FreeEth.c` 的 stFreeInstEthSend/Rcv，字段别名和内部控制变量见对照表 |

前八个 FB 的诊断基类为 `_.__BUS_DIAG_FB`，XML 隐式插入与 C 显式首字段规则相同。两个 ETH 样本 ParentID 为空，应保留。普通 `_.__BUS_FB` 的 ID 另取实际样本。10 个 FB 均绑定外部 SO，包中 x86_64 文件名不能直接推导 ARM64 加载策略，各平台分别检查。`MB_Function` 的 7 和 8 对应写多个线圈和寄存器，线上功能码为 15 和 16。`Data : ANY` 在主站请求里是 VAR_INPUT 内联描述符，本基线占 280 字节，传实际变量。自由格式 `ARRAY[*] OF BYTE` 的 VAR_IN_OUT 是描述符指针。两者与从站的裸地址传参分开处理。

### 已修复的末尾隐藏标量

0.0.0.6 预览包曾缺少 `Modbus_Master._monitor_source_id`。C 侧已经在 `_async` 后使用这个字段，修复后的包将它作为第 16 个成员写入，类型为 `DWORD`，索引为 15，并沿用该 FB 私有变量的隐藏属性。当前包的 ABI 检查应通过。

```bash
python3 "$SK/scripts/check_abi.py" \
    "$PKG" "$SK/references/modbus.json"
```

如果再次发现 IEC 大小为 448、C 大小为 456，说明包没有包含该成员。只在确认 C 头文件和 SO 属于同一版本时修复，修复后还要核对 `SIZEOF(Modbus_Master)`、成员偏移、隐藏状态、成员缓存和两个架构的动态库。
