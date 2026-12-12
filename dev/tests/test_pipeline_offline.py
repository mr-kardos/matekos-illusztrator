"""Offline test of the LLM pipeline: a fake client replays scripted responses, so the retry loop,
parsing, validation, feedback and file output are tested without an API key.

    python dev/tests/test_pipeline_offline.py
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
ENGINE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "engine")
ROOT = os.path.join(ENGINE, "mi_engine", "core")         # the figure engine: modules, examples, config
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
with open(os.path.join(HERE, "specs", "hajotores_eredeti.json"), encoding="utf-8") as f:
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

# 26. the desktop app's figure library: a figure made, listed, edited by hand (a new version), modified by
#     the model (refused: the stand-in returns no edits for a real change), an earlier version restored,
#     the history for the assistant panel, a bug report zip, deleted; all in a scratch home folder
import tempfile  # noqa: E402
import zipfile  # noqa: E402
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
os.environ["MATH_ILLUSTRATOR_FAKE_SPEC"] = os.path.join(ROOT, "examples", "04_thales.json")
sys.path.insert(0, ENGINE)
from mi_engine import library as lib  # noqa: E402
try:
    folder, r = lib.make_figure("Thalész-kör: mekkora az ACB szög?", "", "geometry", "white", "color", log=lambda m: None)
    rows = lib.list_rows()
    t1 = lib.thread(folder)
    tables = lib.editor_tables(folder)
    line = next(tb for tb in tables["tables"] if tb["kind"] == "vonal")["rows"][0]
    lib.apply_manual(folder, "transparent", {line["_k"]: {"Szín": "kék"}})
    t2 = lib.thread(folder)
    lib.run_edit(folder, "az AB szakasz legyen kék", log=lambda m: None)      # the stand-in: {"edits": []}
    lib.restore_version(folder, 1)
    t3 = lib.thread(folder)
    try:
        lib.restore_version(folder, len(t3["versions"])); current_refused = False
    except lib.UserError:
        current_refused = True
    ideas = lib.ideas()
    zpath = os.path.join(_home, "hiba.zip")
    lib.bug_report(folder, zpath)
    names = zipfile.ZipFile(zpath).namelist()
    try:
        lib.thread("../kilepes"); escaped = True
    except lib.UserError:
        escaped = False
    lib.delete_figure(folder)
    kinds = [e["kind"] for e in t3["events"]]
    ok = (r.ok and len(rows) == 1 and rows[0]["ok"] and len(t1["versions"]) == 1 and t1["events"] == []
          and len(t2["versions"]) == 2 and t2["versions"][1]["kind"] == "manual" and "kék" in t2["versions"][1]["request"]
          and t2["background"] == "transparent" and kinds[0] == "manual" and kinds[-1] == "restore"
          and "edit" in kinds and t3["versions"][-1]["kind"] == "restore" and current_refused
          and all(ideas[f] for f in ("geometry", "3d", "functions", "sets", "graphs", "numberline"))
          and any(n.endswith("abra.spec.json") for n in names) and not escaped and lib.list_rows() == [])
finally:
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  figure library: make, list, manual edit, modification, restore, history, ideas, bug report, delete")
all_ok = all_ok and bool(ok)

# 27. the bridge: JSON lines in, replies with the same id out; a model job reports progress
import subprocess  # noqa: E402
_home = tempfile.mkdtemp(prefix="mi_home_")
env = dict(os.environ, APP_ENGINE_HOME=_home, PYTHONUTF8="1", PYTHONPATH=ENGINE)
cmds = [{"id": 1, "cmd": "info"}, {"id": 2, "cmd": "generate", "task": "Thalész", "mode": "geometry"},
        {"id": 3, "cmd": "nincs-ilyen"}]
try:
    p = subprocess.Popen([sys.executable, "-m", "mi_engine.bridge"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, env=env, cwd=ENGINE, text=True, encoding="utf-8")
    p.stdin.write("\n".join(json.dumps(c) for c in cmds) + "\n")
    p.stdin.flush()
    events = []
    while len([e for e in events if e.get("type") == "reply"]) < 3:
        line = p.stdout.readline()
        if not line:
            break
        events.append(json.loads(line))
    p.stdin.close()
    p.wait(timeout=20)
    replies = {e["id"]: e for e in events if e.get("type") == "reply"}
    ok = (events[0]["type"] == "ready" and replies[1]["ok"] and replies[1]["data"]["fields"][0]["key"] == "geometry"
          and replies[2]["ok"] and replies[2]["data"]["ok"] and not replies[3]["ok"] and replies[3]["user"]
          and any(e.get("type") == "progress" and e.get("id") == 2 for e in events)
          and any(e.get("type") == "busy" for e in events))
finally:
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  bridge: replies by id, progress of a model job, unknown command refused")
all_ok = all_ok and bool(ok)

# 28. the proxy's prompt list: every prompt the pipeline sends is among the generated ones
import hashlib  # noqa: E402
import prompt_text  # noqa: E402
import fields as _fields_mod  # noqa: E402
from pipeline_core import build_edit_prompt, build_system_prompt  # noqa: E402
cfg = load_config()
listed = {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in prompt_text.all_prompts(cfg).values()}
sent = {hashlib.sha256(build_system_prompt(cfg, m).encode("utf-8")).hexdigest() for m in list(_fields_mod.FIELDS) + ["2d"]}
sent |= {hashlib.sha256(build_edit_prompt(m).encode("utf-8")).hexdigest() for m in list(_fields_mod.FIELDS) + ["2d"]}
ok = sent <= listed and len(listed) == 2 * (len(_fields_mod.FIELDS) + 1)
print(f"{'PASS' if ok else 'FAIL'}  proxy prompt list covers every prompt the app sends ({len(listed)})")
all_ok = all_ok and bool(ok)

# 29. the editor on the figure: every visible element and label is on the click map with its table row;
#     labels are frozen where they are (the drawing then skips the label search), one can be dragged,
#     retyped with $…$ formulas, sent back to an automatic place; a broken formula is an error, not a crash;
#     the saved version keeps the places, and the model never sees them
import time  # noqa: E402
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    from mi_engine import library as lib2  # noqa: E402
    folder = "kezi"
    os.makedirs(os.path.join(lib2.results(), folder))
    shutil.copy(os.path.join(ROOT, "examples", "06_hurnegyszog.json"),
                os.path.join(lib2.results(), folder, "abra.spec.json"))
    ed = lib2.editor_tables(folder)
    hits = ed["canvas"]["hits"]
    by_key = {h["key"]: h for h in hits["labels"]}
    items = {h["key"] for h in hits["items"]}
    mapped = all(h["_k"] in ed["rows"] for h in hits["items"] + hits["labels"])
    svg_ids = all(f'id="{h["gid"]}_0"' in ed["canvas"]["svg"] for h in hits["labels"])
    bc = by_key["BC"]
    t0 = time.time()
    moved = lib2.draft(folder, "white", {bc["_k"]: {"Felirat": "Hossz: $3\\sqrt{2}$"}},
                       {"BC": [bc["at"][0] + 0.5, bc["at"][1]], "CD": None})
    fast = time.time() - t0 < 2.5
    nb = {h["key"]: h for h in moved["hits"]["labels"]}
    others_kept = all(abs(nb[k]["c"][0] - by_key[k]["c"][0]) < 0.05 for k in by_key if k not in ("BC", "CD"))
    shifted = abs(nb["BC"]["c"][0] - bc["c"][0] - 0.5 / hits["k"]) < 0.1 and not nb["CD"]["pinned"]
    broken = lib2.draft(folder, "white", {bc["_k"]: {"Felirat": "$\\frac{1}{$"}}, {})
    lib2.apply_manual(folder, "white", {bc["_k"]: {"Felirat": "Hossz: $3\\sqrt{2}$"}},
                      {"BC": [bc["at"][0] + 0.5, bc["at"][1]]})
    saved = lib2.read(folder, "abra.spec.json", as_json=True)
    keeps = abs(saved["layout"]["labels"]["BC"][0] - bc["at"][0] - 0.5) < 1e-9 and "\\sqrt" in json.dumps(saved)
    client = FakeClient([json.dumps({"edits": [{"op": "set", "target": "BD", "field": "role", "value": "highlight"}]})])
    shutil.rmtree("/tmp/edit_test", ignore_errors=True)
    plain = json.loads(json.dumps(saved))          # words in labels are the teacher's right, not the model's
    for o in plain["objects"]:
        if o.get("id") == "BC":
            o["label"] = "3"
    res = edit_figure(plain, "a BD legyen piros", "/tmp/edit_test", name="abra", client=client,
                      config=claude_config(), log=lambda m: None)
    unseen = res.ok and "layout" not in json.dumps(client.calls[0]["messages"]) and "layout" not in res.spec
    ok = ({"A", "B", "C", "D", "k", "BC", "ABCD", "angle_C"} <= items and {"A", "BC", "CD", "angle_C"} <= set(by_key)
          and mapped and svg_ids and fast and others_kept and shifted and "error" in broken and keeps and unseen
          and lib2.editor_tables(folder)["canvas"]["hits"]["labels"][0]["pinned"])
    if not ok:
        print(dict(mapped=mapped, svg_ids=svg_ids, fast=fast, others_kept=others_kept, shifted=shifted,
                   broken="error" in broken, keeps=keeps, unseen=unseen, items=sorted(items), labels=sorted(by_key)))
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  editor on the figure: click map, frozen labels, drag, $…$ text, automatic place, save")
all_ok = all_ok and bool(ok)

# 30. layers: by default fills lie under lines and points on top; the editor's order puts a fill in front
#     (it is then also the topmost thing to click), keeps a line's own parts in their order, and is saved
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    folder = "retegek"
    os.makedirs(os.path.join(lib2.results(), folder))
    shutil.copy(os.path.join(ROOT, "examples", "06_hurnegyszog.json"),
                os.path.join(lib2.results(), folder, "abra.spec.json"))
    ed = lib2.editor_tables(folder)
    order = ed["canvas"]["hits"]["order"]
    default_ok = order[0] == "ABCD" and order.index("BD") < order.index("B") and set(order) >= {"k", "BD", "A"}
    front = [k for k in order if k != "ABCD"] + ["ABCD"]
    dr = lib2.draft(folder, "white", {}, {}, front)
    moved = dr["hits"]["order"][-1] == "ABCD" and dr["hits"]["items"][-1]["key"] == "ABCD" \
        and dr["hits"]["layers"]["ABCD"] == ed["canvas"]["hits"]["layers"]["ABCD"]
    lib2.apply_manual(folder, "white", {}, {}, front)
    saved = lib2.read(folder, "abra.spec.json", as_json=True)
    log_ = lib2.read(folder, "edits.json", as_json=True)
    ok = default_ok and moved and saved["layout"]["order"][-1] == "ABCD" and "rétegsorrend" in log_[-1]["request"] \
        and lib2.editor_tables(folder)["canvas"]["hits"]["order"][-1] == "ABCD"
    if not ok:
        print(dict(default_ok=default_ok, moved=moved, order=order))
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  layers: default order, a fill brought to the front (drawn and clicked on top), saved")
all_ok = all_ok and bool(ok)

# 31. the editor on every kind of figure: a function figure's axis marks and domain lines, a number line's
#     intervals, a Venn diagram's sets, universe and shading, a cube's vertices and edges are all on the
#     click map under their table rows; their labels can be dragged (a cube's edge label here)
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    reach = {}
    for name in ("examples/26_minimum_nyilt_intervallum.json", "examples/41_szamegyenes_unio.json",
                 "examples/35_halmaz_harom_sport.json", "examples3d/01_kocka_testatlo.json"):
        folder = os.path.basename(name)[:-5]
        os.makedirs(os.path.join(lib2.results(), folder))
        shutil.copy(os.path.join(ROOT, name), os.path.join(lib2.results(), folder, "abra.spec.json"))
        ed = lib2.editor_tables(folder)
        hits = ed["canvas"]["hits"]
        on_map = {h["_k"] for h in hits["items"] + hits["labels"]}
        reach[folder] = [r["Elem"] for k, r in ed["rows"].items() if k not in on_map]
    cube = "01_kocka_testatlo"
    ed = lib2.editor_tables(cube)
    edge = next(h for h in ed["canvas"]["hits"]["labels"] if ":edge:" in h["key"])
    dr = lib2.draft(cube, "white", {}, {edge["key"]: [edge["at"][0] + 0.4, edge["at"][1]]})
    new = next(h for h in dr["hits"]["labels"] if h["key"] == edge["key"])
    dragged = abs(new["c"][0] - edge["c"][0] - 0.4 / ed["canvas"]["hits"]["k"]) < 0.1 and new["_k"] == edge["_k"]
    ok = not any(reach.values()) and dragged
    if not ok:
        print(dict(unreachable=reach, dragged=dragged))
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  editor on functions, number lines, Venn diagrams and solids: every row reachable, 3D label dragged")
all_ok = all_ok and bool(ok)

# 32. Új felirat: a free text is drawn where it was put (words as text, a $…$ formula in it), can be moved,
#     is saved and named in the history; a model modification keeps it (the label places go)
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
edit_file = os.path.join(_home, "edit.json")
try:
    folder = "szoveg"
    os.makedirs(os.path.join(lib2.results(), folder))
    shutil.copy(os.path.join(ROOT, "examples", "06_hurnegyszog.json"),
                os.path.join(lib2.results(), folder, "abra.spec.json"))
    lib2.editor_tables(folder)
    texts = [{"id": "t1", "text": "Thalész-kör: $AB$ átmérő", "at": [0, -2.5], "color": "blue"}]
    dr = lib2.draft(folder, "white", {}, {"text:t1": [0.5, -3]}, None, texts)
    drawn = next((h for h in dr["hits"]["labels"] if h["key"] == "text:t1"), None)
    placed = drawn is not None and drawn["at"] == [0.5, -3.0] and drawn["_k"] is None
    lib2.apply_manual(folder, "white", {}, {"text:t1": [0.5, -3]}, None, texts)
    saved = lib2.read(folder, "abra.spec.json", as_json=True)
    kept = saved["layout"]["texts"] == [dict(texts[0], at=[0.5, -3.0])] \
        and "új szöveg" in lib2.read(folder, "edits.json", as_json=True)[-1]["request"]
    with open(edit_file, "w", encoding="utf-8") as f:
        json.dump({"edits": [{"op": "set", "target": "BD", "field": "role", "value": "highlight"}]}, f)
    os.environ["MATH_ILLUSTRATOR_FAKE_SPEC"] = os.path.join(ROOT, "examples", "06_hurnegyszog.json")
    os.environ["MATH_ILLUSTRATOR_FAKE_EDIT"] = edit_file
    r = lib2.run_edit(folder, "a BD legyen piros", lambda m: None)
    after = lib2.read(folder, "abra.spec.json", as_json=True)
    survives = r["ok"] and after["layout"] == {"texts": saved["layout"]["texts"]} \
        and any(o.get("id") == "BD" and o.get("role") == "highlight" for o in after["objects"])
    ok = placed and kept and survives
    if not ok:
        print(dict(placed=placed, kept=kept, survives=survives, r=r))
finally:
    for v in ("APP_ENGINE_HOME", "MATH_ILLUSTRATOR_FAKE_SPEC", "MATH_ILLUSTRATOR_FAKE_EDIT"):
        os.environ.pop(v, None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  Új felirat: free text drawn, moved, saved, kept through a model modification")
all_ok = all_ok and bool(ok)

# 33. angle marks are their own kind (szög), restyled like lines; a label moved by hand is "egyéni" (custom) from
#     then on, the others "auto"; sending it back to auto makes it automatic again
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    folder = "szogek"
    os.makedirs(os.path.join(lib2.results(), folder))
    shutil.copy(os.path.join(ROOT, "examples", "06_hurnegyszog.json"),
                os.path.join(lib2.results(), folder, "abra.spec.json"))
    ed = lib2.editor_tables(folder)
    angles = [r for r in ed["rows"].values() if r["Elem"].startswith("∠")]
    kinds = {r["Típus"] for r in angles}
    bc = next(h for h in ed["canvas"]["hits"]["labels"] if h["key"] == "BC")
    ak = angles[0]["_k"]
    lib2.apply_manual(folder, "white", {ak: {"Megjelenés": "szaggatott"}}, {"BC": [bc["at"][0] + 0.3, bc["at"][1]]})
    spec_ = lib2.read(folder, "abra.spec.json", as_json=True)
    dashed = spec_["objects"][int(ak)].get("dashed") is True
    labels = {h["key"]: h["custom"] for h in lib2.editor_tables(folder)["canvas"]["hits"]["labels"]}
    custom_ok = labels["BC"] and not labels["CD"]
    back = {h["key"]: h["custom"] for h in lib2.draft(folder, "white", {}, {"BC": None})["hits"]["labels"]}
    ok = kinds == {"szög"} and len(angles) >= 4 and dashed and custom_ok and not back["BC"]
    if not ok:
        print(dict(kinds=kinds, dashed=dashed, custom_ok=custom_ok, back=back.get("BC")))
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  angles as szög; label places auto / egyéni")
all_ok = all_ok and bool(ok)

# 34. hiding a segment that lies on a polygon's side hides the line (the polygon does not draw that side
#     instead); showing it again brings it back
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    folder = "oldal"
    os.makedirs(os.path.join(lib2.results(), folder))
    shutil.copy(os.path.join(ROOT, "examples", "06_hurnegyszog.json"),
                os.path.join(lib2.results(), folder, "abra.spec.json"))
    ed = lib2.editor_tables(folder)
    k = next(h["_k"] for h in ed["canvas"]["hits"]["items"] if h["key"] == "BC")
    lines = lambda d: {h["key"] for h in d["hits"]["items"] if h["kind"] == "line" and len(h["pts"]) == 2}  # noqa: E731
    hidden = lines(lib2.draft(folder, "white", {k: {"Megjelenés": "rejtett"}}, {}))
    lib2.apply_manual(folder, "white", {k: {"Megjelenés": "rejtett"}}, {})
    lib2.editor_tables(folder)
    shown = lines(lib2.draft(folder, "white", {k: {"Megjelenés": "normál"}}, {}))
    ok = not any("BC" in x for x in hidden) and "BC" in shown and "ABCD:side:BC" not in shown
    if not ok:
        print(dict(hidden=hidden, shown=shown))
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  a hidden segment on a polygon side stays hidden; shown again")
all_ok = all_ok and bool(ok)

# 35. a formula is drawn once its closing $ is typed (before that, the rest is plain text, never an error);
#     deleting a figure removes every file of it, a read-only one too
import stat  # noqa: E402
import render as _render_mod  # noqa: E402
from engine import load_style as _load_style  # noqa: E402
_st = _load_style()
typing = _render_mod.tex("a = $\\frac{1}{2", _st)
closed = _render_mod.tex("a = $\\frac{1}{2}$", _st)
formula_ok = "\\dfrac" not in typing and "\\text{" in typing and "\\dfrac{1}{2}" in closed
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    folder = "torles"
    root_ = os.path.join(lib2.results(), folder)
    os.makedirs(os.path.join(root_, "versions", "v1"))
    for rel in ("abra.spec.json", "task.txt", os.path.join("versions", "v1", "abra.png")):
        with open(os.path.join(root_, rel), "w") as f:
            f.write("x")
    os.chmod(os.path.join(root_, "task.txt"), stat.S_IREAD)          # as a synced folder may leave it
    lib2.delete_figure(folder)
    deleted = not os.path.exists(root_)
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
ok = formula_ok and deleted
if not ok:
    print(dict(typing=typing, closed=closed, deleted=deleted))
print(f"{'PASS' if ok else 'FAIL'}  formulas drawn when their $ closes; a figure deleted with all its files")
all_ok = all_ok and bool(ok)

# 36. a black-and-white figure opens in the manual editor in black and grey (not in its colours), and a colour
#     set there is drawn as set; a run that did not finish says whether it was stopped or the engine crashed
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    import re as _re
    folder = "szurke"
    os.makedirs(os.path.join(lib2.results(), folder))
    shutil.copy(os.path.join(ROOT, "examples", "06_hurnegyszog.json"),
                os.path.join(lib2.results(), folder, "abra.spec.json"))
    with open(os.path.join(lib2.results(), folder, "colors.txt"), "w") as f:
        f.write("gray\n")
    colours = lambda svg: set(_re.findall(r"#[0-9a-fA-F]{6}", svg)) - {"#000000", "#ffffff", "#e5e5e5"}  # noqa: E731
    ed = lib2.editor_tables(folder)
    k = next(k for k, r in ed["rows"].items() if r.get("Elem") == "ABCD")
    red = colours(lib2.draft(folder, "white", {k: {"Szín": "piros"}}, {})["svg"])
    gray_ok = not colours(ed["canvas"]["svg"]) and red == {"#f8cecc"}
    os.makedirs(os.path.join(lib2.results(), "fele", "attempts"))
    for fn in ("task.txt", "mode.txt"):
        with open(os.path.join(lib2.results(), "fele", fn), "w") as f:
            f.write("x\n" if fn == "task.txt" else "geometry\n")
    plain = lib2.thread("fele")["failure"]["text"]
    lib2.note_interrupted("fele", "crashed", "Traceback …\nMemoryError")
    crashed = lib2.thread("fele")["failure"]
    lib2.note_interrupted("fele", "stopped")
    stopped = lib2.thread("fele")["failure"]["text"]
    note_ok = ("megszakadt" in plain and "leállt" in crashed["text"] and "MemoryError" in crashed["message"]
               and "leállítottad" in stopped)
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
ok = gray_ok and note_ok
if not ok:
    print(dict(editor=colours(ed["canvas"]["svg"]), red=red, plain=plain, crashed=crashed, stopped=stopped))
print(f"{'PASS' if ok else 'FAIL'}  a grey figure is grey in the editor, colours set there are drawn; "
      "why an unfinished run stopped")
all_ok = all_ok and bool(ok)

import editor  # noqa: E402

# 37. the manual editor: an angle mark's size (dragged or typed) and its arcs (single / double), the right-angle sign
#     keeps its dot in its middle; a side's equal-length ticks taken off; a 3D section without its fill (its name
#     then goes to a free corner of a triangle, not only of a parallelogram); a formula label shown between $…$
_home = tempfile.mkdtemp(prefix="mi_home_")
os.environ["APP_ENGINE_HOME"] = _home
try:
    for folder, src in (("thales", "examples/04_thales.json"), ("erintok", "examples/02_tangents_from_point.json"),
                        ("metszet", "examples3d/07_kocka_metszet.json")):
        os.makedirs(os.path.join(lib2.results(), folder))
        shutil.copy(os.path.join(ROOT, *src.split("/")), os.path.join(lib2.results(), folder, "abra.spec.json"))
    ed = lib2.editor_tables("thales")
    ang = {r["Elem"]: r for r in ed["rows"].values() if r["Típus"] == "szög"}
    right_k = ang["∠ACB"]["_k"]
    arc_k = ang["∠CAB"]["_k"]
    cols = next(t for t in ed["tables"] if t["kind"] == "szög")["columns"]
    no_arcs_on_right = ang["∠ACB"]["Ív"] is None and ang["∠CAB"]["Ív"] == "egyszeres" \
        and any(c.get("size") for c in cols)
    c = lib2.draft("thales", "white", {right_k: {"Méret": "30"}, arc_k: {"Méret": "44", "Ív": "kétszeres"}}, {})
    a = c["hits"]["angles"]
    sized = a["angle_C"]["r"] == 30 and a["angle_C"]["right"] and a["angle_A"]["r"] == 44 and a["angle_A"]["n"] == 2
    dot = '<circle' in c["svg"] or 'path' in c["svg"]
    lib2.apply_manual("thales", "white", {arc_k: {"Méret": "44", "Ív": "kétszeres"}})
    o = lib2.read("thales", "abra.spec.json", as_json=True)["objects"][int(arc_k)]
    saved = o.get("radius_pt") == 44 and o.get("arcs") == 2
    back = lib2.editor_tables("thales")["rows"][arc_k]
    lib2.apply_manual("thales", "white", {arc_k: {"Méret": "", "Ív": "egyszeres"}})
    o = lib2.read("thales", "abra.spec.json", as_json=True)["objects"][int(arc_k)]
    auto_again = back["Méret"] == "44" and "radius_pt" not in o and "arcs" not in o
    ed = lib2.editor_tables("erintok")
    ticked = [r for r in ed["rows"].values() if r.get("Jelölés")]
    lib2.apply_manual("erintok", "white", {r["_k"]: {"Jelölés": "nincs"} for r in ticked})
    no_ticks = len(ticked) == 2 and not any(o.get("ticks") for o in lib2.read("erintok", "abra.spec.json", as_json=True)["objects"])
    ed = lib2.editor_tables("metszet")
    sk = next(k for k, r in ed["rows"].items() if r["Típus"] == "terület")
    unfilled = lib2.draft("metszet", "white", {sk: {"Megjelenés": "kitöltés nélkül"}}, {})
    section_ok = "svg" in unfilled and "#f8cecc" not in unfilled["svg"].lower()
    disp = editor.to_display("F_1") == "$F_1$" and editor.from_display("$F_1$") == "F_1" and editor.to_display("AB") == "AB"
    ok = no_arcs_on_right and sized and dot and saved and auto_again and no_ticks and section_ok and disp
    if not ok:
        print(dict(no_arcs_on_right=no_arcs_on_right, sized=sized, angles=a, saved=saved, auto_again=auto_again,
                   no_ticks=no_ticks, section=unfilled.get("error"), disp=disp))
finally:
    os.environ.pop("APP_ENGINE_HOME", None)
    shutil.rmtree(_home, ignore_errors=True)
print(f"{'PASS' if ok else 'FAIL'}  angle marks sized and doubled, ticks taken off, a 3D section unfilled, $…$ labels")
all_ok = all_ok and bool(ok)

print("\nALL PASSED" if all_ok else "\nSOME TESTS FAILED")
sys.exit(0 if all_ok else 1)
