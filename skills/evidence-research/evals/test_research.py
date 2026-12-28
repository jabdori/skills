"""Run from the skill root with python3 -IB evals/test_research.py."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "research.py"


def encode(x):
    return json.dumps(x, ensure_ascii=False).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


class Check(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.old = self.write("old.md", b"old")
        self.new = self.write("new.md", b"new")
        self.x = self.write("x", b"x")
        self.y = self.write("y", b"y")
        self.z = self.write("z", b"z")

    def write(self, name, data):
        p = self.base / name
        p.write_bytes(data)
        return {"path": name, "sha256": digest(data)}

    def cli(self, *args, code=0):
        p = subprocess.run([sys.executable, "-IB", str(SCRIPT), *args],
                           cwd=self.base, capture_output=True, timeout=8)
        self.assertEqual(p.returncode, code, (args, p.stdout, p.stderr))
        if code == 2:
            self.assertFalse(p.stdout)
            self.assertTrue(p.stderr)
            self.assertNotIn(b"Traceback", p.stderr)
        else:
            return json.loads(p.stdout)

    def freeze(self, data):
        self.write("plan.json", encode(data))
        key = self.cli("freeze", "plan.json", "lock.json")["seal"]
        self.assertEqual(key, digest((self.base / "lock.json").read_bytes()))
        return key

    def setup_trial(self):
        self.cmd = "tally"
        self.plan = {"kind":"trial", "decision":"선택", "criterion":"적합성", "stop":"비용 초과",
                     "cost_unit":"s", "repeats":1, "variants":[{"id":"A","path":"old.md"},
                    {"id":"B","path":"new.md"}], "cases":[{"id":k,"input":k,"group":group,
                    "expect":result} for k, group, result in [
                        ("x","test","allow"), ("y","test","block"), ("z","new","defer")]]}
        self.key = self.freeze(self.plan)
        self.events = [{"run":v+k, "seal":self.key, "case":k, "variant":v,
                        "repeat":1, "input_sha256":digest(k.encode()),
                        "subject_sha256":file["sha256"], "result":observed, "cost":cost}
                       for v, file, answers in [("A",self.old,["block","block","allow"]),
                                               ("B",self.new,["allow","allow","defer"])]
                       for k, observed, cost in zip("xyz", answers, [0,0.3,None])]
        self.assertEqual(self.cli("hash", "old.md")["sha256"], self.old["sha256"])

    def run_rows(self, records, code=0, seal=None):
        b = b"".join(encode(r)+b"\n" for r in records)
        self.write("run.jsonl", b)
        v = self.cli(self.cmd, "lock.json", "run.jsonl", "--seal", seal or self.key, code=code)
        if v:
            self.assertEqual(v["records_sha256"], digest(b))
        return v

    def test_unchanged_net_can_hide_opposite_movements(self):
        self.setup_trial()
        out = self.run_rows(self.events)
        pair = out["groups"]["test"]["paired"]
        self.assertEqual(pair["gain"], [["x",1]])
        self.assertEqual(pair["regression"], [["y",1]])
        cols = out["groups"]["test"]["variants"]
        self.assertEqual([cols[k]["correct"] for k in "AB"], [1,1])
        self.assertEqual(cols["B"]["false_allow"], 1)
        self.assertEqual(cols["A"]["over_block"], 1)
        self.assertEqual(cols["A"]["reported_cost_rows"], 2)
        self.assertEqual(cols["A"]["known_cost"], "0.3")
        fresh = out["groups"]["new"]["variants"]["B"]
        self.assertIsNone(fresh["known_cost"])
        self.assertEqual(fresh["correct"], 1)
        self.assertEqual(self.run_rows(list(reversed(self.events)))["groups"], out["groups"])

    def test_only_unobserved_rows(self):
        self.setup_trial()
        report = self.run_rows([],1)
        self.assertEqual(len(report["unresolved"]), 6)
        a = report["groups"]["test"]["variants"]["A"]
        self.assertIsNone(a["correct_pct_decided"])
        self.assertEqual(a["correct_pct_planned"], 0)
        self.assertEqual(a["missing"], 2)

    def test_incomplete_costs_and_skips(self):
        self.setup_trial()
        self.events[0].update(result="error",cost=0.1)
        self.events[1]["result"]="skip"
        self.events[3]["result"]="unknown"
        report=self.run_rows(self.events[:-1],1)
        self.assertEqual({m[3] for m in report["unresolved"]},{"error","skip","unknown","missing"})
        self.assertEqual(len(report["groups"]["test"]["paired"]["incomparable"]),2)
        self.assertEqual(report["groups"]["test"]["variants"]["A"]["known_cost"],"0.4")

    def test_partial_io_cost_and_binding(self):
        self.setup_trial()
        row = dict(self.events[0], input_sha256=None,subject_sha256=None,result="error",cost=5)
        report = self.run_rows([row,*self.events[1:]],1)
        g = report["groups"]["test"]
        self.assertEqual(g["variants"]["A"]["known_cost"], "5.3")
        self.assertEqual(g["decided_pairs_with_both_costs"],1)
        self.assertEqual(g["paired_costs"],{"A":"0.3","B":"0.3"})
        self.run_rows([dict(row,result="allow")],2)
        self.run_rows([dict(row,subject_sha256="wrong")],2)
        self.run_rows([dict(row,seal="wrong")],2)

    def test_pinned_records(self):
        self.setup_trial()
        h = self.run_rows(self.events)["records_sha256"]
        self.cli("tally","lock.json","run.jsonl","--seal",self.key,"--records-sha256",h)
        self.run_rows(self.events[::-1])
        self.cli("tally","lock.json","run.jsonl","--seal",self.key,"--records-sha256",h,code=2)

    def test_repeats_are_distinct_pairs(self):
        self.setup_trial()
        self.plan["repeats"]=2
        self.write("plan2.json",encode(self.plan))
        key=self.cli("freeze","plan2.json","lock2.json")["seal"]
        rows=[dict(x,repeat=i,seal=key,run=x["run"]+str(i))for x in self.events for i in (1,2)]
        self.write("both",b"\n".join(map(encode,rows)))
        o=self.cli("tally","lock2.json","both","--seal",key)
        self.assertEqual(o["groups"]["test"]["paired"]["gain"],[["x",1],["x",2]])

    def test_bad_observations(self):
        self.setup_trial()
        for edit in ({"run":"Ax"},{"variant":"A"},{"case":"missing"},{"variant":"extra"},
                     {"repeat":0},{"repeat":True},{"repeat":2},{"result":"positive"},
                     {"seal":"wrong"},{"input_sha256":"wrong"},{"subject_sha256":"wrong"},
                     {"cost":float("nan")},{"cost":-1},{"cost":True},{"cost":0.0000000001},
                     {"cost":10**12},{"note":"extra"}):
            with self.subTest(change=edit):
                self.run_rows([*self.events[:3],dict(self.events[3],**edit),*self.events[4:]],2)
        self.run_rows(self.events+[dict(self.events[0],run="new-id")],2)

    def test_lock_immutability(self):
        self.setup_trial()
        self.cli("freeze","plan.json","lock.json",code=2)
        self.run_rows(self.events,2,seal="changed")
        for k in ("x","new.md","plan.json","lock.json"):
            old=(self.base/k).read_bytes()
            self.write(k,old+b" ")
            self.run_rows(self.events,2)
            self.write(k,old)

    def test_invalid_inputs(self):
        self.setup_trial()
        for k in ("plan.json","lock.json"):
            self.write(k,b'{"kind":"trial","kind":"handoff"}')
        self.cli("freeze","plan.json","alt.lock",code=2)
        self.cli("hash","../plan.json",code=2)
        for bad in ("../x",str(self.base/"x"),"absent", "old.md/..", "C:\\x"):
            self.plan["cases"][0]["input"]=bad
            self.write("plan.json",encode(self.plan))
            self.cli("freeze","plan.json","alt.lock",code=2)
        self.assertFalse((self.base/"alt.lock").exists())

    def test_no_links(self):
        try:
            (self.base/"alias").symlink_to(self.base/"old.md")
        except OSError:
            self.skipTest("filesystem does not permit symbolic links")
        self.cli("hash","alias",code=2)

    def setup_audit(self):
        self.cmd="audit"
        self.key=self.freeze({"kind":"handoff","goal":"two outcomes","requirements":[
            {"id":"a","criterion":"customer accepted","independent":True},
            {"id":"b","criterion":"published locally","independent":False}]})
        self.pa=self.write("observed-a",encode({"id":"a","seal":self.key,"subject":self.new,
                         "author":"ca","verdict":"pass","observation":"direct check"}))
        self.pb=self.write("observed-b",encode({"id":"b","seal":self.key,"subject":self.x,
                         "author":"ca","verdict":"pass","observation":"on-site test"}))
        self.approval={"id":"a","author":"ca","reviewer":"rb","verdict":"pass",
                       "basis":"local witness","subject":self.new,"proof":self.pa,"seal":self.key}
        self.a={"id":"a","seal":self.key,"owner":"ed","author":"ca","status":"met",
                "subject":self.new,"proof":self.pa,"review":self.write("record",encode(self.approval))}
        self.b={"id":"b","seal":self.key,"owner":"ca","author":"ca","status":"met",
                "subject":self.x,"proof":self.pb,"review":None}

    def test_audit_is_not_acceptance(self):
        self.setup_audit()
        r=self.run_rows([self.b,self.a])
        self.assertEqual(set(r["bindings_checked"]),{"a","b"})
        self.assertFalse(r["unresolved"])
        self.assertNotIn("approved",r)
        self.assertNotIn("complete",r)
        self.assertEqual(self.run_rows([self.a],1)["unresolved"],[{"id":"b","status":"missing"}])

    def test_pending_items_do_not_pass(self):
        self.setup_audit()
        for state in ("unmet","blocked","unknown"):
            p={"id":"b","seal":self.key,"status":state,"owner":"ed","reason":"wait","next":"read status"}
            self.assertEqual(self.run_rows([self.a,p],1)["unresolved"],[
                {"id":"b","owner":"ed","status":state,"reason":"wait","next":"read status"}])
            self.run_rows([self.a,dict(p,next="")],2)

    def test_audit_requires_exact_approval(self):
        self.setup_audit()
        for update in ({"id":"z"},{"owner":" "},{"status":"complete"},{"review":None},
                       {"subject":self.old},{"author":"someone else"},{"seal":"stale"},
                       {"proof":self.pb},{"proof":self.new}):
            self.run_rows([dict(self.a,**update),self.b],2)
        for update in ({"reviewer":"CA"},{"reviewer":"ca"},{"subject":self.old},
                       {"author":"sb"},{"id":"b"},{"seal":"wrong"},{"basis":""},{"verdict":"hold"}):
            copy=self.write("different",encode(dict(self.approval,**update)))
            self.run_rows([dict(self.a,review=copy),self.b],2)
        self.run_rows([self.a,self.b,self.b],2)

    def test_byte_equality_and_mutation(self):
        self.setup_audit()
        for value in (b"x",b""):
            self.run_rows([self.a,dict(self.b,proof=self.write("copy",value))],2)
        for k in ["record","new.md","observed-a"]:
            orig=(self.base/k).read_bytes()
            self.write(k,orig+b"!")
            self.run_rows([self.a,self.b],2)
            self.write(k,orig)

    def test_nonreviewed_subject_cannot_change_silently(self):
        self.setup_audit()
        self.run_rows([self.a,dict(self.b,subject=self.old)],2)
        old=json.loads((self.base/"observed-b").read_text())
        for change in ({"verdict":"fail"},{"id":"a"},{"author":"other"},{"observation":""}):
            proof=self.write("new-evidence",encode(dict(old,**change)))
            self.run_rows([self.a,dict(self.b,proof=proof)],2)

    def test_plain_observation_is_locatable(self):
        self.setup_audit()
        old = self.write("old-proof.txt", b"applied")
        self.write("status", encode(dict(self.b, proof=old)))
        p = subprocess.run([sys.executable, "-IB", str(SCRIPT), "audit",
                            "lock.json", "status", "--seal", self.key],
                           cwd=self.base, capture_output=True, timeout=8)
        self.assertEqual(p.returncode, 2)
        self.assertIn(b"b: 'old-proof.txt': expected observation JSON", p.stderr)

    def test_shared_revision_across_requirements(self):
        self.cmd="audit"
        self.key=self.freeze({"kind":"handoff","goal":"exact same publication",
          "requirements":[{"id":k,"criterion":"use","independent":False,"target":"edition"} for k in "ab"]})
        def row(k,subject):
            fixed=dict(id=k,seal=self.key,subject=subject,author="editor")
            proof=self.write(k+subject["path"],encode(dict(fixed,verdict="pass",observation="seen")))
            return dict(fixed,status="met",proof=proof,review=None,owner="editor")
        a=row("a",self.x)
        self.run_rows([a,row("b",self.x)])
        self.run_rows([a,row("b",self.y)],2)
        copy=self.write("second-copy",b"x")
        self.run_rows([a,row("b",copy)],2)

    def test_duplicate_label_normalization(self):
        self.setup_trial()
        self.plan["cases"][0]["id"]="é"
        self.plan["cases"][1]["id"]="e\u0301"
        self.write("plan.json",encode(self.plan))
        self.cli("freeze","plan.json","bad.lock",code=2)

    def test_record_imports_reject_duplicate_keys(self):
        self.setup_trial()
        self.write("run.jsonl",encode(self.events[0])[:-1]+b',"cost":0}')
        self.cli("tally","lock.json","run.jsonl","--seal",self.key,code=2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
