"""Check structure and scene references. This does not authorize robot motion."""
MAX_STEPS = 8


def validate(plan, scene):
    if not isinstance(plan, dict):
        return ["Plan must be a JSON object"]
    if set(plan) != {"status", "steps", "message"}:
        return ["Plan fields must be exactly status, steps, message; coordinates/code are forbidden"]
    status, steps, message = plan["status"], plan["steps"], plan["message"]
    errors = []
    if status not in ("ok", "clarify", "refuse"):
        errors.append("Invalid status")
    if not isinstance(message, str) or not message.strip() or len(message) > 1000:
        errors.append("A nonempty message of at most 1000 characters is required")
    if not isinstance(steps, list):
        return errors + ["steps must be a list"]
    if status != "ok":
        if steps:
            errors.append("clarify/refuse must have no steps")
        return errors
    if not 1 <= len(steps) <= MAX_STEPS:
        errors.append("ok requires 1..8 steps")
    known = {obj["id"] for obj in scene["objects"]}
    used = set()
    for index, step in enumerate(steps):
        prefix = "Step %d: " % (index+1)
        if not isinstance(step, dict) or set(step) != {"object_id", "box"}:
            errors.append(prefix+"fields must be exactly object_id and box")
            continue
        oid, box = step["object_id"], step["box"]
        if type(oid) is not int or oid not in known:
            errors.append(prefix+"unknown or non-integer object_id")
        else:
            if oid in used:
                errors.append(prefix+"object is selected more than once")
            used.add(oid)
        if not isinstance(box, str) or box not in scene["available_boxes"]:
            errors.append(prefix+"destination is not configured in this scene")
    return errors
