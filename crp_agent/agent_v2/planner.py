"""Decision contract, offline rehearsal and metered OpenAI-compatible transport."""
import json
import os
import shutil
import time
from pathlib import Path

import requests
from dotenv import dotenv_values

from .math_tools import TASKS, describe, remaining_moves

ROOT = Path(__file__).resolve().parents[2]
SYSTEM = """你是图论研究智能体，每步只选一个动作。根据最差案例和已试参数更新策略。
allowed_n 是全部允许的阶数。每次检查 action 和 args 是否和文字描述一致，执行器只看这两个字段。
裕度=χ−ω−目标差值（边数题为 m−5δ−34）。目标由程序判定。禁止声称已证明不存在，工具失败不算数学失败。不要重复相同的图。
只返回 JSON 对象，键为 action、args、reason、expected、feedback。args 是对象，后三项是简短中文，
分别写数学依据、可检验的预期、上次观测怎样影响本次选择（首步写初始假设）。不输出长推理。
工具及 args：
cycle {n} 构造圈；random {n,percent} 整数边概率百分数；
circulant {n,distances} 圆周最短距离列表，取 1 到 floor(n/2)；
join {a,b} 两个长度至少为3的圈做联图，阶数 a+b；
mycielski {base} 圈的一次 Mycielski 扩张，阶数 2*base+1；
clique_isolates {n,size} 一个 size 阶完全图加孤立点；
edit {toggle:[[u,v],...]} 在本任务最佳图上翻转1至8条边，点编号从0开始。
以上可另附 complement:true 取补图。
sweep {n} 对所选阶数的循环图按距离掩码顺序批量检验，排除已验图，达标即停。适合代替连续猜距离集，不能重复已覆盖阶数。
neighborhood {mode:"add"或"remove"或"both",count:1至120的整数} 批量检验当前最佳图的单边邻居，返回最优及裕度分布，不支持取补图。若有充分理由放弃当前任务，可用 abandon {} 转下一题。
remaining_single_flips 是相对当前最佳图还没试过的单边操作数。为0时不要再试该方向。tested_now 是实测张数，count 只是预算。
继承的图也已检验，禁止重复已耗尽的 sweep 或单边方向。worst 仅举一例，失败删点全集见 failed_deletions。
观测 score 是最小达标裕度，非负即达标。原图 deleted=null。alpha 是独立数。
edges 是边表，non_edges 是缺边表。历史经验只供参考，不是定理。"""


class Pause(Exception):
    """A resumable stop. Messages are safe to persist."""


def context(state):
    desc, lo, hi, _, _ = TASKS[state["task"]]
    best = state["best"]
    orders = list(range(lo, hi+1))
    return {"goal": desc, "allowed_n": orders,
            "inherited_graphs":state.get("inherited",0),
            "valid_mycielski_base":[(n-1)//2 for n in orders if n%2 and n>=7],
            "unswept_orders":[n for n in orders if n not in state.get("exhausted", [])],
            "remaining_single_flips":remaining_moves(best["graph"], state["seen"]) if best else None,
            "attempts_left": state["limit"] - state["attempt"], "evaluated":len(state["seen"]),
            "best": {**best, **describe(best["graph"])} if best else None,
            "recent": state["recent"][-4:], "previous_tasks": state["memory"][-4:]}


def parse(text):
    try:
        d = json.loads(text.strip().removeprefix("```json").removesuffix("```"),
                       parse_constant=lambda x: int(x))
        json.dumps(d, ensure_ascii=False, allow_nan=False).encode("utf8")
        if (isinstance(d, dict) and isinstance(d.get("args"), dict)
                and all(isinstance(d.get(k), str) and d[k].strip()
                        for k in ("action", "reason", "expected", "feedback"))):
            return {k: d[k] for k in ("action", "args", "reason", "expected", "feedback")}
    except (ValueError, AttributeError, RecursionError):
        pass
    return {"action": "invalid", "args": {}, "reason": "输出未满足 JSON 契约",
            "expected": "", "feedback": ""}


def rehearsal(state):
    # Deliberately scripted. Never used as model evidence or supplied to a live model.
    examples = {
        "gap": [("cycle", {"n": 5}), ("join", {"a": 5, "b": 5})],
        "edges": [("clique_isolates", {"n": 10, "size": 9})],
        "stable": [("join", {"a": 5, "b": 5}), ("circulant", {"n": 12, "distances": [1,4,5,6]})],
        "gap3": [("circulant", {"n": 13, "distances": [1,2,3,5]})],
        "stable3": [("circulant", {"n": 16, "distances": [1,2,3,4,6]})],
        "explore15": [("random", {"n": 15, "percent": 60}), ("neighborhood", {"mode":"both","count":12}), ("abandon", {})],
    }
    options = examples[state["task"]]
    action, args = options[min(state["attempt"], len(options)-1)]
    return dict(action=action, args=args, reason="离线预设动作", expected="检查控制流",
                feedback="脚本演练，不代表模型决策")


def classify(status, body):
    message = str(body).lower()
    if status == 402 or any(w in message for w in (
            "insufficient", "quota", "billing", "balance", "no credit", "out of credit",
            "额度", "余额", "积分", "欠费", "配额", "用量已达", "费用不足", "次数用尽", "无可用点数")):
        return "疑似积分或配额不足，检查校园平台后手动恢复"
    if "当前网络环境不支持" in message:
        return "校方平台提示当前网络环境不支持，请接入获准网络后恢复"
    if status == 429:
        return "服务限流，稍后手动恢复"
    if status in (401, 403):
        flags = [k for k in ("expired","invalid","disabled","not allowed","permission","access denied",
                              "ip","token","forbidden","过期","无效","禁用","令牌","权限","认证","白名单",
                              "模型","渠道","未登录","密钥","余额","<html") if k in message]
        return f"服务拒绝 HTTP {status}，诊断标签 {','.join(flags) or '未知'}，请检查授权和网络"
    return f"服务异常 HTTP {status}，未自动重试"


def settings():
    return {**os.environ, **dotenv_values(ROOT / ".env", interpolate=False)}


def doctor():
    """Read-only connectivity probe. It does not request a chat completion."""
    env = settings()
    base, key, model = (env.get(k) or "" for k in ("OPENAI_BASE_URL", "OPENAI_API_KEY", "MODEL_NAME"))
    if not key or not base.startswith("https://") or not model:
        raise Pause("请配置 .env 中的 HTTPS 服务地址、密钥和模型名")
    try:
        r = requests.get(base.rstrip("/") + "/models", headers={"Authorization": "Bearer " + key},
                         timeout=(10, 20), allow_redirects=False)
        if r.status_code != 200:
            raise Pause(classify(r.status_code, r.text[:3000]))
        models = [row["id"] for row in r.json()["data"]]
    except (requests.RequestException, KeyError, ValueError, TypeError):
        raise Pause("无法读取模型列表，请核实网络和接口是否支持 /models") from None
    if model not in models:
        raise Pause("接口连通，但可见模型列表未包含配置的模型，请核实 MODEL_NAME")
    print(f"模型列表可用，找到 {model}。未调用推理，未查询余额。")


class Planner:
    def __init__(self, db, config, directory, deadline):
        self.db, self.cfg, self.directory, self.deadline = db, config, directory, deadline
        self.db.execute("""CREATE TABLE IF NOT EXISTS calls(
            id INTEGER PRIMARY KEY, step INTEGER, status TEXT, reserved INTEGER,
            used INTEGER, prompt TEXT, response TEXT, ts REAL)""")

    def totals(self):
        return self.db.execute("SELECT count(*), coalesce(sum(coalesce(used,reserved)),0) FROM calls").fetchone()

    system = SYSTEM
    observation = staticmethod(context)
    offline = staticmethod(rehearsal)

    def before_step(self):
        if (self.directory / "STOP").exists():
            raise Pause("收到 STOP 请求")
        if time.monotonic() >= self.deadline:
            raise Pause("本次运行时限已到")
        if self.cfg.get("explore") and shutil.disk_usage(self.directory).free < 2 * 1024**3:
            raise Pause("所在磁盘可用空间少于 2 GiB，请清理其他文件后恢复")

    def __call__(self, state):
        self.before_step()
        if self.cfg["mode"] == "demo":
            return self.offline(state)
        step = state["step"]
        saved = self.db.execute("SELECT response FROM calls WHERE step=? AND status='ok'", (step,)).fetchone()
        if saved:
            return parse(saved[0])
        if self.db.execute("SELECT 1 FROM calls WHERE status='pending'").fetchone():
            raise Pause("上次请求结果不明，确认可能重复扣费后用 --ack-uncertain 恢复")
        content = json.dumps(self.observation(state), ensure_ascii=False, separators=(",", ":"))
        reserve = len((self.system + content).encode()) + 512 + self.cfg["output"]
        count, used = self.totals()
        if count >= self.cfg["calls"] or used + reserve > self.cfg["tokens"]:
            raise Pause("累计请求或保守词元预算已到，按需提高上限")
        env = settings()
        base, key = env.get("OPENAI_BASE_URL") or "", env.get("OPENAI_API_KEY")
        if not key or not base.startswith("https://") or not env.get("MODEL_NAME"):
            raise Pause("缺少密钥、HTTPS 地址或模型名，请检查 .env")
        if env["MODEL_NAME"] != self.cfg["model"]:
            raise Pause("模型名已变更，请另建运行")
        payload = {"model": self.cfg["model"], "max_tokens": self.cfg["output"],
                   "temperature": 0.5, "response_format": {"type": "json_object"},
                   "chat_template_kwargs": {"thinking": False},
                   "messages": [{"role":"system","content":self.system},{"role":"user","content":content}]}
        # Commit a reservation BEFORE sending. An interrupted call cannot silently be reissued.
        with self.db:
            cid = self.db.execute("INSERT INTO calls(step,status,reserved,prompt,ts) VALUES(?,?,?,?,?)",
                                  (step, "pending", reserve, json.dumps(payload, ensure_ascii=False), time.time())).lastrowid
        try:
            r = requests.post(base.rstrip("/") + "/chat/completions", json=payload,
                              headers={"Authorization": "Bearer " + key, "Accept":"application/json"},
                              timeout=(10, 90), allow_redirects=False)
        except requests.RequestException as e:
            raise Pause(f"网络异常 {type(e).__name__}，请求结果不明，未重发") from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        try:
            if r.status_code != 200 or not isinstance(body, dict) or "error" in body:
                raise ValueError
            text = body["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip() or (not text.lstrip().startswith(("{", chr(96))) and "积分" in classify(200, text)):
                raise ValueError
        except (KeyError, IndexError, TypeError, ValueError):
            reason = classify(r.status_code, r.text[:3000])
            with self.db:
                self.db.execute("UPDATE calls SET status=? WHERE id=?", (reason, cid))
            raise Pause(reason)
        usage = body.get("usage")
        total = usage.get("total_tokens") if isinstance(usage, dict) else None
        if type(total) is not int or total <= 0:
            total = None  # In the absence of usage, keep the full reservation.
        with self.db:
            self.db.execute("UPDATE calls SET status='ok',used=?,response=? WHERE id=?",
                            (total, text, cid))
        return parse(text)
