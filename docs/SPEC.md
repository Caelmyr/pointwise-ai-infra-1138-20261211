# 切片维修台操作

JSON 对象既用于命令行 `--file` 或 `--json`，也用于 Web 接口。每个命令只接受已声明的输入字段。读写取同一个 SQLite 台账。切片从 0 编号，请求中均用整数。字节采用小写十六进制表示，标准切片的真实长度由登记决定。

## 条带与试录

`register-strip` 接收 `strip`、`station`、`tile_bytes`、`tiles`。条带由最多 128 个等宽切片组成，每片 1–1024 字节。每个条带只有一份不变的几何定义。`describe` 可附 `start` / `limit`，给出对应的半开字节范围。`locate` 用 `strip` / `byte` 找物理坐标。`list-strips`、`station-overview` 和 `capacities` 用于交接清单。

`start-run` 接收 `strip`、`run`、`sensor`。`record-capture` 接收 `strip`、`run`、`batch` 和 `rows`。每条 `rows` 包含 `slot`、三位开关串 `flags` 和有符号整数 `score`。同一次试录中，每个坐标和开关组合至多有一条读数。封样 `seal-run` 使读数不可更改。`observations` 可附 `slot`、`offset` 和 `limit`。`inspect-upload` 核对一个分片，`list-uploads` 分页列出分片。

## 对照与人工参考

`diagnose` 接收 `strip`、`run`，可指定 `control` 和 `trial`。默认比较 `000`、`111` 两组读数。仅在两个读数都存在时计算差值。`compare-slot` 另外需要 `slot`，`compare-runs` 读取同条带两次封样中共同观测到的读数差。

`mark-reference` 接收 `strip`、`run`、`slot`、`replacement`、`note`，登记一份不可改动的人工审核参考。`reference-material` 列出封样的参考，`reference-at` 回查单格。

## 准备与安装

`prepare` 接收 `strip`、`run`、`work`、`slots` 和 `layout`。人工选择的每格都需要已有审核参考。`spans` 布局只写目标，连续目标合并为一个指令。`stripe` 布局从第一个目标写到最后一个目标。`estimate` 可附 `limits`，给出两种布局各自的 `commands` 及原始 `payload_bytes`。`inspect-plan` 和 `inspect-ranges` 回查指定 `work`，`list-work` 查看当前工单列表。准备工作不改变活动图像。

`activate` 用 `strip`、`work` 及准备返回的 `proof` 安装工单。当前人工操作要求接收时仍为相同图像版本。`preview` 用同样参数预演。`receipt`、`render-receipt` 和 `compare-receipt` 回查实际安装与当前材料。独立发布端用 `publish-layer` 指定 `strip`、`source`、`expect_generation` 及 `tiles`（每条含 `slot` / `data`），在当前版本上更新自己的切片。

## 当前生效内容

`read-image` 读取渲染端的实际切片和版本。`read-slots` 按坐标读取物料，`image-bytes` 按半开范围查看拼接的物理条带。`tile-digests`、`verify-image` 和 `match-material` 提供材料校验。`timeline`、`check-work`、`inspect-version`、`inspect-head`、`slot-history` 和 `publications` 查询台账。
