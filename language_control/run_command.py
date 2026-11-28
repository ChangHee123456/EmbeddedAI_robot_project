"""Print and log a language plan. This program contains NO robot executor."""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0,HERE)  # Also support the workspace's isolated portable Python.
from planner import FixtureClient, OllamaClient, PlanFailure, make_plan
from scene import normalize_scene


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--command", required=True)
    parser.add_argument("--scene", default=os.path.join(HERE,"examples","scene.json"))
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="gemma3:4b")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--image", help="Optional matching-frame image for a vision model")
    parser.add_argument("--response-file", help="Offline fixture ONLY; no model is called")
    parser.add_argument("--log", default=os.path.join(HERE,"logs","calls.jsonl"))
    args = parser.parse_args()
    started = time.monotonic()
    result = dict(time=time.time(), command=args.command, mode="plan_only",
                  hardware_execution=False, coordinate_calibration_required_for_execution=True,
                  validation_scope="structure_and_scene_references; not proof of command semantics")
    exit_code = 0
    try:
        with open(args.scene, encoding="utf-8") as source:
            scene = normalize_scene(json.load(source))
        result["scene"] = scene
        if args.response_file:
            with open(args.response_file, encoding="utf-8") as source:
                client = FixtureClient(json.load(source))
            result["backend"] = "fixture_not_model"
        else:
            client = OllamaClient(args.url,args.model,args.timeout)
            result.update(backend="ollama", model=args.model)
        plan, attempts = make_plan(args.command, scene, client, image=args.image)
        result.update(plan=plan, attempts=attempts, validation_errors=[])
    except PlanFailure as error:
        result.update(error=str(error), attempts=error.attempts)
        exit_code = 2
    except (OSError, ValueError, TypeError) as error:
        result["error"] = type(error).__name__+": "+str(error)
        exit_code = 2
    result["latency_s"] = round(time.monotonic()-started,4)
    directory = os.path.dirname(os.path.abspath(args.log))
    if not os.path.isdir(directory):
        os.makedirs(directory)
    with open(args.log,"a",encoding="utf-8") as output:
        output.write(json.dumps(result,ensure_ascii=False,allow_nan=False)+"\n")
    text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)+"\n"
    if hasattr(sys.stdout,"buffer"):
        sys.stdout.buffer.write(text.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        print(text,end="")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
