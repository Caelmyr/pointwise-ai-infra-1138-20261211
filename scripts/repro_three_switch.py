#!/usr/bin/env python3
"""TileLoom 三开关边纹抢修 —— 可复跑的端到端验收脚本（仅标准库）。

复现任务指定的三格 × 3 字节条带：

* 读数按 ``000``..``111`` 顺序（三位依次为 A、B、C）；
* 诊断量 = (B×C 交互 | A=开) - (B×C 交互 | A=关)，阈值 3（|delta| >= 3 选中）；
* 期望诊断 ``delta = [5, 0, -4]``，选中坐标 ``[0, 2]``，中间格为完整证据下的零；
* 场景 A：同一封样上用 CLI + HTTP 展示诊断，再用阈值工单做无版本变化的
  ``spans`` 分段安装，``read-image`` 看到 ``abc/def/xyz``；
* 场景 B：相同起始场景先准备 ``stripe`` 整条带工单，独立 ``publish-layer``
  把未选中的中间格发布为 ``NEW``，然后在全新 CLI 进程中用同一凭证激活，
  邻格 ``NEW`` 被保留，最终图像 ``abc/NEW/xyz``、版本与收据一致；
* 场景 C：若被修坐标（格 0）已被独立层改走，同一凭证激活必须报冲突，
  现有图像与版本保留，且不产生收据。

用法::

    python3 scripts/repro_three_switch.py [--workdir DIR]

脚本只调用仓库内的 ``python -m tileloom`` CLI 与真实 HTTP 端点，不导入
TileLoom 内部模块，因此是对诊断结果和实际激活产物的独立确认。退出码非 0
表示有断言失败。
"""

import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'

STRIP = 'edge3'
RUN = 'trial'
THRESHOLD = 3
MASKS = [f'{index:03b}' for index in range(8)]
CANONICAL = [
    [20, 22, 27, 33, 23, 17, 41, 44],   # 格 0：起始 ABC，审核参考 abc
    [21, 23, 28, 34, 24, 18, 42, 40],   # 格 1：起始 def，审核参考 mid
    [22, 24, 29, 35, 25, 19, 43, 37],   # 格 2：起始 XYZ，审核参考 xyz
]
INITIAL_TILES = ['414243', '646566', '58595a']
REFERENCES = ['616263', '6d6964', '78797a']


class Checker:
    def __init__(self):
        self.checks = 0
        self.failures = []

    def expect(self, condition, label, detail=''):
        self.checks += 1
        if condition:
            print(f'  PASS  {label}')
        else:
            self.failures.append((label, detail))
            print(f'  FAIL  {label}  {detail}')


def environment():
    env = os.environ.copy()
    env['PYTHONPATH'] = str(SRC) + os.pathsep + env.get('PYTHONPATH', '')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return env


def cli(db, action, packet, env):
    """Run one real TileLoom CLI invocation; return parsed stdout JSON."""
    proc = subprocess.run(
        [sys.executable, '-m', 'tileloom', '--db', str(db), action,
         '--json', json.dumps(packet, ensure_ascii=False)],
        capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=30)
    if proc.returncode != 0:
        print(f'  !! CLI {action} failed (exit {proc.returncode})')
        print('     stderr:', proc.stderr.strip())
        print('     stdout:', proc.stdout.strip())
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        print(f'  !! CLI {action} returned non-JSON stdout: {proc.stdout!r} ({exc})')
        return None


def cli_error(db, action, packet, env):
    """Run a CLI call expected to fail; return the parsed error envelope."""
    proc = subprocess.run(
        [sys.executable, '-m', 'tileloom', '--db', str(db), action,
         '--json', json.dumps(packet, ensure_ascii=False)],
        capture_output=True, text=True, env=env, cwd=str(ROOT), timeout=30)
    if proc.returncode == 0:
        print(f'  !! CLI {action} unexpectedly succeeded: {proc.stdout.strip()}')
        return {'status': 0, 'error': 'unexpected success', 'stdout': proc.stdout}
    try:
        return json.loads(proc.stderr)
    except json.JSONDecodeError:
        return {'status': -1, 'error': proc.stderr.strip()}


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def http_get(port, path):
    with urllib.request.urlopen(f'http://127.0.0.1:{port}{path}', timeout=3) as reply:
        return json.load(reply)


def http_post(port, action, packet):
    request = urllib.request.Request(
        f'http://127.0.0.1:{port}/v1/{action}',
        data=json.dumps(packet).encode('utf-8'),
        headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(request, timeout=3) as reply:
        return json.load(reply)


def wait_health(port, timeout=10):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            if http_get(port, '/healthz').get('ready'):
                return True
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            last = exc
        time.sleep(0.1)
    print(f'  !! HTTP server did not become ready: {last}')
    return False


def start_server(db, env, log_path):
    port = free_port()
    log = open(log_path, 'w', encoding='utf-8')
    proc = subprocess.Popen(
        [sys.executable, '-m', 'tileloom', '--db', str(db), 'serve',
         '--host', '127.0.0.1', '--port', str(port)],
        stdout=log, stderr=subprocess.STDOUT, env=env, cwd=str(ROOT))
    if not wait_health(port):
        proc.terminate()
        proc.wait(timeout=5)
        log.close()
        return None, None, log_path
    return proc, port, log


def stop_server(proc, log):
    if proc is not None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    if log is not None:
        log.close()


def seed(db, env):
    """Register the 3-cell strip, upload all 24 readings in 3 batches, seal,
    and register the three reviewed references."""
    register = {'strip': STRIP, 'station': 'edge-desk', 'tile_bytes': 3,
                'tiles': INITIAL_TILES}
    assert cli(db, 'register-strip', register, env) is not None
    assert cli(db, 'start-run', {'strip': STRIP, 'run': RUN, 'sensor': 'tri-cam'}, env) is not None
    for slot, scores in enumerate(CANONICAL):
        rows = [{'slot': slot, 'flags': MASKS[index], 'score': score}
                for index, score in enumerate(scores)]
        result = cli(db, 'record-capture',
                     {'strip': STRIP, 'run': RUN, 'batch': f'batch-slot-{slot}', 'rows': rows}, env)
        assert result is not None and result['items'] == 8
    seal = cli(db, 'seal-run', {'strip': STRIP, 'run': RUN}, env)
    assert seal is not None and seal['state'] == 'sealed'
    for slot, replacement in enumerate(REFERENCES):
        marked = cli(db, 'mark-reference',
                     {'strip': STRIP, 'run': RUN, 'slot': slot, 'replacement': replacement,
                      'note': f'reviewed edge reference cell {slot}'}, env)
        assert marked is not None


def diagnosis_packet():
    return {'strip': STRIP, 'run': RUN, 'threshold': THRESHOLD}


def print_table(diag):
    print('  slot  I_BC(A=0)  I_BC(A=1)  delta(on-off)  decision          ref')
    for row in diag['rows']:
        interaction = row['interaction']
        print(f"  {row['slot']:>4}  {interaction['a_off']:>9}  {interaction['a_on']:>9}  "
              f"{interaction['delta']:>13}  {row['decision']:<17}  {row['reference_ready']}")


def scenario_a(work, env, checker):
    print('\n[场景 A] 同一封样：CLI + HTTP 三开关诊断；spans 分段工单正常安装（无版本变化）')
    db = work / 'phase-a.sqlite3'
    seed(db, env)
    packet = diagnosis_packet()

    diag = cli(db, 'interaction', packet, env)
    if diag is None:
        checker.expect(False, 'CLI interaction 返回报告')
        return
    print_table(diag)
    deltas = [row['interaction']['delta'] for row in diag['rows']]
    checker.expect(deltas == [5, 0, -4], '诊断有符号量（A开减A关的 B×C 交互变化）= [5, 0, -4]', str(deltas))
    checker.expect(diag['selected_slots'] == [0, 2], '阈值 3 选中坐标 [0, 2]（格1 的零不选中）',
                   str(diag['selected_slots']))
    checker.expect(diag['zero_delta_slots'] == [1], '完整证据下的零登记在 zero_delta_slots=[1]')
    checker.expect(diag['missing_slots'] == [], '八组合证据齐全，无缺项')
    checker.expect(all(row['evidence_complete'] for row in diag['rows']), '每格 evidence_complete=true')

    proc, port, log_path = start_server(db, env, work / 'http-a.log')
    if proc is None:
        checker.expect(False, 'HTTP serve 启动并通过 /healthz')
    else:
        try:
            checker.expect(http_get(port, '/healthz')['ready'] is True, 'HTTP GET /healthz')
            routes = {row['action'] for row in http_get(port, '/routes')['routes']}
            checker.expect({'interaction', 'prepare-interaction'} <= routes,
                           'HTTP /routes 列出 interaction 与 prepare-interaction')
            http_diag = http_post(port, 'interaction', packet)
            checker.expect(http_diag['selected_slots'] == [0, 2],
                           'HTTP POST /v1/interaction 得到相同选中结果',
                           str(http_diag.get('selected_slots')))
            http_image = http_post(port, 'read-image', {'strip': STRIP})
            checker.expect([tile['data'] for tile in http_image['tiles']] == INITIAL_TILES,
                           '安装前 HTTP read-image 仍是起始字节 ABC/def/XYZ')
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            checker.expect(False, 'HTTP 诊断请求', repr(exc))
        finally:
            stop_server(proc, log_path)

    plan = cli(db, 'prepare-interaction', packet | {'work': 'normal-fix', 'layout': 'spans'}, env)
    if plan is None:
        checker.expect(False, 'prepare-interaction 返回工单与凭证')
        return
    checker.expect([t['slot'] for t in plan['targets']] == [0, 2],
                   '工单目标直接来自阈值选择，无需再录坐标 [0, 2]')
    checker.expect(plan['instructions'] == [{'start': 0, 'data': '616263'},
                                            {'start': 6, 'data': '78797a'}],
                   'spans 布局把两个不相邻目标写成两条分段指令（偏移 0 / 6）')
    checker.expect((plan['commands'], plan['payload_bytes']) == (2, 6),
                   '实际写指令数=2，原始有效载荷字节数=6（不含十六进制文本/JSON 开销）',
                   f"commands={plan['commands']} payload={plan['payload_bytes']}")
    proof = plan['proof']
    checker.expect(len(proof) == 64 and all(c in '0123456789abcdef' for c in proof),
                   '准备返回值携带接收凭证 proof（64 位小写十六进制）')

    released = cli(db, 'activate', {'strip': STRIP, 'work': 'normal-fix', 'proof': proof}, env)
    if released is None:
        checker.expect(False, 'CLI activate 安装工单')
        return
    checker.expect(released['version']['generation'] == 1
                   and released['version']['slots'] == [0, 2],
                   '安装后版本 generation=1，实际变化坐标 [0, 2]')
    checker.expect(released['writes'] == {'commands': 2, 'payload_bytes': 6},
                   '收据记录实际 2 条指令 / 6 原始载荷字节')
    image = cli(db, 'read-image', {'strip': STRIP}, env)
    expected_digest = hashlib.sha256(b'abcdefxyz').hexdigest()
    actual_tiles = [tile['data'] for tile in image['tiles']]
    checker.expect(actual_tiles == ['616263', '646566', '78797a'],
                   "read-image 实际字节 = abc / def / xyz（格1 未被替换）", str(actual_tiles))
    checker.expect(image['digest'] == expected_digest == released['version']['digest'],
                   '读回图像摘要 == 目标材料摘要 == 收据版本摘要')
    receipt_view = cli(db, 'render-receipt', {'strip': STRIP, 'work': 'normal-fix'}, env)
    checker.expect(receipt_view is not None
                   and receipt_view['active_digest'] == expected_digest
                   and receipt_view['commands'] == 2
                   and receipt_view['payload_bytes'] == 6,
                   'render-receipt 回查的生效摘要与指令计数一致')


def scenario_b(work, env, checker):
    print('\n[场景 B] 先备单 → 独立层发布未选中的中间格 NEW → 重开接收进程 → 原凭证激活')
    db = work / 'phase-b.sqlite3'
    seed(db, env)
    packet = diagnosis_packet()

    plan = cli(db, 'prepare-interaction', packet | {'work': 'layered-fix', 'layout': 'stripe'}, env)
    if plan is None:
        checker.expect(False, '场景 B 准备 stripe 工单')
        return
    checker.expect(plan['instructions'] == [{'start': 0, 'data': '61626364656678797a'}],
                   'stripe 布局用一条整条带指令覆盖 0..8，准备时载荷含旧中间格 def（9 字节）')
    proof = plan['proof']

    published = cli(db, 'publish-layer', {'strip': STRIP, 'source': 'map-layer',
                                          'expect_generation': 0,
                                          'tiles': [{'slot': 1, 'data': '4e4557'}]}, env)
    checker.expect(published is not None and (published['generation'], published['slots']) == (1, [1]),
                   '独立 publish-layer 仅把未选中的中间格发布为 NEW（generation 0→1）',
                   str(published))

    # 下面的 activate 是一个全新的 CLI 进程，等价于重开接收端后用工单凭证衔接。
    released = cli(db, 'activate', {'strip': STRIP, 'work': 'layered-fix', 'proof': proof}, env)
    if released is None:
        checker.expect(False, '重开进程后用原凭证激活')
        return
    checker.expect(released.get('merge', {}).get('mode') == 'rebase',
                   '接收端识别到底样已前进并执行 rebase 合并（而非要求同版本）')
    checker.expect(released['merge']['preserved_neighbor_slots'] == [1],
                   'stripe 带内未选中的邻格 1（NEW）按当前缓存保留',
                   str(released.get('merge')))
    checker.expect((released['staged_generation'], released['before_generation'],
                    released['version']['generation']) == (0, 1, 2),
                   '版本链：备单基线 0 → 图层 1 → 抢修 2')
    checker.expect(released['version']['slots'] == [0, 2],
                   '抢修版本只登记选中坐标 [0, 2]')
    checker.expect(released['writes'] == {'commands': 1, 'payload_bytes': 9},
                   '实际写指令数=1（整条带），原始有效载荷字节数=9')
    checker.expect(released['executed_writes'] == [{'start': 0, 'data': '6162634e455778797a'}],
                   '实际下发的整条带载荷已重基为 abc + NEW + xyz',
                   str(released.get('executed_writes')))

    image = cli(db, 'read-image', {'strip': STRIP}, env)
    expected_digest = hashlib.sha256(b'abcNEWxyz').hexdigest()
    actual_tiles = [tile['data'] for tile in image['tiles']]
    checker.expect(actual_tiles == ['616263', '4e4557', '78797a'],
                   '最终 read-image = abc / NEW / xyz（修复选中格且保留邻格发布）',
                   str(actual_tiles))
    checker.expect(image['generation'] == 2 and image['digest'] == expected_digest
                   == released['version']['digest'],
                   '最终读回图像、版本号与生效收据摘要三者一致')
    receipt = cli(db, 'receipt', {'strip': STRIP, 'work': 'layered-fix'}, env)
    checker.expect(receipt is not None and receipt['version']['digest'] == expected_digest
                   and receipt['merge']['mode'] == 'rebase',
                   '持久化收据记录 rebase 与真实执行载荷，摘要与读回一致')
    comparison = cli(db, 'compare-publication', {'strip': STRIP, 'work': 'layered-fix'}, env)
    checker.expect(comparison is not None and comparison['same_content'] is True
                   and comparison['current_generation'] == 2,
                   'compare-publication 确认收据版本即当前活动图像')
    checked = cli(db, 'check-work', {'strip': STRIP, 'work': 'layered-fix'}, env)
    checker.expect(checked is not None and checked['state'] == 'published'
                   and checked['active'] is True and checked['proof_valid'] is True,
                   'check-work：published / active / proof_valid')


def scenario_c(work, env, checker):
    print('\n[场景 C] 目标坐标偏离准备底样：同一凭证激活报冲突并保留现有图像')
    db = work / 'phase-c.sqlite3'
    seed(db, env)
    plan = cli(db, 'prepare-interaction', diagnosis_packet() | {'work': 'conflict-fix',
                                                                 'layout': 'spans'}, env)
    if plan is None:
        checker.expect(False, '场景 C 准备工单')
        return
    cli(db, 'publish-layer', {'strip': STRIP, 'source': 'rogue-layer',
                              'expect_generation': 0,
                              'tiles': [{'slot': 0, 'data': '515253'}]}, env)  # QRS
    error = cli_error(db, 'activate',
                      {'strip': STRIP, 'work': 'conflict-fix', 'proof': plan['proof']}, env)
    checker.expect(error.get('status') == 409
                   and error.get('details', {}).get('reason') == 'target-drift',
                   '激活返回 409 且 details.reason=target-drift', json.dumps(error, ensure_ascii=False))
    conflicts = error.get('details', {}).get('conflicts', [])
    checker.expect(bool(conflicts) and conflicts[0]['slot'] == 0
                   and conflicts[0]['prepared_before'] == '414243'
                   and conflicts[0]['current'] == '515253',
                   '冲突明细指出格 0 的准备底样 ABC 与当前 QRS 不符', json.dumps(conflicts))
    image = cli(db, 'read-image', {'strip': STRIP}, env)
    checker.expect(image['generation'] == 1
                   and [tile['data'] for tile in image['tiles']]
                   == ['515253', '646566', '58595a'],
                   '冲突后现有图像与版本（generation=1）原样保留',
                   str([tile['data'] for tile in image['tiles']]))
    missing_receipt = cli_error(db, 'receipt', {'strip': STRIP, 'work': 'conflict-fix'}, env)
    checker.expect(missing_receipt.get('status') == 404, '冲突工单没有写入生效收据')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--workdir', default=None,
                        help='目录用于存放 SQLite 台账与 HTTP 日志；默认新建临时目录')
    args = parser.parse_args(argv)

    if args.workdir:
        work = Path(args.workdir) / f'run-{os.getpid()}-{time.strftime("%Y%m%d%H%M%S")}'
        work.mkdir(parents=True, exist_ok=True)
    else:
        work = Path(tempfile.mkdtemp(prefix='tileloom-3switch-'))
    env = environment()
    checker = Checker()
    print(f'TileLoom 三开关边纹抢修复现')
    print(f'仓库根目录: {ROOT}')
    print(f'工作目录（台账/日志）: {work}')
    print(f'Python: {sys.version.split()[0]}；解释器: {sys.executable}')

    try:
        scenario_a(work, env, checker)
        scenario_b(work, env, checker)
        scenario_c(work, env, checker)
    except Exception as exc:  # noqa: BLE001 - 验收脚本需要把异常变成失败结论
        checker.failures.append(('scenario runner exception', repr(exc)))
        print(f'\n!! 复跑脚本异常: {exc!r}')
        raise
    finally:
        pass

    print(f'\n==== 结果：{checker.checks} 项检查，{len(checker.failures)} 项失败 ====')
    if checker.failures:
        for label, detail in checker.failures:
            print(f'  FAILED: {label} {detail}')
        print(f'台账保留在: {work}，可用以下命令人工复查：')
        print(f'  PYTHONPATH={SRC} python3 -m tileloom --db {work/"phase-a.sqlite3"} interaction '
              f"--json '{{\"strip\":\"{STRIP}\",\"run\":\"{RUN}\",\"threshold\":{THRESHOLD}}}'")
        return 1
    print('REPRO OK：诊断量、选中坐标、实际写入指令/载荷、激活产物与并发合并全部独立确认。')
    print(f'台账保留在: {work}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
