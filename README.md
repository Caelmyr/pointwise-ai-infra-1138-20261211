# TileLoom 地图切片维修台

TileLoom 登记固定宽度的渲染切片条带，保留摄像头的分组读数。值班员核对快照并选中已经审核的参考切片，接收端逐字节安装工单并登记可回查的生效版本。

## 本机运行

使用 Python 3.11，运行时只使用标准库。以下命令在项目目录执行。

```sh
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m tileloom demo
python3 -m tileloom fault-replay
python3 -m tileloom bench --iterations 1000
```

`demo` 使用临时数据库跑一轮人工工单。要保留登记，在 CLI 和服务端使用同一路径。

```sh
python3 -m tileloom --db field.sqlite3 register-strip --file examples/strip.json
python3 -m tileloom --db field.sqlite3 start-run --file examples/run.json
python3 -m tileloom --db field.sqlite3 record-capture --file examples/upload.json
python3 -m tileloom --db field.sqlite3 seal-run --json '{"strip":"harbor","run":"desk"}'
python3 -m tileloom --db field.sqlite3 diagnose --json '{"strip":"harbor","run":"desk"}'
python3 -m tileloom --db field.sqlite3 serve --port 23251
```

HTTP 使用 `GET /healthz`、`GET /routes`、`POST /v1/<操作>`。请求正文与 CLI 一致。

```sh
curl -sS http://127.0.0.1:23251/healthz
curl -sS http://127.0.0.1:23251/v1/read-image \
  -H 'Content-Type: application/json' -d '{"strip":"harbor"}'
```

操作字段见 [操作规格](docs/SPEC.md)，持久状态见 [设计记录](docs/DESIGN.md)。

## 三开关边纹诊断与阈值抢修

三位开关串依次代表 A、B、C。`interaction` 报告 B×C 交互在 A 开启减关闭时的有符号变化 `delta`（八个组合须来自同一封样、同一坐标），阈值为正整数，`abs(delta) >= threshold` 即选中；缺组合标 `missing_evidence` 且不自动选中，完整证据的零与缺项可区分。CLI 与 HTTP 同目录、同字段：

```sh
export PYTHONPATH=src
python3 -m tileloom --db field.sqlite3 interaction \
  --json '{"strip":"harbor","run":"desk","threshold":3}'
curl -sS http://127.0.0.1:23251/v1/interaction \
  -H 'Content-Type: application/json' \
  -d '{"strip":"harbor","run":"desk","threshold":3}'
```

诊断可直接生成工单，目标坐标由阈值选择，无需值班员再录入；只安装该试录中已审核的参考切片。没有可修坐标或选中格缺参考时返回 409 与 `details`，不会装入不全的工单：

```sh
python3 -m tileloom --db field.sqlite3 prepare-interaction \
  --json '{"strip":"harbor","run":"desk","work":"edge-fix","layout":"spans","threshold":3}'
# 从返回值取 proof，在（可能是后续进程的）接收端激活：
python3 -m tileloom --db field.sqlite3 activate \
  --json '{"strip":"harbor","work":"edge-fix","proof":"<prepare 返回的 64 位 proof>"}'
python3 -m tileloom --db field.sqlite3 read-image --json '{"strip":"harbor"}'
```

`spans` 为分段写（稀疏目标首选：指令数等于连续段数，载荷只含目标字节）；`stripe` 为整条带写（设备只支持单带写或指令数受限时选用：一条指令覆盖首末目标之间的整带）。收据与返回值中的 `commands` / `payload_bytes` 是实际写指令数与原始有效载荷字节数，不含十六进制文本或 JSON 开销。人工 `prepare` + `activate` 入口保持不变。

备单后若独立地图层只发布了未选中的邻格，旧工单凭同一 `proof` 仍可激活：接收端逐格核对目标底样，全部一致时按当前图像重基（`stripe` 间隙保留邻格新字节），版本、读回图像与收据一致；若目标坐标已偏离准备底样则报 `target-drift` 冲突并保留现有图像。

### 一键复跑指定数据

仓库自带可复跑验收脚本（纯标准库，驱动真实 CLI 子进程与真实 HTTP 端点，含三格 × 3 字节的全部给定读数、`abc/mid/xyz` 参考、阈值 3、分批上传、跨进程重开、`publish-layer` 中间格 `NEW` 与冲突场景，共 35 项独立断言）：

```sh
./scripts/repro_three_switch.sh            # 或：python3 scripts/repro_three_switch.py
./scripts/repro_three_switch.sh --workdir /tmp/tl-repro
```

自动化测试另见 `tests/test_interaction.py`（`PYTHONPATH=src python3 -m unittest discover -s tests`）。

## 容器

```sh
docker compose up --build
```

容器默认把台账存到具名卷 `cache-data`，在 `127.0.0.1:23251` 提供访问。
