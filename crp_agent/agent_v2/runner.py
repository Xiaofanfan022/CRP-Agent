"""Local runner, persistent state and offline replay."""
import argparse
from collections import Counter
import json
import math
import os
import re
import sqlite3
import time
import zlib
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from .graph import build, initial
from .math_tools import TASKS, decode, evaluate, rank
from .planner import Planner, Pause, ROOT, doctor

RUNS = ROOT / "crp_agent" / "runs" / "v2"
MAX_EXPLORE_STEPS = 15000
MAX_QUADRATIC_STEPS = 30000


class RollingSaver(SqliteSaver):
    """Bound redundant full snapshots in new quadratic runs only.

    All decisions, tool results and requests remain in the independent ledger.
    This graph uses ordinary full-state channels, without delta channels.
    """
    def put(self, config, checkpoint, metadata, new_versions):
        result = super().put(config, checkpoint, metadata, new_versions)
        if metadata.get("step", -1) % 64 == 0:
            key = result["configurable"]
            scope = (key["thread_id"], key.get("checkpoint_ns", ""))
            with self.cursor() as cur:
                cutoff = cur.execute(
                    "SELECT checkpoint_id FROM checkpoints WHERE thread_id=? AND checkpoint_ns=? "
                    "ORDER BY checkpoint_id DESC LIMIT 1 OFFSET 127", scope).fetchone()
                if cutoff:
                    for table in ("writes", "checkpoints"):
                        cur.execute(f"DELETE FROM {table} WHERE thread_id=? AND checkpoint_ns=? "
                                    "AND checkpoint_id < ?", (*scope,cutoff[0]))
        return result


class CompactCheckpoint(JsonPlusSerializer):
    """Keep every checkpoint, including reads of earlier uncompressed runs."""
    def dumps_typed(self, obj):
        kind, data = super().dumps_typed(obj)
        if len(data) >= 4096:
            return "zlib:" + kind, zlib.compress(data, level=1)
        return kind, data

    def loads_typed(self, data):
        kind, blob = data
        if kind.startswith("zlib:"):
            data = (kind[5:], zlib.decompress(blob))
        return super().loads_typed(data)


@contextmanager
def stay_awake(enabled):
    """Hold a Windows thread-level system request. Do not keep the display on."""
    if not enabled or os.name != "nt":
        yield
        return
    import ctypes
    request = ctypes.windll.kernel32.SetThreadExecutionState
    request.argtypes = (ctypes.c_uint32,)
    request.restype = ctypes.c_uint32
    previous = request(0x80000001)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
    print("已请求运行期间阻止空闲睡眠，请接电并保持开盖。" if previous else
          "系统未接受保持唤醒请求，请手动关闭自动睡眠。", flush=True)
    try:
        yield
    finally:
        if previous:
            request(previous)


def dumps(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False)


def save(path, text):
    tmp = path.with_suffix(path.suffix + ".part")
    # On Windows an editor or an indexer can briefly hold a deny-delete handle.
    for delay in (0, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6):
        time.sleep(delay)
        try:
            tmp.write_text(text, encoding="utf8")
            os.replace(tmp, path)
            return
        except PermissionError:
            if delay == 1.6:
                raise


@contextmanager
def lock(path):
    # The OS releases this byte-range lock on exit, including after a crash.
    with (path / "runner.lock").open("a+b") as f:
        f.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("该任务已有进程运行。查看进度请用 report。") from None
        yield


def events(db):
    return [json.loads(item) for (item,) in db.execute("SELECT data FROM events ORDER BY step")]


def summary(db, cfg, status):
    calls, billed, estimated = db.execute("""SELECT count(*), coalesce(sum(used),0),
        coalesce(sum(CASE WHEN used IS NULL THEN reserved ELSE 0 END),0) FROM calls""").fetchone()
    items = events(db)
    label = "离线脚本演练，非模型输出" if cfg["mode"]=="demo" else cfg["model"]
    if cfg["tasks"] == ["inequalities"]:
        from .inequalities import report
        return report(items,cfg,status,f"{label} · 累计请求 {calls}/{cfg['calls']} 次，已用 {billed} tokens，另预留 {estimated}。")
    lines = ["# CRP-Agent 研究记录", "", f"{label} · {status}", "",
             f"共 {len(items)} 步，累计请求 {calls}/{cfg['calls']} 次。接口报告 {billed} tokens，"
             f"另有 {estimated} tokens 预留或估算。预算 {cfg['tokens']} tokens。", "",
             "每步先看上一次观测如何影响决策，再核对预期和数学证据。负裕度表示未达标。"
             "搜索失败不代表不存在。graph6 编码完整保留带标号的边表。", ""]
    lines += ["|任务|决策步数|本题新增图数|新增最佳裕度|最新状态|","|---|---:|---:|---:|---|"]
    for name in cfg["tasks"]:
        group = [e for e in items if e["task"] == name]
        verified = [e["outcome"] for e in group if e["outcome"]["kind"] == "verified"]
        size = sum(len(v.get("batch", [v["graph"]])) for v in verified)
        best = max((v["score"] for v in verified), default="—")
        last = group[-1]["status"] if group else "待开始"
        lines.append(f"|{name}|{len(group)}|{size}|{best}|{last}|")
    lines.append("")
    for e in items:
        d, out = e["decision"], e["outcome"]
        lines += [f"## 第 {e['step']} 步 · {TASKS[e['task']][0]} · {e['status']}", "",
                  f"- 反馈应用　{d['feedback']}", f"- 决策　{d['action']} {dumps(d['args'])}",
                  f"- 依据　{d['reason']}", f"- 预期　{d['expected']}"]
        if e.get("inherited") and e["attempt"]==1:
            lines.append(f"- 同条件跨题复用　{e['inherited']} 张图，表中只统计新增检验")
        if out["kind"] == "verified":
            if "batch" in out:
                label = "循环图" if d["action"] == "sweep" else "邻域"
                if "winning_distances" in out:
                    lines.append(f"- 本批最佳距离集合　{out['winning_distances']}")
                lines += [f"- {label}　检验 {len(out['batch'])} 张新图，裕度分布 {dumps(out['histogram'])}，下列为本批最优"]
            if out["checks"] > 1:
                failed = [r["deleted"] for r in out["rows"][1:] if r["margin"] < 0]
                lines.append(f"- 删除后未达标的顶点　{failed or '无'}")
            r = out["worst"]
            lines += [f"- 实测　通过 {out['passed']}/{out['checks']} 项，最小裕度 {out['score']}，"
                      f"最弱情况为{'原图' if r['deleted'] is None else '删除顶点 '+str(r['deleted'])}，"
                      f"n={r['n']}，m={r['m']}，δ={r['delta']}，α={r['alpha']}，χ={r['chi']}，ω={r['omega']}",
                      f"- graph6　{out['graph']}"]
        else:
            lines.append(f"- 执行状态　{out['detail']}")
        if e.get("best_step"):
            lines.append(f"- 含继承的最佳图来自第 {e['best_step']} 步")
        lines.append("")
    return "\n".join(lines)


def export(db, path, cfg, status):
    items = events(db)
    save(path/"trace.jsonl", "".join(dumps(i)+"\n" for i in items))
    winners = {e["task"]:{**e["outcome"], "edges":sorted(decode(e["outcome"]["graph"]).edges())}
               for e in items if e["outcome"].get("success")}
    if cfg["tasks"] == ["inequalities"]:
        winners={str(e["step"]):e["outcome"] for e in items if e["status"]=="survived"}
        save(path/"candidates.json", dumps(winners))
        from .audit import analyze
        from .inequalities import datasets, values
        save(path/"analysis.json", dumps(analyze(items, datasets(cfg.get("expanded_holdout",False)) if winners else (), values)))
    else:
        save(path/"witnesses.json", dumps(winners))
    save(path/"summary.md", summary(db, cfg, status))
    save(path/"status.json", dumps({"status":status, "steps":len(items), "solved":list(winners),
                                   "calls":db.execute("SELECT COUNT(*) FROM calls").fetchone()[0],
                                   "updated":datetime.now().isoformat(timespec="seconds")}))


def run(path, cfg, hours, ack=False, *, finish=False):
    deadline = time.monotonic() + hours*3600
    with closing(sqlite3.connect(path/"ledger.sqlite")) as db, \
            closing(sqlite3.connect(path/"state.sqlite", check_same_thread=False)) as state_db:
        saver_class = RollingSaver if cfg.get("quadratic") else SqliteSaver
        saver = saver_class(state_db, serde=CompactCheckpoint() if cfg.get("explore") else None)
        db.execute("CREATE TABLE IF NOT EXISTS events(step INTEGER PRIMARY KEY, data TEXT)")
        if cfg["tasks"] == ["inequalities"]:
            from .inequalities import ResearchPlanner as model, build as compile_graph, initial as begin
        else:
            model, compile_graph, begin = Planner, build, initial
        cfg.setdefault("expanded_holdout", True)
        planner = model(db, cfg, path, deadline)
        if ack:
            with db:
                db.execute("UPDATE calls SET status='uncertain' WHERE status='pending'")

        def record(e):
            e["recorded_at"] = datetime.now().isoformat(timespec="seconds")
            e["source"] = cfg["mode"]
            e["model"] = cfg["model"]
            e["calls_so_far"], e["tokens_counted"] = planner.totals()
            with db:
                db.execute("INSERT OR REPLACE INTO events VALUES(?,?)",(e["step"], dumps(e)))
            try:
                # Avoid reserializing thousands of events for each new step.
                # The ledger above is committed every round. Always export on exit.
                if not cfg.get("explore") or e["step"]<=10 or e["step"]%10 == 0:
                    export(db, path, cfg, "运行中")
            except PermissionError:
                print("导出文件被占用，本步已写入 SQLite，下步重试导出。", flush=True)
            who = e["decision"].get("origin", "demo" if cfg["mode"]=="demo" else "model")
            count = e["outcome"].get("batch_size")
            batch = f" [本地筛选 {count} 个形式]" if count else ""
            print(f"#{e['step']} {e['task']} {who} {e['decision']['action']} → "
                  f"{e['status']}{batch}", flush=True)

        app = compile_graph(planner, record, saver)
        opts = {"configurable":{"thread_id":"research"}, "recursion_limit":max(10000, 5*cfg["limit"]+10)}
        old = app.get_state(opts)
        if old.values and not old.next:
            export(db, path, cfg, "已完成")
            print("已完成，无需重新请求。")
            return 0
        if finish:
            # An explicit terminal action at a round boundary. Once committed,
            # a crash can resume only the audit, never another model request.
            completed = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            if (cfg["tasks"] != ["inequalities"] or not completed or
                    old.next != ("propose",) or old.values.get("step") != completed+1):
                raise SystemExit("finish 仅适用于已有完整轮次、暂停在提议前的不等式运行")
            app.update_state(opts, {"limit": completed}, as_node="review")
            if app.get_state(opts).next != ("finalize",):
                raise RuntimeError("未能切换到最终复核节点")
        start = None if old.next else begin(cfg["tasks"], cfg["limit"])
        export(db, path, cfg, "运行中")
        try:
            app.invoke(start, opts, durability="sync")
            status = "已完成"
        except Pause as e:
            status = "已暂停，" + str(e)
        except KeyboardInterrupt:
            status = "已暂停，键盘中断"
        except Exception as e:
            export(db, path, cfg, "异常暂停，" + type(e).__name__)
            raise
        export(db, path, cfg, status)
        print(status, " | ", path / "summary.md")
        return 0 if status=="已完成" else 2


def main(argv=None):
    p = argparse.ArgumentParser(description="CRP-Agent 研究任务。只有 run 和真实任务的 resume 会请求模型。")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor", help="只读检查可用模型列表，不发送推理请求")
    descriptions = {"demo":"离线脚本演练", "run":"新建真实模型运行", "resume":"从检查点继续",
                    "stop":"下一次规划前暂停", "finish":"结束已暂停的不等式任务，仅复核，不再调用模型", "report":"阅读已保存的摘要", "verify":"脱网复算所有图"}
    for cmd, help_text in descriptions.items():
        a = sub.add_parser(cmd, help=help_text)
        a.add_argument("name", help="唯一运行名，例如 night01")
        if cmd in ("demo", "run", "resume"):
            a.add_argument("--hours", type=float, default=1, help="本次启动时限，默认 1 小时")
        if cmd in ("demo", "run"):
            a.add_argument("--tasks", nargs="+", choices=["inequalities", *TASKS], default=["inequalities"])
            a.add_argument("--steps", type=int, default=10, help="每题最多决策次数")
        if cmd=="run":
            a.add_argument("--quadratic",action="store_true",
                           help="探索恰含一个乘积或平方项的形式，自动启用 --explore")
            a.add_argument("--explore",action="store_true",
                           help="不等式探索模式：连续两轮停滞后自动筛选未试形式，取消十轮停机")
        if cmd in ("run", "resume"):
            a.add_argument("--calls", type=int, required=cmd=="run", help="整个目录的请求总上限")
            a.add_argument("--tokens", type=int, required=cmd=="run", help="累计词元软上限，含预留")
        if cmd=="resume":
            a.add_argument("--ack-uncertain", action="store_true", help="接受中断请求可能已扣费，再发起新请求")
    args = p.parse_args(argv)
    if args.cmd == "doctor":
        try:
            doctor()
            return 0
        except Pause as e:
            print(e)
            return 2
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", args.name):
        p.error("名称须为字母数字开头，允许 _ 和 -，最多64字符")
    path = RUNS / args.name
    if path.resolve().parent != RUNS.resolve():
        p.error("运行目录必须位于 runs/v2 下")
    settings = path/"settings.json"
    new = args.cmd in ("run", "demo")
    if not new and not settings.exists():
        p.error("找不到运行目录")
    if args.cmd=="finish":
        with lock(path):
            cfg = json.loads(settings.read_text(encoding="utf8"))
            cfg.setdefault("expanded_holdout", False)
            if cfg["tasks"] != ["inequalities"]:
                p.error("仅支持不等式任务")
            return run(path, cfg, 1, finish=True)
    if args.cmd=="stop":
        (path/"STOP").touch()
        print("已请求在下一次规划前停止")
        return 0
    if args.cmd=="report":
        print((path/"summary.md").read_text(encoding="utf8"))
        return 0
    if args.cmd=="verify":
        cfg = json.loads(settings.read_text(encoding="utf8"))
        cfg.setdefault("expanded_holdout", False)
        if cfg["tasks"]==["inequalities"]:
            from .inequalities import verify
            items = [json.loads(line) for line in (path/"trace.jsonl").read_text(encoding="utf8").splitlines()]
            with closing(sqlite3.connect(path/"ledger.sqlite")) as db:
                if items != events(db):
                    raise SystemExit("导出轨迹与 SQLite 记录不一致，请检查是否仍在写入或文件被占用")
            verify(items, expanded=cfg.get("expanded_holdout",False), explore=cfg.get("explore",False), quadratic=cfg.get("quadratic",False))
            if (path/"analysis.json").exists():
                from .audit import analyze
                from .inequalities import datasets, values
                if analyze(items, datasets(cfg.get("expanded_holdout",False)), values) != json.loads((path/"analysis.json").read_text(encoding="utf8")):
                    raise SystemExit("分析摘要与事件记录不符")
            return 0
        count = 0
        for line in (path/"trace.jsonl").read_text(encoding="utf8").splitlines():
            event = json.loads(line)
            out = event["outcome"]
            if out["kind"]=="verified":
                if "batch" in out:
                    batch = [evaluate(event["task"], k) for k in out["batch"]]
                    if not batch or dict(Counter(str(v["score"]) for v in batch)) != out["histogram"] or max(batch,key=rank)["graph"] != out["graph"]:
                        raise SystemExit(f"批量复算失败 step={event['step']}")
                    count += len(batch) - 1
                    out = {k:v for k,v in out.items() if k not in ("histogram", "batch", "tested_now", "winning_distances", "family_exhausted")}
                if {"kind":"verified", **evaluate(event["task"], out["graph"])} != out:
                    raise SystemExit(f"复算失败 step={event['step']}")
                count += 1
        print(f"从 graph6 重新计算了 {count} 张图，记录一致。")
        return 0
    if not 0 < args.hours <= 24 or not math.isfinite(args.hours):
        p.error("每次启动时限须在 (0,24] 小时内")
    for k in ("calls", "tokens"):
        if getattr(args, k, None) is not None and getattr(args, k) < 1:
            p.error("预算须为正整数")
    if new:
        if "inequalities" in args.tasks and len(args.tasks)>1:
            p.error("不等式发现与历史图搜索任务请分开运行")
        quadratic = getattr(args,"quadratic",False)
        explore = getattr(args,"explore",False) or quadratic
        if explore and args.tasks != ["inequalities"]:
            p.error("--explore 仅支持不等式任务")
        max_steps = MAX_QUADRATIC_STEPS if quadratic else MAX_EXPLORE_STEPS if explore else 500
        if not 1 <= args.steps <= max_steps or len(set(args.tasks)) != len(args.tasks):
            p.error(f"每题 1 到 {max_steps} 步，不重复指定任务")
        if path.exists():
            p.error("名称已用，请换名或用 resume")
        path.mkdir(parents=True)
    with lock(path):
        if new:
            model = ({**os.environ, **dotenv_values(ROOT/".env", interpolate=False)}.get("MODEL_NAME")
                     if args.cmd=="run" else "scripted")
            cfg = dict(mode=args.cmd, model=model, tasks=args.tasks, limit=args.steps,
                       calls=getattr(args,"calls",0), tokens=getattr(args,"tokens",0), output=600)
            if args.tasks == ["inequalities"]:
                cfg["guided"] = args.cmd == "run"
                cfg["explore"] = explore
                cfg["expanded_holdout"] = True
                if quadratic:
                    cfg["quadratic"] = True
        else:
            cfg = json.loads(settings.read_text(encoding="utf8"))
            cfg.setdefault("expanded_holdout", False)
            cfg["calls"] = args.calls or cfg["calls"]
            cfg["tokens"] = args.tokens or cfg["tokens"]
            (path/"STOP").unlink(missing_ok=True)
        save(settings, dumps(cfg))
        with stay_awake(cfg.get("explore") and cfg["mode"] == "run"):
            return run(path, cfg, args.hours, getattr(args, "ack_uncertain", False))
