"""Planner boundary tests; no real model, network or robot needed."""
import base64
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from planner import FixtureClient, OllamaClient, PlanFailure, make_plan
from scene import normalize_scene
from validator import validate

HERE = os.path.dirname(os.path.abspath(__file__))


def sample_scene():
    with open(os.path.join(HERE,"examples","scene.json"),encoding="utf-8") as source:
        return normalize_scene(json.load(source))


def good_plan():
    return dict(status="ok", steps=[dict(object_id=1,box="right")], message="Move ball")


class SequenceClient:
    def __init__(self, values):
        self.values, self.calls = list(values), []

    def complete(self, system, user, schema, image=None):
        self.calls.append(json.loads(user))
        value = self.values.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


class SceneTests(unittest.TestCase):
    def test_main_detector_snapshot_keeps_frame_local_ids_and_filters_score(self):
        scene = normalize_scene(dict(t=100.,w=640,h=480,dets=[
            [10,20,40,60,.2,"AA"], [50,60,90,100,.9,"ball"]]))
        self.assertEqual([(o["id"],o["name"]) for o in scene["objects"]],[(1,"ball")])
        self.assertNotIn("x",scene["objects"][0])
        self.assertEqual(scene["available_boxes"],["left","right"])

    def test_new_snapshot_gets_different_identity(self):
        a = dict(t=100.,w=640,h=480,dets=[])
        b = dict(a,t=101.)
        self.assertNotEqual(normalize_scene(a)["scene_id"],normalize_scene(b)["scene_id"])

    def test_malformed_or_duplicate_objects_are_rejected(self):
        cases = [
            {"objects":[{"id":True,"name":"ball"}]},
            {"objects":[{"id":1,"name":"ball"},{"id":1,"name":"cup"}]},
            {"objects":[{"id":1,"name":"unknown"}]},
            {"objects":[{"id":1,"name":"ball","score":float("nan")}]},
            {"objects":[],"available_boxes":["roof"]},
        ]
        for scene in cases:
            with self.subTest(scene=scene):
                with self.assertRaises(ValueError): normalize_scene(scene)


class ValidatorTests(unittest.TestCase):
    def setUp(self): self.scene = sample_scene()

    def test_accepts_known_id_and_available_destination(self):
        self.assertEqual(validate(good_plan(),self.scene),[])

    def test_unknown_boolean_float_and_unhashable_ids_are_rejected(self):
        for value in (999, True, 1.0, [1], {"id":1}):
            plan=good_plan();plan["steps"][0]["object_id"]=value
            with self.subTest(value=value):self.assertTrue(validate(plan,self.scene))

    def test_duplicate_object_and_unconfigured_center_are_rejected(self):
        repeated=good_plan();repeated["steps"]*=2
        center=good_plan();center["steps"][0]["box"]="center"
        self.assertTrue(validate(repeated,self.scene))
        self.assertTrue(validate(center,self.scene))

    def test_coordinates_or_extra_actions_are_forbidden(self):
        added=good_plan();added["x"]=200
        nested=good_plan();nested["steps"][0]["servo"]=[90]*6
        self.assertTrue(validate(added,self.scene))
        self.assertTrue(validate(nested,self.scene))

    def test_clarify_and_refuse_must_have_empty_steps(self):
        for status in ("clarify","refuse"):
            self.assertEqual(validate(dict(status=status,steps=[],message="Explanation"),self.scene),[])
            bad=good_plan();bad["status"]=status
            self.assertTrue(validate(bad,self.scene))

    def test_invalid_shapes_counts_and_messages_do_not_pass(self):
        for plan in (None,[],{},dict(status="ok",steps=[],message="Empty"),
                     dict(status="ok",steps="move",message="Wrong"),
                     dict(status="ok",steps=[{}]*9,message="Too many"),
                     dict(status="ok",steps=good_plan()["steps"],message=" ")):
            with self.subTest(plan=plan):self.assertTrue(validate(plan,self.scene))


class PlannerTests(unittest.TestCase):
    def test_one_repair_reuses_scene_and_returns_verified_second_plan(self):
        wrong=good_plan();wrong["steps"][0]["object_id"]=99
        client=SequenceClient([json.dumps(wrong),json.dumps(good_plan())])
        scene=sample_scene();plan,attempts=make_plan("Move ball right",scene,client)
        self.assertEqual(plan,good_plan());self.assertEqual(len(attempts),2)
        self.assertEqual(client.calls[0]["scene"],client.calls[1]["scene"])
        self.assertTrue(client.calls[1]["validation_errors"])

    def test_bad_json_can_be_repaired_once(self):
        client=SequenceClient(["not JSON",json.dumps(good_plan())])
        self.assertEqual(make_plan("Move ball right",sample_scene(),client)[0],good_plan())

    def test_repeated_bad_plans_fail_after_two_calls(self):
        client=SequenceClient(["[]","[]"])
        with self.assertRaises(PlanFailure):make_plan("Move ball",sample_scene(),client)
        self.assertEqual(len(client.calls),2)

    def test_connection_timeout_does_not_trigger_retry_or_motion(self):
        client=SequenceClient([urllib.error.URLError("timeout")])
        with self.assertRaises(PlanFailure):make_plan("Move ball",sample_scene(),client)
        self.assertEqual(len(client.calls),1)

    def test_ollama_request_uses_schema_and_base64_image(self):
        png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jN1EAAAAASUVORK5CYII=")
        response=json.dumps(dict(done=True,message=dict(content=json.dumps(good_plan())))).encode()
        seen=[]
        def urlopen(request,timeout):
            seen.append((request,timeout));return io.BytesIO(response)
        with tempfile.TemporaryDirectory() as directory:
            image=os.path.join(directory,"image.png")
            with open(image,"wb") as output:output.write(png)
            with patch("planner.urllib.request.urlopen",side_effect=urlopen):
                plan,_=make_plan("Move ball right",sample_scene(),OllamaClient(timeout=4),image=image)
        self.assertEqual(plan,good_plan())
        request,timeout=seen[0];body=json.loads(request.data.decode())
        self.assertEqual(timeout,4);self.assertTrue(request.full_url.endswith("/api/chat"))
        self.assertFalse(body["stream"]);self.assertEqual(body["format"]["type"],"object")
        self.assertEqual(base64.b64decode(body["messages"][1]["images"][0]),png)

    def test_incomplete_http_reply_fails(self):
        with patch("planner.urllib.request.urlopen",return_value=io.BytesIO(b'{"done":false}')):
            with self.assertRaises(PlanFailure):
                make_plan("Move ball",sample_scene(),OllamaClient())

    def test_offline_cli_is_explicitly_fixture_only_and_logs_no_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            log=os.path.join(directory,"calls.jsonl")
            command=[sys.executable,os.path.join(HERE,"run_command.py"),"--command","Move ball right",
                     "--response-file",os.path.join(HERE,"examples","ball_right_fixture.json"),"--log",log]
            env=dict(os.environ,PYTHONIOENCODING="utf-8")
            raw=subprocess.check_output(command,env=env).decode("utf-8")
            record=json.loads(raw)
            self.assertEqual(record["backend"],"fixture_not_model")
            self.assertFalse(record["hardware_execution"])
            with open(log,encoding="utf-8") as source:
                self.assertEqual(json.loads(source.readline())["plan"]["steps"],good_plan()["steps"])


if __name__ == "__main__":unittest.main()
