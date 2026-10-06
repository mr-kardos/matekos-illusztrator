"""Offline test of the LLM pipeline: a fake client replays scripted responses, so the retry loop,
parsing, validation, feedback and file output are tested without an API key.

    python tests/test_pipeline_offline.py
"""
import copy
import json
import warnings
import numpy as np
import math
import os
import shutil
import sys
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from pipeline_core import illustrate_task, load_config  # noqa: E402

# a newer NumPy refuses 2-component cross products; treat its deprecation warning as the error it becomes
warnings.filterwarnings("error", message="Arrays of 2-dimensional vectors")


def claude_config():
    cfg = load_config()
    cfg.update(provider="anthropic", model="claude-sonnet-5-5")
    return cfg


class FakeClient:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []
        self.messages = self

    def create(self, **kw):
        self.calls.append(copy.deepcopy(kw))
        text = self.replies.pop(0)
        usage = SimpleNamespace(input_tokens=300, output_tokens=4000,
                                cache_creation_input_tokens=12000 if len(self.calls) == 1 else 0,
                                cache_read_input_tokens=0 if len(self.calls) == 1 else 12000)
        return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking="..."),
                                        SimpleNamespace(type="text", text=text)],
                               usage=usage, stop_reason="end_turn")


def spec(name):
    with open(f"examples/{name}.json", encoding="utf-8") as f:
        return json.load(f)


def run(title, replies, expect_ok, expect_attempts):
    out = "/tmp/pipeline_test"
    shutil.rmtree(out, ignore_errors=True)
    client = FakeClient(replies)
    logs = []
    r = illustrate_task("dummy task text", out, name="t", client=client, config=claude_config(), log=logs.append)
    ok = r.ok == expect_ok and len(r.attempts) == expect_attempts
    print(f"{'PASS' if ok else 'FAIL'}  {title}: ok={r.ok}, attempts={len(r.attempts)}, cost=${r.cost_usd}, {r.message}")
    if not ok:
        print("\n".join(logs))
    return client, r, ok


all_ok = True

# 1. correct spec at once
_, r, ok = run("correct on first try", [json.dumps(spec("07_hurnegyszog_terulet"), ensure_ascii=False)], True, 1)
all_ok = all_ok and bool(ok) and os.path.exists("/tmp/pipeline_test/t.png")

# 2. mirrored vertex labels (wrong 'which') inside a code fence -> checks fail -> fixed
bad = spec("10_koord_hurtrapez")
for o in bad["objects"]:
    if o.get("id") == "A": o["which"] = 0
    if o.get("id") == "B": o["which"] = 1
client, r, ok = run("failed checks, then fixed",
                    ["Here is the spec:\n```json\n" + json.dumps(bad, ensure_ascii=False) + "\n```",
                     json.dumps(spec("10_koord_hurtrapez"), ensure_ascii=False)], True, 2)
feedback = client.calls[1]["messages"][-1]["content"]
all_ok = all_ok and bool(ok) and "check failed" in feedback and "coords" in feedback
print("      feedback sent back:", feedback.splitlines()[3][:110], "...")
all_ok &= client.calls[0]["system"][0]["cache_control"]["type"] == "ephemeral"   # cached (ttl from config)
all_ok &= client.calls[0]["output_config"]["effort"] == "medium" and client.calls[1]["output_config"]["effort"] == "high"

# 3. broken JSON, then a format error, then correct
fmt = spec("04_thales")
fmt["objects"][1]["radios"] = 3
client, r, ok = run("broken JSON, format error, then fixed",
                    ['{"task": "x", "solution": ', json.dumps(fmt, ensure_ascii=False),
                     json.dumps(spec("04_thales"), ensure_ascii=False)], True, 3)
all_ok = all_ok and bool(ok) and "radios" in client.calls[2]["messages"][-1]["content"]

# 4. a '?' label and missing checks every time -> no figure
q = spec("02_tangents_from_point")
q["objects"][7]["label"] = "?"
_, r, ok = run("never fixed", [json.dumps(q, ensure_ascii=False)] * 3, False, 3)
all_ok = all_ok and bool(ok) and not os.path.exists("/tmp/pipeline_test/t.png")

# 5. out-of-scope task: the model declines, no retries, no figure
_, r, ok = run("unsupported task", ['{"unsupported": "this is a statistics task, there is no 2D figure"}'], False, 1)
all_ok = all_ok and bool(ok) and "no figure" in r.message

# 5b. task 37 from the test set (deliberately mixed up): the answers expected from the model, handled without retries
for title, reply in (("mixed-up task (37)", '{"unsupported": "A H, P és R pontokat a szöveg nem definiálja."}'),):
    _, r, ok = run(title, [reply], False, 1)
    all_ok = all_ok and bool(ok) and r.message.startswith("no figure")

# 6. the new fields: function graph, vectors, triangle
for ex in ("14_fuggveny_parabola", "13_vektorok", "12_haromszog_magassag_beirt_kor", "20_emblema_szakaszos_fuggveny",
           "21_parameteres_harmadfoku", "22_skalaris_szorzat", "28_graf_pingpong_fokszamok"):
    _, r, ok = run(f"new field: {ex}", [json.dumps(spec(ex), ensure_ascii=False)], True, 1)
    all_ok = all_ok and bool(ok)

# 8. temporary API trouble: two 503s, then success; a permanent error does not crash the batch
class Busy(Exception):
    code = 503


class BadKey(Exception):
    code = 401


class Flaky(FakeClient):
    def __init__(self, replies, failures):
        super().__init__(replies)
        self.failures = list(failures)

    def create(self, **kw):
        if self.failures:
            raise self.failures.pop(0)
        return super().create(**kw)


cfg = dict(claude_config(), api_retry_waits_s=[0, 0, 0])
shutil.rmtree("/tmp/pipeline_test", ignore_errors=True)
logs = []
r = illustrate_task("dummy", "/tmp/pipeline_test", name="busy", client=Flaky([json.dumps(spec("04_thales"))], [Busy(), Busy()]),
                    config=cfg, log=logs.append)
ok = r.ok and sum("temporarily unavailable" in m for m in logs) == 2
print(f"{'PASS' if ok else 'FAIL'}  503 twice, then success: ok={r.ok}, waits logged={sum('temporarily unavailable' in m for m in logs)}")
all_ok = all_ok and bool(ok)
r = illustrate_task("dummy", "/tmp/pipeline_test", name="down", client=Flaky([], [Busy()] * 100),
                    config=dict(cfg, chain_pause_s=0), log=lambda m: None)
ok = not r.ok and "stayed unavailable" in r.message
print(f"{'PASS' if ok else 'FAIL'}  service stays down: {r.message[:70]}")
all_ok = all_ok and bool(ok)
cfg2 = dict(cfg, fallback_models=["claude-backup"])
r = illustrate_task("dummy", "/tmp/pipeline_test", name="fb", client=Flaky([json.dumps(spec("04_thales"))], [Busy()] * 4),
                    config=cfg2, log=lambda m: None)
ok = r.ok and r.attempts[0]["model"] == "claude-backup"
print(f"{'PASS' if ok else 'FAIL'}  fallback model used: ok={r.ok}, model={r.attempts[0]['model'] if r.attempts else None}")
all_ok = all_ok and bool(ok)
r = illustrate_task("dummy", "/tmp/pipeline_test", name="key", client=Flaky([], [BadKey()]), config=cfg, log=lambda m: None)
ok = not r.ok and "401" in r.message
print(f"{'PASS' if ok else 'FAIL'}  wrong key reported, no waiting: {r.message[:60]}")
all_ok = all_ok and bool(ok)

# 9. the model chain: the first model busy -> the second answers; the retry stays on the second
class ByModel(FakeClient):
    def __init__(self, replies, busy):
        super().__init__(replies)
        self.busy, self.models_called = set(busy), []

    def create(self, **kw):
        self.models_called.append(kw["model"])
        if kw["model"] in self.busy:
            raise Busy()
        return super().create(**kw)


chain_cfg = dict(claude_config(), api_retry_waits_s=[0], chain_pause_s=0, chain_rounds=2,
                 model="model-a", fallback_models=["model-b", "model-c"],
                 prices_by_model={m: {"input": 2.0, "output": 10.0, "cache_write_5m": 2.5, "cache_read": 0.2}
                                  for m in ("model-a", "model-b", "model-c")})
shutil.rmtree("/tmp/pipeline_test", ignore_errors=True)
cli = ByModel([json.dumps(bad, ensure_ascii=False), json.dumps(spec("10_koord_hurtrapez"), ensure_ascii=False)],
              busy={"model-a"})
r = illustrate_task("dummy", "/tmp/pipeline_test", name="chain", client=cli, config=chain_cfg, log=lambda m: None)
used = [a["model"] for a in r.attempts]
ok = r.ok and used == ["model-b", "model-b"]
print(f"{'PASS' if ok else 'FAIL'}  model chain: attempts on {used}, calls {cli.models_called}, cost ${r.cost_usd}")
all_ok = all_ok and bool(ok)

# 11. a teacher's solution: passed to the model with the instruction; a spec with remarks is accepted
teach = spec("32_hurnegyszog_tanari_megoldassal")
teach.pop("teacher_solution")
teach["remarks"] = "A megadott megoldásban t₂ értéke elírás; a helyes érték kb. 66,60."
shutil.rmtree("/tmp/pipeline_test", ignore_errors=True)
client = FakeClient([json.dumps(teach, ensure_ascii=False)])
r = illustrate_task("task text", "/tmp/pipeline_test", name="t", client=client, config=claude_config(),
                    log=lambda m: None, solution_text="e² = 20² + 18² − ... t ≈ 235,75")
sent = client.calls[0]["messages"][0]["content"]
ok = bool(r.ok and "<teacher_solution>" in sent and "notation and method" in sent and r.spec.get("remarks"))
print(f"{'PASS' if ok else 'FAIL'}  teacher's solution sent to the model, remarks accepted: ok={r.ok}")
all_ok = all_ok and bool(ok)
client = FakeClient([json.dumps(spec("04_thales"), ensure_ascii=False)])
illustrate_task("task text", "/tmp/pipeline_test", name="t", client=client, config=claude_config(), log=lambda m: None)
ok = "<teacher_solution>" not in client.calls[0]["messages"][0]["content"]
print(f"{'PASS' if ok else 'FAIL'}  without a solution nothing changes")
all_ok = all_ok and bool(ok)
from pipeline_core import build_system_prompt  # noqa: E402
sp = build_system_prompt(load_config())
ok = "Teacher's solution: Az ABC háromszögben koszinusztétellel" in sp and '"teacher_solution"' not in sp
print(f"{'PASS' if ok else 'FAIL'}  the example shows the teacher's solution as input, not inside the spec")
all_ok = all_ok and bool(ok)

# 12. notation rules: the spec from the real run that broke them is sent back with all six problems
with open("tests/specs/hajotores_eredeti.json", encoding="utf-8") as f:
    orig = json.load(f)
shutil.rmtree("/tmp/pipeline_test", ignore_errors=True)
client = FakeClient([json.dumps(orig, ensure_ascii=False), json.dumps(spec("33_hajotores_jeladas"), ensure_ascii=False)])
r = illustrate_task("task", "/tmp/pipeline_test", name="t", client=client, config=claude_config(), log=lambda m: None)
fb = client.calls[1]["messages"][-1]["content"]
ok = (r.ok and len(r.attempts) == 2 and "word 'eszakkelet'" in fb and "single letter" in fb
      and fb.count("appear both in its label and on the axes") == 2 and fb.count("lies on an axis") == 2)
print(f"{'PASS' if ok else 'FAIL'}  notation rules enforced (words, point names, coordinates twice, axis segments)")
all_ok = all_ok and bool(ok)

# 13. instructions inside the task text reach the model separately
client = FakeClient([json.dumps(spec("04_thales"), ensure_ascii=False)])
illustrate_task("AB átmérő ...\nUtasítás: ne használj kitöltést", "/tmp/pipeline_test", name="t", client=client,
                config=claude_config(), log=lambda m: None)
sent = client.calls[0]["messages"][0]["content"]
ok = "<instructions>\n- ne használj kitöltést" in sent and "Utasítás" not in sent.split("<instructions>")[0]
print(f"{'PASS' if ok else 'FAIL'}  instruction lines passed separately from the task")
all_ok = all_ok and bool(ok)

# 14. modifications: small prompt, low effort, edits applied, checked and rendered
from pipeline_core import edit_figure, apply_edits, with_ids  # noqa: E402
base = spec("31_routh_haromszog")
edits = {"edits": [{"op": "set", "target": "XYZ", "field": "fill", "value": False},
                   {"op": "set", "target": "BP", "field": "role", "value": "highlight_blue"},
                   {"op": "set", "target": "XYZ", "field": "label", "value": None}]}
shutil.rmtree("/tmp/edit_test", ignore_errors=True)
client = FakeClient([json.dumps(edits)])
r = illustrate_task  # keep name
res = edit_figure(base, "ne legyen kitöltés, a BP szakasz legyen kék, a T felirat tűnjön el", "/tmp/edit_test",
                  name="abra", client=client, config=claude_config(), log=lambda m: None)
sysprompt = client.calls[0]["system"][0]["text"]
ok = (res.ok and res.spec["objects"][-1].get("fill") is False and "label" not in res.spec["objects"][-1]
      and "You modify an existing" in sysprompt and "Approved examples" not in sysprompt
      and client.calls[0]["output_config"]["effort"] == "low" and os.path.exists("/tmp/edit_test/abra.png"))
print(f"{'PASS' if ok else 'FAIL'}  modification applied with the small prompt at low effort "
      f"(prompt {len(sysprompt)} chars)")
all_ok = all_ok and bool(ok)

# 15. a broken edit (unknown id) is reported back; the corrected edit is accepted
client = FakeClient(['{"edits": [{"op": "set", "target": "NOPE", "field": "role", "value": "highlight"}]}',
                     json.dumps(edits)])
res = edit_figure(base, "x", "/tmp/edit_test", name="abra", client=client, config=claude_config(), log=lambda m: None)
fb = client.calls[1]["messages"][-1]["content"]
ok = res.ok and len(res.attempts) == 2 and "no object with id 'NOPE'" in fb and "original spec" in fb
print(f"{'PASS' if ok else 'FAIL'}  broken edit reported back and corrected")
all_ok = all_ok and bool(ok)

# 16. refusal keeps the figure; an edit breaking a notation rule is rejected
client = FakeClient(['{"unsupported": "Ezt az ábraformátum nem tudja."}'])
res = edit_figure(base, "legyen 3D", "/tmp/edit_test", name="abra", client=client, config=claude_config(), log=lambda m: None)
ok = not res.ok and "nem tudja" in res.message
word = {"edits": [{"op": "set", "target": "AP", "field": "label", "value": "magasság"}]}
client = FakeClient([json.dumps(word), json.dumps(word)])
res2 = edit_figure(base, "x", "/tmp/edit_test", name="abra", client=client, config=claude_config(), log=lambda m: None)
ok = ok and not res2.ok and "contains the word" in client.calls[1]["messages"][-1]["content"]
print(f"{'PASS' if ok else 'FAIL'}  refusal keeps the figure; a word label is rejected")
all_ok = all_ok and bool(ok)

# 17. set theory: expressions, counts, and a wrong count caught by the checks
import venn  # noqa: E402
sp = spec("35_halmaz_harom_sport")
v = sp["objects"][0]
ok = (venn.regions_of("(F∪K∪U)'", v) == [""] and venn.set_count(v, "F∩K") == 8
      and sorted(venn.regions_of("F\\(K∪U)", v)) == ["F"] and venn.set_count(v, "H") == 50)
wrong = json.loads(json.dumps(sp))
wrong["objects"][0]["regions"]["FK"] = "4"          # the task says |F∩K| = 8, so FK only must be 3
client = FakeClient([json.dumps(wrong, ensure_ascii=False), json.dumps(sp, ensure_ascii=False)])
r = illustrate_task("task", "/tmp/pipeline_test", name="t", client=client, config=claude_config(), log=lambda m: None)
ok = ok and r.ok and len(r.attempts) == 2 and "set_count" in client.calls[1]["messages"][-1]["content"]
print(f"{'PASS' if ok else 'FAIL'}  set theory: expressions, counts, wrong region count caught and fixed")
all_ok = all_ok and bool(ok)

# 18. 3D: own prompt and format check; projection overlap sent back; answers checked in space
def spec3d(name):
    with open(os.path.join(ROOT, "examples3d", name + ".json"), encoding="utf-8") as f:
        return json.load(f)
cube = spec3d("01_kocka_testatlo")
ag = json.loads(json.dumps(cube))
ag["objects"][2] = {"id": "AG", "type": "segment3d", "from": "A", "to": "G", "role": "highlight"}
shutil.rmtree("/tmp/pipeline_test", ignore_errors=True)
client = FakeClient([json.dumps(ag, ensure_ascii=False), json.dumps(cube, ensure_ascii=False)])
r = illustrate_task("kocka", "/tmp/pipeline_test", name="k", client=client, config=claude_config(),
                    log=lambda m: None, mode="3d")
sp = client.calls[0]["system"][0]["text"]
ok = (r.ok and len(r.attempts) == 2 and "frontális axonometria" in sp and "Approved examples" in sp
      and "passes through D, F" in client.calls[1]["messages"][-1]["content"])
wrong = json.loads(json.dumps(spec3d("02_gula_oldalel")))
wrong["checks"][2]["value"] = 9.0                    # a wrong side edge must fail in space
client = FakeClient([json.dumps(wrong, ensure_ascii=False), json.dumps(spec3d("02_gula_oldalel"), ensure_ascii=False)])
r2 = illustrate_task("gúla", "/tmp/pipeline_test", name="g", client=client, config=claude_config(),
                     log=lambda m: None, mode="3d")
ok = ok and r2.ok and len(r2.attempts) == 2 and "check failed" in client.calls[1]["messages"][-1]["content"]
client = FakeClient([json.dumps(spec("04_thales"), ensure_ascii=False)] * 3)
r3 = illustrate_task("x", "/tmp/pipeline_test", name="x", client=client, config=claude_config(),
                     log=lambda m: None, mode="3d")
ok = ok and not r3.ok and "dimension" in client.calls[1]["messages"][-1]["content"]
print(f"{'PASS' if ok else 'FAIL'}  3D: own prompt, overlap reported, wrong answer caught, 2D spec rejected in 3D mode")
all_ok = all_ok and bool(ok)

# 19. tabs: smaller prompts, the tab named in the prompt, a task in the wrong tab, the 1-hour cache
from pipeline_core import build_system_prompt  # noqa: E402
cfg = claude_config()
sizes = {m: len(build_system_prompt(cfg, m)) for m in ("2d", "geometry", "functions", "sets", "graphs")}
fn = build_system_prompt(cfg, "functions")
ok = (all(sizes[m] < sizes["2d"] for m in ("geometry", "functions", "sets", "graphs"))
      and "'Függvények' tab" in fn and "## Function graphs" in fn and "## Set theory" not in fn
      and "\"type\": \"venn\"" not in fn)
client = FakeClient(['{"wrong_field": "functions"}'])
r = illustrate_task("Ábrázolja az f(x) = x² függvényt", "/tmp/pipeline_test", name="w", client=client,
                    config=cfg, log=lambda m: None, mode="sets")
ok = ok and not r.ok and r.wrong_field == "functions" and len(r.attempts) == 1 and "Függvények" in r.message
from pipeline_core import attempt_cost  # noqa: E402
usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1_000_000, "cache_read_input_tokens": 0}
for ttl, expected_cache, write_price in (("5m", {"type": "ephemeral"}, 2.5), ("1h", {"type": "ephemeral", "ttl": "1h"}, 4.0)):
    c = dict(cfg, cache_ttl=ttl)
    client = FakeClient([json.dumps(spec("34_halmaz_nyelvek"), ensure_ascii=False)])
    r = illustrate_task("halmaz", "/tmp/pipeline_test", name="s", client=client, config=c, log=lambda m: None, mode="sets")
    ok = ok and r.ok and client.calls[0]["system"][0]["cache_control"] == expected_cache \
        and abs(attempt_cost(usage, c["model"], c) - write_price) < 1e-9
print(f"{'PASS' if ok else 'FAIL'}  tabs: prompts {sizes}; wrong tab reported; 5-minute and 1-hour cache sent and priced correctly")
all_ok = all_ok and bool(ok)

# 20. 3D round solids and sections: exact values, views, a wrong answer caught, 3D modifications
import solid  # noqa: E402
from engine import load_style  # noqa: E402
st3 = load_style()["checks"]
res_cone, _ = solid.solve3d(spec3d("05_kup_alkoto"), st3)
view_round = solid.VIEW.kind
res_sec, _ = solid.solve3d(spec3d("07_kocka_metszet"), st3)
view_poly = solid.VIEW.kind
mixed = {"dimension": 3, "task": "t", "solution": "teszt ábra a vegyes nézethez", "color_plan": "t", "constraints": [],
         "objects": [{"id": "K", "type": "cube", "a": 4},
                     {"id": "C", "type": "cone", "r": 2, "height": 4, "center": [2, 2]}],
         "checks": [{"type": "volume", "solid": "C", "value": 16.7552}]}
res_mix, _ = solid.solve3d(mixed, st3)
ok = (res_cone["ok"] and res_sec["ok"] and res_mix["ok"] and view_round == "round" and view_poly == "oblique"
      and solid.VIEW.kind == "oblique")
bad = spec3d("06_gomb")
bad["checks"][2]["value"] = 500.0                   # a wrong volume must fail
res_bad, _ = solid.solve3d(bad, st3)
ok = ok and not res_bad["ok"]
edits = {"edits": [{"op": "set", "target": "OC", "field": "role", "value": "highlight_blue"},
                   {"op": "set", "target": "angle_P", "field": "role", "value": "highlight"}]}
client = FakeClient([json.dumps(edits)])
shutil.rmtree("/tmp/edit_test", ignore_errors=True)
r = edit_figure(spec3d("05_kup_alkoto"), "a magasság legyen kék, az α piros", "/tmp/edit_test", name="abra",
                client=client, config=claude_config(), log=lambda m: None, field="3d")
sp = client.calls[0]["system"][0]["text"]
ok = ok and r.ok and "Round solids" in sp and "Function graphs" not in sp
print(f"{'PASS' if ok else 'FAIL'}  3D round solids and sections: values, views (round / oblique / mixed), "
      f"wrong volume caught, 3D modification")
all_ok = all_ok and bool(ok)

# 21. spheres with polyhedra: textbook circle by default, the exact view when the sphere meets the polyhedron
def sphere_case(extra):
    sp = {"dimension": 3, "task": "t", "solution": "teszt a gömb szabályához", "color_plan": "t", "constraints": [],
          "objects": [{"id": "K", "type": "cube", "a": 4},
                      {"id": "G", "type": "sphere", "r": 2, "center": [2, 2, 2], "center_name": "O"}] + extra,
          "checks": [{"type": "volume", "solid": "G", "value": 33.5103}]}
    sc = solid.build_scene3d(sp)
    return solid.VIEW.kind, sorted(sc.textbook_spheres), solid.solve3d(sp, st3)[0]["ok"]
radius = [{"id": "P", "type": "point_on_circle3d", "solid": "G", "circle": "equator", "angle_deg": -30, "label": None},
          {"id": "OP", "type": "segment3d", "from": "O", "to": "P", "label": "r"}]
touch = [{"id": "T", "type": "point3d", "at": [2, 2, 4]}, {"id": "TF", "type": "segment3d", "from": "T", "to": "F"}]
a, b = sphere_case(radius), sphere_case(touch)
ok = a == ("oblique", ["G"], True) and b == ("ortho", [], True)
print(f"{'PASS' if ok else 'FAIL'}  spheres with a cube: radius only -> textbook {a[:2]}, point of tangency -> exact view {b[:2]}")
all_ok = all_ok and bool(ok)

# 22. planes: drawn, usable by name in feet and checks; a wrong distance is caught
sp = spec3d("08_vetulet_terulete")
res, scene = solid.solve3d(sp, st3)
bad = json.loads(json.dumps(sp))
bad["checks"][2]["value"] = 8                       # C is 7 m from S, not 8
res_bad, _ = solid.solve3d(bad, st3)
ok = res["ok"] and not res_bad["ok"] and any(len(p.get("pts", [])) == 5 for p in scene.paths)
print(f"{'PASS' if ok else 'FAIL'}  planes: projection onto S, distance from S checked, plane drawn")
all_ok = all_ok and bool(ok)

# 23. the fly's path: its perimeter checked; a plane not perpendicular to the diagonal is caught
sp = spec3d("12_legy_utja")
res, _ = solid.solve3d(sp, st3)
bad = json.loads(json.dumps(sp))
bad["objects"][2]["t"] = 0.6                        # the earlier mistake: the third point off its place
res_bad, _ = solid.solve3d(bad, st3)
ok = res["ok"] and not res_bad["ok"]
print(f"{'PASS' if ok else 'FAIL'}  perimeter of a path on the faces; a tilted cutting plane is caught")
all_ok = all_ok and bool(ok)

# 24. circles in space: hidden parts found exactly (on a sphere by its surface, under a pyramid by the solid)
sp = spec3d("17_gomb_kormetszet")
sc = solid.build_scene3d(sp)
c, r, _ = sc.circles3d["k"]
front = solid.circle_point(c, r, -math.pi / 2)        # towards the viewer: seen
back = solid.circle_point(c, r, math.pi / 2)          # behind the sphere's top: hidden
sp2 = spec3d("18_gula_beirt_korulirt_kup")
sc2 = solid.build_scene3d(sp2)
inside = np.array([6.0, 6.0, 0.0])                    # the incircle's centre, under the pyramid: hidden
outside = np.array([20.0, -2.0, 0.0])                 # in front of the base, outside it: seen
ok = (not solid.point_hidden(sc, front, "G") and solid.point_hidden(sc, back, "G")
      and solid.point_hidden(sc2, inside) and not solid.point_hidden(sc2, outside))
print(f"{'PASS' if ok else 'FAIL'}  circles in space: visibility on a sphere and under a pyramid")
all_ok = all_ok and bool(ok)

# 25. a program error (a bug, not the model's mistake) stops the run at once: no wasted retries
import solid as _solid  # noqa: E402
_orig = _solid.to_scene2d
def _boom(sc):
    raise ValueError("Both input arrays must be (arrays of) 3-dimensional vectors")
_solid.to_scene2d = _boom
try:
    client = FakeClient([json.dumps(spec3d("05_kup_alkoto"), ensure_ascii=False)] * 3)
    r = illustrate_task("kúp", "/tmp/pipeline_test", name="b", client=client, config=claude_config(),
                        log=lambda m: None, mode="3d")
finally:
    _solid.to_scene2d = _orig
ok = (not r.ok and len(r.attempts) == 1 and len(client.calls) == 1 and r.message.startswith("program error")
      and "solve3d" in r.attempts[0].get("internal_error", ""))
print(f"{'PASS' if ok else 'FAIL'}  a program error stops after one attempt and is reported as such")
all_ok = all_ok and bool(ok)

# 26. persistent storage on Supabase (a local stand-in server): upload, list, restore after a restart
sys.path.insert(0, HERE)
import fake_supabase  # noqa: E402
import store  # noqa: E402
srv = fake_supabase.start(8791)
try:
    shutil.rmtree(store.RESULTS, ignore_errors=True)
    folder = "20261004-120000-abcd"
    client = FakeClient([json.dumps(spec3d("05_kup_alkoto"), ensure_ascii=False)])
    out = os.path.join(store.RESULTS, folder)
    os.makedirs(out)
    for fn, txt in (("task.txt", "kúp"), ("mode.txt", "3d"), ("user.txt", "Kovács Anna")):
        open(os.path.join(out, fn), "w", encoding="utf-8").write(txt + "\n")
    r = illustrate_task("kúp", out, name="abra", client=client, config=claude_config(), log=lambda m: None, mode="3d")
    st_ = store.SupabaseStore("http://127.0.0.1:8791", fake_supabase.KEY)
    st_.save(folder)
    shutil.rmtree(store.RESULTS)                              # the hosted app restarts: local copies gone
    rows = st_.list(user="Kovács Anna")
    st_.ensure_local(folder)
    fake_supabase.ROWS[folder]["user_name"] = "b-ujgazda"         # reassigned in Supabase (SQL update)
    st_.save(folder)                                               # a later modification saves it again
    kept_owner = fake_supabase.ROWS[folder]["user_name"] == "b-ujgazda"
    new_key_rows = store.SupabaseStore("http://127.0.0.1:8791", fake_supabase.NEW_KEY).list()   # sb_secret_ key
    bad = store.SupabaseStore("http://127.0.0.1:8791", "wrong-key")
    try:
        bad.list(); refused = False
    except store.StoreUnavailable:
        refused = True
    ok = (r.ok and len(rows) == 1 and rows[0]["ok"] and rows[0]["mode"] == "3d"
          and os.path.exists(os.path.join(store.RESULTS, folder, "abra.png")) and refused and len(new_key_rows) == 1 and kept_owner)
finally:
    srv.shutdown(); srv.server_close()
    shutil.rmtree(store.RESULTS, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  persistent storage: upload, list, restore after restart; new and legacy keys; owner kept on re-save; wrong key refused")
all_ok = all_ok and bool(ok)

# 27. scores and benchmark tags reach the index; a table created before those columns keeps working
srv = fake_supabase.start(8792)
fake_supabase.ROWS.clear(); fake_supabase.FILES.clear()      # start from an empty stand-in
try:
    shutil.rmtree(store.RESULTS, ignore_errors=True)
    folder = "bench-teszt-04_thales"
    out = os.path.join(store.RESULTS, folder)
    client = FakeClient([json.dumps(spec("04_thales"), ensure_ascii=False)])
    os.makedirs(out)
    open(os.path.join(out, "task.txt"), "w", encoding="utf-8").write("Thalész\n")
    json.dump({"run": "teszt", "task": "04_thales"}, open(os.path.join(out, "bench.json"), "w"))
    illustrate_task("Thalész", out, name="abra", client=client, config=claude_config(), log=lambda m: None)
    json.dump({"criteria": {"complete": 2}, "total": 7, "max": 10}, open(os.path.join(out, "score.json"), "w"))
    s_ = store.SupabaseStore("http://127.0.0.1:8792", fake_supabase.KEY)
    s_.save(folder)
    row = s_.list()[0]
    ok = row["score_total"] == 7 and row["bench_run"] == "teszt" and row["bench_task"] == "04_thales"
    fake_supabase.OLD_TABLE["on"] = True                  # an older table: no score / benchmark columns
    s_old = store.SupabaseStore("http://127.0.0.1:8792", fake_supabase.KEY)
    s_old.save(folder)
    rows_old = s_old.list()
    ok = ok and s_old.old_table and len(rows_old) == 1 and "score" not in rows_old[0]
finally:
    fake_supabase.OLD_TABLE["on"] = False
    srv.shutdown(); srv.server_close()
    shutil.rmtree(store.RESULTS, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  scores and benchmark runs in the index; older tables keep working")
all_ok = all_ok and bool(ok)

# 28. rows saved before the score / benchmark columns existed are repaired from the figures' files
srv = fake_supabase.start(8795)
fake_supabase.ROWS.clear(); fake_supabase.FILES.clear()
try:
    shutil.rmtree(store.RESULTS, ignore_errors=True)
    folder = "bench-futtatas-04_thales"
    out = os.path.join(store.RESULTS, folder)
    client = FakeClient([json.dumps(spec("04_thales"), ensure_ascii=False)])
    os.makedirs(out)
    open(os.path.join(out, "task.txt"), "w", encoding="utf-8").write("Thalész\n")
    json.dump({"run": "futtatás", "task": "04_thales"}, open(os.path.join(out, "bench.json"), "w"), ensure_ascii=False)
    illustrate_task("Thalész", out, name="abra", client=client, config=claude_config(), log=lambda m: None)
    json.dump({"criteria": {"colors": 0}, "total": 6, "max": 10}, open(os.path.join(out, "score.json"), "w"))
    fake_supabase.OLD_TABLE["on"] = True                       # 1. saved while the columns did not exist
    s_ = store.SupabaseStore("http://127.0.0.1:8795", fake_supabase.KEY)
    s_.save(folder)
    fake_supabase.OLD_TABLE["on"] = False                      # 2. the columns are added: the row is still empty
    before = s_.list()[0]
    fixed = store.repair_rows(s_, s_.list())                    # 3. repaired from bench.json and score.json
    after = s_.list()[0]
    s_.save(folder)                                             # a later save stores the full row again
    ok = (before.get("bench_run") is None and before.get("score_total") is None and fixed == 1
          and after["bench_run"] == "futtatás" and after["score_total"] == 6 and not s_.old_table)
finally:
    fake_supabase.OLD_TABLE["on"] = False
    srv.shutdown(); srv.server_close()
    shutil.rmtree(store.RESULTS, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  rows saved before the new columns are repaired from the files")
all_ok = all_ok and bool(ok)

# 29. storage: failed attempts' images stay out of the store; the 90% guard keeps benchmark figures
srv = fake_supabase.start(8812)
fake_supabase.ROWS.clear(); fake_supabase.FILES.clear()
try:
    s_ = store.SupabaseStore("http://127.0.0.1:8812", fake_supabase.KEY)
    ok = (not store.uploaded("attempts/abra.attempt2.png") and store.uploaded("attempts/abra.attempt2.response.txt")
          and store.uploaded("versions/v1/abra.png"))
    rows = [{"folder": f"f{d}", "created_at": f"2026-09-0{d}", "bytes": 100} for d in range(1, 8)]
    rows[0]["bench_run"] = "b"
    for r in rows:
        fake_supabase.ROWS[r["folder"]] = dict(r, user_name="x")
        fake_supabase.FILES[r["folder"] + "/abra.png"] = b"x" * 100
    gone = store.cleanup(s_, rows, quota=760, at=0.9, to=0.8, keep={"f7"})
    ok = ok and gone == ["f2"] and "f1" in fake_supabase.ROWS and "f2/abra.png" not in fake_supabase.FILES
finally:
    srv.shutdown(); srv.server_close()
print(f"{'PASS' if ok else 'FAIL'}  storage: attempt images not stored; the 90% guard deletes the oldest, keeps benchmarks")
all_ok = all_ok and bool(ok)

print("\nALL PASSED" if all_ok else "\nSOME TESTS FAILED")
sys.exit(0 if all_ok else 1)
