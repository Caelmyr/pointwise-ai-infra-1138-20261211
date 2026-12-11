# TileLoom 地图切片维修台

TileLoom 登记固定宽度的渲染切片条带，保留摄像头的分组读数。值班员核对快照并选中已经审核的参考切片，接收端逐字节安装工单并登记可回查的生效版本。

## 本机运行

使用 Python 3.11，运行时只使用标准库。以下命令在项目目录执行。

```sh
export PYTHONPATH=src
python -m unittest discover -s tests -v
python -m tileloom demo
python -m tileloom fault-replay
python -m tileloom bench --iterations 1000
```

`demo` 使用临时数据库跑一轮人工工单。要保留登记，在 CLI 和服务端使用同一路径。

```sh
python -m tileloom --db field.sqlite3 register-strip --file examples/strip.json
python -m tileloom --db field.sqlite3 start-run --file examples/run.json
python -m tileloom --db field.sqlite3 record-capture --file examples/upload.json
python -m tileloom --db field.sqlite3 seal-run --json '{"strip":"harbor","run":"desk"}'
python -m tileloom --db field.sqlite3 diagnose --json '{"strip":"harbor","run":"desk"}'
python -m tileloom --db field.sqlite3 serve --port 23251
```

HTTP 使用 `GET /healthz`、`GET /routes`、`POST /v1/<操作>`。请求正文与 CLI 一致。

```sh
curl -sS http://127.0.0.1:23251/healthz
curl -sS http://127.0.0.1:23251/v1/read-image \
  -H 'Content-Type: application/json' -d '{"strip":"harbor"}'
```

操作字段见 [操作规格](docs/SPEC.md)，持久状态见 [设计记录](docs/DESIGN.md)。

## 容器

```sh
docker compose up --build
```

容器默认把台账存到具名卷 `cache-data`，在 `127.0.0.1:23251` 提供访问。
