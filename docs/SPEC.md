# 切片维修台操作

JSON 对象既用于命令行 `--file` 或 `--json`，也用于 Web 接口。每个命令只接受已声明的输入字段。读写取同一个 SQLite 台账。切片从 0 编号，请求中均用整数。字节采用小写十六进制表示，标准切片的真实长度由登记决定。错误响应为 `{"error": ..., "status": ...}`；选择守卫、底样冲突等可机读场景另带 `details`（CLI 打印到 stderr，HTTP 放在同一 JSON 体）。

## 条带与试录

`register-strip` 接收 `strip`、`station`、`tile_bytes`、`tiles`。条带由最多 128 个等宽切片组成，每片 1–1024 字节。每个条带只有一份不变的几何定义。`describe` 可附 `start` / `limit`，给出对应的半开字节范围。`locate` 用 `strip` / `byte` 找物理坐标。`list-strips`、`station-overview` 和 `capacities` 用于交接清单。

`start-run` 接收 `strip`、`run`、`sensor`。`record-capture` 接收 `strip`、`run`、`batch` 和 `rows`。每条 `rows` 包含 `slot`、三位开关串 `flags` 和有符号整数 `score`。同一次试录中，每个坐标和开关组合至多有一条读数。封样 `seal-run` 使读数不可更改。`observations` 可附 `slot`、`offset` 和 `limit`。`inspect-upload` 核对一个分片，`list-uploads` 分页列出分片。

## 对照与人工参考

`diagnose` 接收 `strip`、`run`，可指定 `control` 和 `trial`。默认比较 `000`、`111` 两组读数。仅在两个读数都存在时计算差值。`compare-slot` 另外需要 `slot`，`compare-runs` 读取同条带两次封样中共同观测到的读数差。

`mark-reference` 接收 `strip`、`run`、`slot`、`replacement`、`note`，登记一份不可改动的人工审核参考。`reference-material` 列出封样的参考，`reference-at` 回查单格。

### 三开关 B×C 交互诊断

`interaction`（别名 `interaction-report`、`triple-diagnose`、`three-switch`；CLI 与 HTTP 同名可用）接收 `strip`、`run` 和正整数 `threshold`，可选 `slot` 只看一个坐标。试录三位开关串依次代表 A、B、C，即 `000`..`111` 中字符从左到右的顺序。普通 `000`→`111` 差把三个开关的主效应与两两联动混在一起；本诊断只取 B 与 C 的交互在 A 两水平上的有符号变化，方向固定为开启减关闭：

```text
I_BC(A=a) = (y[a,1,1] - y[a,1,0]) - (y[a,0,1] - y[a,0,0])
delta     = I_BC(A=1) - I_BC(A=0)
```

证据必须来自同一份封样、同一坐标的全部八个组合。每行给出 `interaction: {a_off, a_on, delta}`、八组 `readings`、`missing_masks`、`evidence_complete`、`abs_delta`、`selected`、`decision`（`selected` / `below_threshold` / `missing_evidence`）以及该格的 `manual_reference` 与 `reference_ready`。缺任一组合时该格 `delta` 为 `null`、`selected` 恒为 `false`，不得自动选中；完整证据下算出的 `delta: 0` 是真实零值（顶层 `zero_delta_slots`），与缺证据明确区分。阈值为正整数，`abs_delta >= threshold`（含等号）即选中。顶层汇总 `selected_slots`、`complete_slots`、`missing_slots`、`zero_delta_slots`、`reference_ready_slots`、`repair_slots`（选中且该试录已有审核参考）与 `blocked_slots`（选中但缺参考）。

## 准备与安装

`prepare` 接收 `strip`、`run`、`work`、`slots` 和 `layout`。人工选择的每格都需要已有审核参考。`spans` 布局只写目标，连续目标合并为一个指令。`stripe` 布局从第一个目标写到最后一个目标。`estimate` 可附 `limits`，给出两种布局各自的 `commands` 及原始 `payload_bytes`。`inspect-plan` 和 `inspect-ranges` 回查指定 `work`，`list-work` 查看当前工单列表。准备工作不改变活动图像。

`prepare-interaction`（别名 `prepare-threshold`、`prepare-from-diagnosis`；向通用 `prepare` 只传 `threshold` 而不传 `slots` 时走同一入口）接收 `strip`、`run`、`work`、`layout`、`threshold`。它直接复用同一封样的 `interaction` 结果选择坐标，值班员无须再次录入目标，且只使用该试录中已审核的参考切片。没有任何达到阈值的坐标时返回 409、`details.reason="no-selected"`；任一选中格缺少审核参考时返回 409、`details.reason="missing-reference"` 且 `details.blocked_slots` 列出缺项。两种情况都不写 staging、不返回凭证，绝不会把不全的工单装入缓存。成功时返回与 `prepare` 相同的不可变工单（含 `proof`、`targets[].before/after`、`instructions`、`commands`、`payload_bytes`）外加 `diagnosis` 摘要；`proof` 是后续进程激活所需的接收凭证。

布局选择：设备支持分段写时，目标稀疏或互不相邻应优先 `spans`——指令只覆盖目标坐标，原始载荷只含目标字节（三格每格 3 字节、选中 `[0,2]` 时为 2 条指令、6 字节载荷），代价是指令条数随连续段数增加。设备只接受整条带写、目标连续，或写指令条数受限/命令开销高于载荷时选 `stripe`——一条指令覆盖首末目标之间的整带（同例为 1 条指令、9 字节载荷，间隙字节也在载荷内）。`commands` 是实际写指令条数，`payload_bytes` 只计原始有效载荷字节，不计十六进制文本或 JSON 开销；`estimate` 可同时对比两种布局与设备限额余量。

`activate` 用 `strip`、`work` 及准备返回的 `proof` 安装工单，同一凭证可在后续进程衔接。接收端依次校验 proof、封样绑定、几何与工单记账，再逐格核对 `targets[].before` 与当前缓存：若全部目标底样仍与准备时一致，即使独立地图层在备单之后只发布了未选中坐标、当前 `generation` 已前进，也会按当前图像重基（rebase）生成实际写指令——`spans` 载荷不变；`stripe` 带内非目标间隙改取当前缓存字节，从而保留已生效的邻格内容。安装与版本、收据在同一事务完成；返回与收据包含 `merge.mode`（`exact` 或 `rebase`）、`merge.preserved_neighbor_slots`、实际 `executed_writes`、带 `bytes` 的 `delivery` 以及 `writes` 计数。若任一需要修的坐标已偏离准备时看到的底样，接收端返回 409、`details.reason="target-drift"` 与逐格冲突明细，事务回滚并保留现有图像/版本，且不产生收据。同一 `proof` 重复激活返回原收据（`replayed=true`），不同凭证仍按 409 拒绝。`preview` 使用完全相同的合并与冲突判定但不发布。`receipt`、`render-receipt` 和 `compare-receipt` 回查实际安装与当前材料。独立发布端用 `publish-layer` 指定 `strip`、`source`、`expect_generation` 及 `tiles`（每条含 `slot` / `data`），在当前版本上更新自己的切片。

## 当前生效内容

`read-image` 读取渲染端的实际切片和版本。`read-slots` 按坐标读取物料，`image-bytes` 按半开范围查看拼接的物理条带。`tile-digests`、`verify-image` 和 `match-material` 提供材料校验。`timeline`、`check-work`、`inspect-version`、`inspect-head`、`slot-history` 和 `publications` 查询台账。
