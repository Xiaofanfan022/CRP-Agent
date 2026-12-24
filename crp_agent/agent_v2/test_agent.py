"""Network-free integration tests with actual LangGraph and SQLite checkpoints."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import requests

from .math_tools import construct, evaluate, remaining_moves, neighborhood, sweep
from .planner import classify, parse
from .runner import run, lock


def response(action, args):
    data = {"action":action,"args":args,"reason":"理由","feedback":"观察","expected":"目标"}
    r = Mock(status_code=200)
    r.json.return_value = {"choices":[{"message":{"content":json.dumps(data)}}],
                           "usage":{"total_tokens":150}}
    return r


class TestGraph(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.cfg = dict(mode="run", model="test", output=600, limit=5,
                        tasks=["gap"], calls=4, tokens=50000)
        env = patch("crp_agent.agent_v2.planner.settings", return_value={
            "OPENAI_API_KEY":"fake-secret","OPENAI_BASE_URL":"https://fake.invalid/v1","MODEL_NAME":"test"})
        env.start()
        self.addCleanup(env.stop)
        http = patch("crp_agent.agent_v2.planner.requests.post")
        self.post = http.start()
        self.addCleanup(http.stop)

    def execute(self, ack=False):
        return run(self.path, self.cfg, 1, ack)

    def steps(self):
        return [json.loads(x) for x in (self.path/"trace.jsonl").read_text(encoding="utf8").splitlines()]

    def test_pause_before_request_and_resume(self):
        self.post.side_effect = [response("cycle",{"n":5}),response("join",{"a":5,"b":5})]
        self.cfg["calls"] = 1
        self.assertEqual(self.execute(),2)
        self.assertEqual(len(self.steps()),1)
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,1)
        self.cfg["calls"] = 2
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.post.call_count,2)
        self.assertEqual([e["outcome"]["score"] for e in self.steps()],[-1,0])
        content = self.post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertEqual(json.loads(content)["recent"][0]["observation"]["score"],-1)
        for f in self.path.iterdir():
            self.assertNotIn(b"fake-secret", f.read_bytes())

    def test_inequality_repair_after_pause(self):
        self.cfg.update(tasks=["inequalities"], limit=2, calls=1)
        args = dict(target="chi", direction="le", predictors=["omega"], signs=[1], strategy="color")
        self.post.side_effect = [response("propose", args),
            response("repair", dict(args, predictors=["n","alpha"], signs=[1,-1]))]
        self.assertEqual(self.execute(), 2)
        first, = self.steps()
        self.assertEqual(first["status"], "refuted")
        self.assertEqual(first["outcome"]["counterexample"]["inv"]["n"], 11)
        self.cfg["calls"] = 2
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.post.call_count, 2)
        prompt = self.post.call_args.kwargs["json"]["messages"][1]["content"]
        self.assertIn("repair",json.loads(prompt)["allowed_actions"])
        self.assertGreater(json.loads(prompt)["recent"][0]["evidence"]["violation"], 0)
        self.assertNotIn("holdout", prompt)
        second = self.steps()[1]
        self.assertEqual(second["parent"], 1)
        self.assertEqual(second["status"], "survived")
        self.assertEqual(second["outcome"]["holdout"]["violations"], 0)
        from .inequalities import verify
        verify(self.steps())

    def test_holdout_only_on_completion(self):
        self.cfg.update(tasks=["inequalities"], limit=2, calls=1)
        args = dict(target="chi", direction="le", predictors=["n","alpha"], signs=[1,-1], strategy="color")
        self.post.return_value = response("propose", args)
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.steps()[0]["status"], "pending")
        self.assertNotIn("holdout", self.steps()[0]["outcome"])
        self.cfg["calls"] = 2
        self.assertEqual(self.execute(),0)
        self.assertEqual([e["status"] for e in self.steps()], ["survived","duplicate"])
        self.assertNotIn("holdout", self.post.call_args.kwargs["json"]["messages"][1]["content"])

    def test_inequality_equivalence(self):
        from .inequalities import canonical, form_for
        first = dict(target="chi",direction="le",coef={"omega":2},b=1)
        moved = dict(target="omega",direction="ge",coef={"chi":0.5},b=-0.5)
        self.assertEqual(canonical(first), canonical(moved))
        self.assertNotEqual(canonical(first), canonical(dict(moved,direction="le")))
        with self.assertRaises(ValueError):
            form_for(dict(action="propose", args=dict(target="chi",direction="le",
                predictors=["chi"],signs=[1],strategy="color")))

    def test_suggestions_after_stalling(self):
        self.cfg.update(tasks=["inequalities"], limit=3)
        args = dict(target="chi", direction="ge", predictors=["omega"], signs=[1], strategy="color")
        self.post.return_value = response("propose",args)
        self.assertEqual(self.execute(),0)
        observation = json.loads(self.post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertEqual(observation["allowed_actions"], ["propose"])
        self.assertNotIn("chi",observation["suggested_targets"])
        self.assertIn("rho",observation["suggested_targets"])

    def test_finish_at_pause_does_not_request_model(self):
        self.cfg.update(tasks=["inequalities"],limit=4,calls=1)
        self.post.return_value = response("propose",dict(target="chi",direction="le",
                            predictors=["n","alpha","omega"], signs=[1,-1,1],strategy="color"))
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.steps()[0]["status"],"pending")
        self.assertEqual(run(self.path,self.cfg,1,finish=True),0)
        self.assertEqual(self.steps()[0]["status"],"survived")
        self.cfg["calls"] = 4
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.post.call_count,1)
        stats = json.loads((self.path/"analysis.json").read_text(encoding="utf8"))
        check = stats["integer_checks"]["1"]
        self.assertEqual(check["scale"],2)
        self.assertEqual(check["status"],"checked")
        self.assertEqual(check["stages"]["holdout"]["tight"],718)
        self.assertEqual(self.steps()[0]["outcome"]["holdout"]["count"],24129)

    def test_original_and_expanded_holdout(self):
        from .inequalities import datasets, check_table
        D,V,T = datasets()
        old_d,old_v,old_t = datasets(False)
        self.assertIs(D,old_d)
        self.assertIs(V,old_v)
        self.assertEqual((len(D),len(V),len(old_t),len(T)),(13598,10279,3933,24129))
        eq = dict(target="chi",direction="le",coef={"n":.5,"alpha":-.5,"omega":.5},b=.5)
        self.assertEqual(check_table(eq,old_t,"holdout")["tight"],6)
        self.assertEqual(check_table(eq,T,"holdout")["tight"],718)

    def test_evidence_memory_past_window_and_guidance(self):
        self.cfg.update(tasks=["inequalities"],limit=8,calls=8,tokens=120000)
        self.post.return_value = response("propose",dict(target="chi",direction="le",
                            predictors=["n","alpha"], signs=[1,-1],strategy="color"))
        self.assertEqual(self.execute(),0)
        obs = json.loads(self.post.call_args.kwargs["json"]["messages"][1]["content"])
        self.assertEqual(len(obs["recent"]),5)
        self.assertEqual(obs["memory"]["pending_examples"][0]["round"],1)
        self.assertNotIn("holdout",json.dumps(obs))
        self.assertTrue(obs["fresh_forms"])
        self.assertTrue(set(obs["fresh_forms"]).isdisjoint(obs["recent_forms"]))

    def test_stall_guard_and_invalid_action(self):
        self.cfg.update(tasks=["inequalities"],limit=18,calls=18,tokens=120000)
        self.post.return_value = response("repair",{})
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.post.call_count,10)
        self.assertTrue(all(e["status"]=="invalid" for e in self.steps()))

    def test_integer_lower_bound_and_spectral_skip(self):
        from .audit import integer_check
        from .inequalities import datasets
        eq = dict(target="chi",direction="ge",coef={"omega":1.0},b=0)
        self.assertEqual(integer_check(eq,datasets())["status"],"checked")
        self.assertEqual(integer_check(dict(eq,b=1),datasets())["status"],"violated")
        self.assertEqual(integer_check(dict(eq,target="rho"),())["status"],"spectral")
        self.assertEqual(integer_check(dict(eq,b=1/13),())["status"],"no_simple_fraction")

    def test_guided_round_uses_no_http_and_is_labelled(self):
        self.cfg.update(tasks=["inequalities"],limit=4,calls=4,guided=True)
        self.post.return_value = response("propose",dict(target="chi",direction="ge",
                            predictors=["omega"], signs=[1],strategy="color"))
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.post.call_count,3)
        self.assertEqual(self.steps()[3]["decision"]["origin"],"rule")
        self.assertNotEqual(self.steps()[3]["decision"]["args"]["target"],"chi")
        self.assertNotEqual(self.steps()[3]["status"],"duplicate")
        from .inequalities import verify
        verify(self.steps())

    def test_exploration_space_and_exhaustion(self):
        from .exploration import catalogue, choices, size
        keys = [k for p in catalogue().values() for k,f in p]
        self.assertEqual(len(set(keys)),10368)
        self.assertEqual(size(),10368)
        self.assertEqual(list(choices(keys,24)),[])
        self.assertEqual([f.key for f in choices(keys[:-1],24)],keys[-1:])
        batch=list(choices([],1))
        self.assertEqual(len({(f.target,f.direction) for f in batch}),12)

    def test_extended_probe_for_disjoint_cliques(self):
        from .inequalities import probe
        eq = dict(target="alpha",direction="ge",coef={"m":-1/16,"n":7/16},b=-.75)
        w = probe(eq,"dense",23,extended=True)["counterexample"]
        self.assertEqual(w["source"],"disjoint")
        self.assertEqual(w["inv"]["n"],16)
        self.assertAlmostEqual(w["violation"],.75)

    def test_quadratic_forms_and_checks(self):
        from .inequalities import form_for, canonical, datasets, witness, product_discovery
        from .exploration import size, choices, proposal
        from .audit import integer_check
        self.assertEqual(size(True),167184)
        self.assertNotIn("n*m",datasets()[0].columns)
        self.assertIn("m*n", product_discovery().columns)
        self.assertNotIn("m*n",datasets()[0].columns)
        for f in choices([],10,50,quadratic=True):
            self.assertEqual(form_for(proposal(f,2),quadratic=True),f)
        def form(*terms, quadratic=True):
            return form_for(dict(action="propose",args=dict(target="m",direction="ge",
                       predictors=list(terms),signs=[1]*len(terms),strategy="color")),quadratic=quadratic)
        self.assertEqual(form("chi*n","n"),form("n","n*chi"))
        for terms in [("m*n",),("n*chi","n*n"),("n",),("n**2",),("x*y",),("n*n","n","n")]:
            with self.assertRaises(ValueError):
                form(*terms)
        with self.assertRaises(ValueError):
            form("n*chi",quadratic=False)
        eq = dict(target="m",direction="ge",coef={"chi*chi":.5,"chi":-.5},b=0)
        self.assertNotEqual(canonical(eq),canonical(dict(eq,coef={"chi*n":.5,"chi":-.5})))
        self.assertEqual(integer_check(eq,datasets())["status"],"checked")
        self.assertEqual(integer_check(dict(eq,coef={"n*rho":.5}),())["status"],"spectral")
        self.assertAlmostEqual(witness(eq,3,[(0,1),(0,2),(1,2)],"test")["violation"],0)

    def test_quadratic_rolling_resume_and_replay(self):
        import sqlite3
        from contextlib import closing
        from .inequalities import verify
        self.cfg.update(tasks=["inequalities"],limit=86,calls=54,tokens=2000000,
                        explore=True,quadratic=True)
        self.post.return_value=response("propose",dict(target="m",direction="ge",
                           predictors=["chi*chi","chi"],signs=[1,-1],strategy="color"))
        self.assertEqual(self.execute(),2)
        before=self.steps()
        self.assertEqual(before[0]["status"],"pending")
        self.assertTrue(any(e["decision"].get("origin")=="rule" for e in before))
        with closing(sqlite3.connect(self.path/"state.sqlite")) as db:
            count=db.execute("SELECT count(*) FROM checkpoints").fetchone()[0]
            self.assertTrue(128<=count<=192,count)
        self.cfg["calls"]=100
        self.assertEqual(self.execute(),0)
        items=self.steps()
        self.assertEqual(len(items),86)
        self.assertEqual(items[0]["status"],"survived")
        self.assertEqual([e["decision"] for e in before],[e["decision"] for e in items[:len(before)]])
        self.assertIn("167184",(self.path/"summary.md").read_text(encoding="utf8"))
        verify(items,explore=True,quadratic=True)

    def test_exploration_repeated_model_and_resume(self):
        from .inequalities import verify
        self.cfg.update(tasks=["inequalities"],limit=16,calls=4,tokens=250000,explore=True)
        self.post.return_value = response("propose",dict(target="chi",direction="ge",
                            predictors=["omega"], signs=[1],strategy="color"))
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,4)
        before = self.steps()
        self.cfg["calls"]=16
        self.assertEqual(self.execute(),0)
        items = self.steps()
        self.assertEqual(len(items),16)
        self.assertEqual([e["decision"] for e in before],[e["decision"] for e in items[:len(before)]])
        automatic = [e for e in items if "batch_size" in e["outcome"]]
        self.assertTrue(automatic)
        self.assertEqual(self.post.call_count+len(automatic),16)
        self.assertTrue(any(e["status"] in ("refuted","survived","holdout_failed") for e in automatic))
        self.assertTrue(all(e["outcome"]["batch_size"]<=12 for e in automatic))
        verify(items,explore=True)

    def test_compact_checkpoints_are_backward_compatible(self):
        from .runner import CompactCheckpoint, JsonPlusSerializer
        new, old = CompactCheckpoint(), JsonPlusSerializer()
        data = {"forms": ["alpha ge [+m,-n]"]*1000, "step": 3001}
        packed = new.dumps_typed(data)
        self.assertTrue(packed[0].startswith("zlib:"))
        self.assertEqual(new.loads_typed(packed), data)
        self.assertEqual(new.loads_typed(old.dumps_typed(data)), data)

    def test_large_exploration_low_space_resume_and_finish(self):
        self.cfg.update(tasks=["inequalities"], limit=15000, calls=1, explore=True)
        with patch("crp_agent.agent_v2.planner.shutil.disk_usage", return_value=Mock(free=1024)):
            self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,0)
        self.post.return_value = response("propose",dict(target="chi",direction="le",
                            predictors=["omega"], signs=[1],strategy="color"))
        self.assertEqual(self.execute(),2)
        self.assertEqual(len(self.steps()),1)
        self.assertEqual(run(self.path,self.cfg,1,finish=True),0)
        self.assertEqual(self.post.call_count,1)

    def test_ten_unproductive_rounds_do_not_end_exploration(self):
        self.cfg.update(tasks=["inequalities"],limit=12,calls=12,explore=True)
        self.post.return_value = response("propose",dict(target="chi",direction="le",
                            predictors=["omega"], signs=[1],strategy="color"))
        with patch("crp_agent.agent_v2.inequalities.solve_form",return_value=None):
            self.assertEqual(self.execute(),0)
        items = self.steps()
        self.assertEqual(len(items),12)
        self.assertEqual(self.post.call_count,2)
        screened=[r["form"] for e in items for r in e["outcome"].get("screened",[])]
        self.assertEqual(len(screened),120)
        self.assertEqual(len(set(screened)),120)

    def test_credit(self):
        r = Mock(status_code=403, text="可用积分已耗尽")
        self.post.side_effect = [r, response("join",{"a":5,"b":5})]
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,1)
        self.assertIn("积分", (self.path/"status.json").read_text(encoding="utf8"))
        self.assertEqual(self.execute(),0)

    def test_no_silent_retry(self):
        self.post.side_effect = [requests.Timeout(),response("join",{"a":5,"b":5})]
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,1)
        self.assertEqual(self.execute(ack=True),0)
        self.assertEqual(self.post.call_count,2)

    def test_reuse_response_after_crash(self):
        self.post.return_value = response("join",{"a":5,"b":5})
        with patch("crp_agent.agent_v2.planner.parse",side_effect=RuntimeError("crash")):
            with self.assertRaises(RuntimeError):
                self.execute()
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.post.call_count,1)
        self.assertEqual(len(self.steps()),1)

    def test_recover_from_invalid_tool_and_switch_task(self):
        self.cfg["tasks"] = ["gap","edges"]
        self.post.side_effect = [response("edit",{"toggle":[[1,3]]}), response("cycle",{"n":5}),
                                 response("edit",{"toggle":[[1,3]]}), response("abandon",{}),
                                 response("clique_isolates",{"n":10,"size":9})]
        self.cfg["calls"] = 5
        self.assertEqual(self.execute(),0)
        self.assertEqual([e["outcome"]["kind"] for e in self.steps()],
                         ["invalid","verified","verified","abandon","verified"])
        self.assertEqual(self.steps()[-1]["status"],"达标")

    def test_repetition_and_invalid_output(self):
        self.post.return_value = response("cycle",{"n":5})
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.steps()[-1]["outcome"]["kind"],"duplicate")
        self.assertEqual(self.post.call_count,4)
        self.assertEqual(parse("oops")["action"],"invalid")
        self.assertEqual(parse('{"x": NaN}')["action"],"invalid")

    def test_budget_stop_and_lock(self):
        self.cfg["tokens"]=10
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,0)
        self.cfg["tokens"]=50000
        (self.path/"STOP").touch()
        self.assertEqual(self.execute(),2)
        self.assertEqual(self.post.call_count,0)
        with lock(self.path):
            with self.assertRaises(SystemExit):
                with lock(self.path):
                    self.fail("double lock")

    def test_search(self):
        self.cfg["limit"]=2
        self.post.side_effect = [response("cycle",{"n":5}),response("neighborhood",{"mode":"both","count":16})]
        self.assertEqual(self.execute(),0)
        out = self.steps()[-1]["outcome"]
        self.assertEqual(len(set(out["batch"])),10)
        self.assertEqual(sum(out["histogram"].values()),10)
        self.assertIn(out["graph"],out["batch"])

    def test_transient_lock(self):
        import os
        replace = os.replace
        failures = [True]
        def busy_once(src, dest):
            if dest.name == "summary.md" and failures:
                failures.pop()
                raise PermissionError
            return replace(src, dest)
        self.post.return_value = response("join",{"a":5,"b":5})
        with patch("crp_agent.agent_v2.runner.os.replace", side_effect=busy_once):
            self.assertEqual(self.execute(),0)
        self.assertEqual(len(self.steps()),1)
        self.assertEqual(self.post.call_count,1)

    def test_observation_after_exhausted_additions(self):
        k = construct("explore15", {"action":"mycielski","args":{"base":7}}, {}, 0)
        dec = {"args":{"mode":"add","count":120}}
        out, keys = neighborhood("explore15", dec, {"graph":k}, [k], 42)
        self.assertEqual(len(keys),77)
        self.assertEqual(out["histogram"], {"-2":21,"-3":56})
        self.assertEqual(remaining_moves(k, [k]+keys), {"add":0,"remove":28})

    def test_sweep_memory_and_constraints(self):
        self.cfg["tasks"] = ["stable"]
        self.post.side_effect = [response("sweep",{"n":10}),response("sweep",{"n":12})]
        self.assertEqual(self.execute(),0)
        inputs = json.loads(self.post.call_args.kwargs["json"]["messages"][-1]["content"])
        self.assertEqual(inputs["allowed_n"],[10,11,12])
        self.assertEqual(inputs["unswept_orders"],[11,12])
        self.assertEqual(inputs["valid_mycielski_base"],[5])
        self.assertEqual(inputs["recent"][0]["observation"]["tested_now"],32)
        self.assertEqual(self.steps()[-1]["outcome"]["winning_distances"],[1,4,5,6])
        with self.assertRaises(ValueError):
            sweep("stable",{"args":{"n":13}},[])

    def test_transfer_only_between_compatible_tasks(self):
        self.cfg.update(tasks=["stable3","explore15","stable"],limit=1)
        self.post.side_effect = [response("sweep",{"n":15}), response("abandon",{}), response("abandon",{})]
        self.assertEqual(self.execute(),0)
        prompts = [json.loads(c.kwargs["json"]["messages"][1]["content"]) for c in self.post.call_args_list]
        self.assertEqual(prompts[1]["unswept_orders"], [])
        self.assertEqual(prompts[1]["inherited_graphs"],128)
        self.assertEqual(prompts[1]["best"]["failed_deletions"],list(range(15)))
        self.assertEqual(prompts[2]["inherited_graphs"],0)

    def test_oversized_edit_is_rejected_not_truncated(self):
        key = construct("gap", {"action":"cycle","args":{"n":5}}, {}, 0)
        decision = {"action":"edit","args":{"toggle":[[0,2]]*12}}
        with self.assertRaisesRegex(ValueError, "实际提交 12 对"):
            construct("gap", decision, {"graph":key}, 2)

    def test_known_witness(self):
        key = construct("stable",{"action":"circulant","args":{"n":12,"distances":[1,4,5,6]}},{},1)
        result = evaluate("stable",key)
        self.assertEqual(result["passed"],13)
        self.assertEqual(result["score"],0)
        with self.assertRaises(ValueError):
            construct("gap",{"action":"cycle","args":{"n":12}},{},1)
        self.assertIn("网络", classify(403,"当前网络环境不支持"))
        self.assertIn("限流", classify(429,"rate limit"))
        self.assertIn("积分", classify(402,""))
