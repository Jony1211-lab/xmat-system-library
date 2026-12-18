# 包格式与编辑操作

## 看懂导出物

把包当作数据，只读 ZIP 项，不执行包内文件。主文件是带 BOM 的 UTF-8 XML `library.data`。`body/assemblys`、`types` 和项目树要一起保留。`types/item` 的 `id` 对应对象 `b@t`，`fields/item` 的 `id` 对应属性 `p@f`。`p@v` 存简单值，枚举常在子元素 `a@v`，`e` 是集合，`b` 是对象。空值 `t="d"` 和空字符串不同。导出顺序或程序集变化会重排类型号，按类名和字段名解析。

| 对象 | 要保留的身份和关联 |
|---|---|
| 项目和文件夹 | `Id`、`Name`、`Children`、命名空间、库依赖及平台目录 |
| Struct / Enum / Union / FB | 项目节点 `Id` 与类型 `InternalTypeId` 分开管理，`Name` 和 `TypeName` 对齐 |
| 成员 | `MemberId` 标识该行，`MemberTypeId` 指向基础类型编号或用户类型 ID，指针和数组遵循同版样本 |
| 继承及缓存 | `ParentID` 表示基类。`CurrentTypeMembers` 可能有多层副本，缓存的成员 ID 有时会重新生成 |

原有对象维持身份。新对象使用新 GUID，注意样本中的连字符、花括号和大小写。`typedId` 属于序列化元数据。不跨包复制 `b@t`、`p@f` 或整个程序集注册表。缺新类型样例时，优先在同版 IDE 新建一个最小示例并重新导出。对不支持的项目对象维持原始字节。

## 只改注释、初始值、隐藏或入口

以下示例仅在需要对应改动时使用。将 JSON 保存为 `$WORK/edits.json`。

```json
[
  {"type":"MB_OPTION","member":"ErrorClear","field":"Comment","value":"通信出错时清除接收数据"},
  {"type":"Modbus_Master","member":"_async","field":"Attribute","value":"attribute 'hide'"}
]
```

```bash
python3 "$SK/scripts/xmatlib.py" "$PKG" --edit "$WORK/edits.json" --out "$WORK/edited.xmatclib" > "$WORK/after.json"
```

- 成员可改 `Comment`、`InitialValue`、`Attribute`。值用字符串，初始值采用目标 IEC 字面量。工具检查同名类型引用缓存，遇到不同的覆盖值会停下。再检查 `CommentOverrides` 和 `InitialValueDrafts`。
- 不写 `member` 时可改 `TypeComment`、`TypeAttribute`、`ExternalSoFilePath`、`ExternalSoFunctionName`。改入口还要验证所有目标平台的函数签名。修改绑定不会复制 SO。
- 隐藏使用 `attribute 'hide'`，无花括号。成员还要同步 `AttributeObject.RawText` 和 `IsHidden`。不要批量改写范围外的历史属性。保护过的 POU 通过原编辑器修改。
- 工具以独占方式写新文件。遇到节点不能逐字节定位、复杂属性、已存在的输出文件等情况，检查原因并换用同版 IDE。不能直接全局字符串替换。

## 补齐或调整配置

`config_types.py` 针对一个已有目录下一级分组中的隐藏类型。对局部修订优先使用上面的定点修改。批量生成时先导出现状，完整审查 JSON，再应用到该库的副本。

```bash
python3 "$SK/scripts/config_types.py" "$PKG" --folder Config > "$WORK/config.json"
# 根据目标头文件修订 config.json 后再运行
python3 "$SK/scripts/config_types.py" "$PKG" --apply "$WORK/config.json" --out "$WORK/config.xmatclib"
python3 "$SK/scripts/config_types.py" "$WORK/config.xmatclib" > "$WORK/actual.json"
```

清单根字段为 `library`、`folder`、`types`。每个类型给出 `group`、`kind`、`base`、`comment`、`rows`。Struct 的 base 取真实 ParentID，Enum 填底层类型，Union 留空。成员行顺序就是布局顺序。下例只展示一个条目，合并到原清单后使用。

```json
{
  "example_config_t": {
    "group":"SerialConfig",
    "kind":"Struct",
    "base":"{7AC5A710-3012-46EA-A458-9FC241A8C361}",
    "comment":"串口配置",
    "rows":[["enable","BOOL","使能","FALSE"],["name","ARRAY[0..15] OF BYTE","名称",null]]
  }
}
```

Enum 行的第二列是十进制字符串值，后两列为注释和 null。Union 行无初始值。支持同包中已有样本的基础类型、清单内嵌套类型、单层指针及从零开始的一维固定 BYTE 数组。需要相应种类的已填成员模板、基类样本和数组样本。先登记所有类型 ID，再展开按值依赖。指针不递归展开。工具保留同名对象 ID，重建组内成员与缓存。不要用它保留逐实例覆盖、特殊属性、地址、非标准数组或目录外部的缓存。删除、重命名或带以上情况时使用 IDE 定向修改。对比清单时按 JSON 语义比较，数组顺序必须相同。

## 新建或修改指令

1. 在 `CommandDataType` 或目标库对应目录确认依赖类型。新 FB 先由 IDE 建同种类、同继承关系的样例，保留访问权限、保护、POU 元数据和所有关联。创建独立对象要更新节点 ID、类型 ID、成员 ID、源标题、类名和外部入口，清理模板的断点与私有初始化痕迹。
2. `FBMetaObject → CurrentPOUFbTypeInfo → _memberCollection → _members` 是声明。按 `UIMemberIndex` 审核，原 XML 的物理顺序可能不同。逐行核对 `MemberCategory`、类型、地址、初始值、必填、网络公开、保持、常量、隐式标记和注释。内部状态用隐藏 `VAR`，布局照 C。
3. 查看 `SourceObject`。对于真正的 ST 实现，核对 `STSource.Title/TextSource`、局部声明、调用依赖、标记和断点，使用 IDE 重编。外部功能块的源正文可以为空，核对 `ExternalSoFilePath`、`ExternalSoFunctionName`、`IsExternalSoRuntimeProvided` 以及平台文件节点。避免把外部函数改写成空 ST 实现。
4. 只在确认 C 末尾增加普通标量状态时，可复用同包的空白标量成员，示例见 [Modbus 实例](modbus.md)。变更中间字段或参数方向时应重新核对后续全部偏移。

## 更换二进制与交付

需要更换 SO 时先核对 `readelf -h -d -Ws`、架构、目标 ABI、导出入口和未解析依赖。只按明确的平台路径替换授权文件，使用 `ZipFile(...,"x")` 和原始 ZipInfo 重打包，保留文件顺序、注释、其他项内容和目录结构。增加平台还需对应的上位机平台目录节点和文件 ID。若包带签名或附加校验，走原厂打包流程。最后对新包执行 CRC、SHA256 差异检查，重读元数据并跑布局验证。
