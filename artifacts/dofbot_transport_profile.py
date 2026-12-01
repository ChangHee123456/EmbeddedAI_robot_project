"""Raised transfer paths for the operator's 2026-11-24 sorting session.

Main vision, H, IK, workspace, servo limits and speed limits remain in use.
All transfer waypoints are checked before grasping. This is not a full-arm
collision model; 200 mm describes the gripper tip, not an obstacle sensor.
"""
import math

CARRY_Z = 200.0
CUP_WALL_GRIP = 168
CUP_BODY_GRIP = 145
STEP_MM = 25.0


def line(start, end):
    n = max(1, int(math.ceil(max(abs(a - b) for a, b in zip(start, end)) / STEP_MM)))
    return [tuple(a + (b - a) * i / n for a, b in zip(start, end))
            for i in range(1, n + 1)]


def horizontal(start, end, z):
    """Radial/arc/radial route avoids cutting through the base at high z."""
    r1, r2 = math.hypot(*start), math.hypot(*end)
    t1, t2 = math.atan2(start[1], start[0]), math.atan2(end[1], end[0])
    radius = min(240.0, max(180.0, r1, r2))
    p1 = (radius * math.cos(t1), radius * math.sin(t1), z)
    p2 = (radius * math.cos(t2), radius * math.sin(t2), z)
    points = line((start[0], start[1], z), p1)
    delta = (t2 - t1 + math.pi) % (2 * math.pi) - math.pi
    n = max(1, int(math.ceil(abs(delta) / math.radians(10))))
    points.extend((radius * math.cos(t1 + delta * i / n),
                   radius * math.sin(t1 + delta * i / n), z)
                  for i in range(1, n + 1))
    points.extend(line(p2, (end[0], end[1], z)))
    return points


def model_point(arm, servo5):
    raw = arm.K.fk(arm.K.servo_to_q(servo5))[:3]
    xyz = [v - c for v, c in zip(raw, arm.CORR)]
    for i, axis in enumerate("xyz"):
        lo, hi = arm.WORKSPACE[axis]
        if lo - 5 <= xyz[i] < lo:
            xyz[i] = lo
        if hi < xyz[i] <= hi + 5:
            xyz[i] = hi
    return tuple(xyz)


def plans(arm, points, roll, start_servo=None, high=False):
    result = []
    previous = list(start_servo) if start_servo is not None else None
    for point in points:
        plan, why = arm.plan_xyz(*point, roll=roll)
        if plan is None:
            raise ValueError("Raised transfer unreachable at %r: %s" % (point, why))
        servo = list(plan[0])
        if high and previous is not None:
            for i in range(11):
                s = [a + (b - a) * i / 10.0 for a, b in zip(previous, servo)]
                tip_z = arm.K.fk(arm.K.servo_to_q(s))[2] - arm.CORR[2]
                if tip_z < CARRY_Z - 10:
                    raise ValueError("Raised transfer dips below 190 mm in the IK model")
        result.append(servo)
        previous = servo
    return result


def send(arm, route):
    for servo in route:
        arm._send(servo + [arm._last[5]])


def apply(sorter):
    """Apply an explicit runtime overlay without editing deployed main files."""
    arm = sorter.arm
    if getattr(arm, "_raised_transport_applied", False):
        return
    original_move_pose = arm.move_pose
    sorter.CARRY_Z = CARRY_Z
    sorter.CUP_GRIP = CUP_WALL_GRIP
    sorter.GRASP["cup"] = (sorter.GRASP["cup"][0], CUP_BODY_GRIP)

    def look_route(start_servo, roll):
        current = model_point(arm, start_servo)
        target = model_point(arm, arm.LOOK)
        z = max(CARRY_Z, current[2])
        up = plans(arm, line(current, (current[0], current[1], z)), roll, start_servo)
        across = plans(arm, horizontal(current[:2], target[:2], z), roll,
                       up[-1], high=True)
        return up + across

    def raised_move_pose(servo5, t_ms=None):
        if list(servo5) == list(arm.LOOK):
            if max(abs(a - b) for a, b in zip(arm._last[:5], arm.LOOK)) > 3:
                route = look_route(arm._last[:5], arm._last[4] - 90.0)
                send(arm, route)
        return original_move_pose(servo5, t_ms)

    def raised_pick_and_place(o, slot):
        z, grip, rnd = sorter.grasp_of(o)
        roll = sorter.roll_of(o)
        gx, gy = o["x"], o["y"]
        cup = sorter.cup_grasp(o) if o["cls"] == "cup" else None
        if cup:
            gx, gy, z, grip, roll = cup
        if rnd:
            radius = math.hypot(gx, gy) or 1.0
            gx += gx / radius * sorter.ROUND_FWD
            gy += gy / radius * sorter.ROUND_FWD
        side = sorter.side_of(o["cls"])
        if slot >= len(sorter.DROP[side]):
            return False, "Raised transfer destination full"
        dx, dy = sorter.DROP[side][slot]
        lift_z, drop_z = z + sorter.LIFT, z + sorter.DROP_ABOVE
        if max(lift_z, drop_z) >= CARRY_Z:
            return False, "Raised transfer requires grasp/lift below 200 mm"
        try:
            current = model_point(arm, arm._last[:5])
            # LOOK's close-to-base vertical column contains unreachable IK
            # points. With the gripper empty, use one joint-space rise to
            # the reachable high pose. Loaded transport below remains stepped.
            up_before = plans(arm, [(current[0], current[1], CARRY_Z)],
                              arm._last[4] - 90.0, arm._last[:5])
            approach = plans(arm, horizontal(current[:2], (gx, gy), CARRY_Z),
                             roll, up_before[-1], high=True)
            grasp_plan, why = arm.plan_xyz(gx, gy, z, roll=roll)
            lift_plan, lift_why = arm.plan_xyz(gx, gy, lift_z, roll=roll)
            if grasp_plan is None or lift_plan is None:
                raise ValueError("Grasp/lift unreachable: %s" % (why or lift_why))
            up_held = plans(arm, line((gx, gy, lift_z), (gx, gy, CARRY_Z)),
                            roll, lift_plan[0])
            carry = plans(arm, horizontal((gx, gy), (dx, dy), CARRY_Z),
                          roll, up_held[-1], high=True)
            down = plans(arm, line((dx, dy, CARRY_Z), (dx, dy, drop_z)),
                         roll, carry[-1])
            # Validate the return route before grasping as well.
            look_route(down[-1], roll)
        except ValueError as exc:
            return False, str(exc)
        print("[transport] raise at source to 200 mm before sideways motion; grip=%d" % grip,
              flush=True)
        send(arm, up_before)
        send(arm, approach)
        if not arm.pick(gx, gy, z_grasp=z, grip=grip, lift=sorter.LIFT,
                        round_obj=rnd, roll=roll):
            return False, "Raised transfer pick movement failed"
        sorter.time.sleep(0.3)
        g = arm.read_servos()[5]
        if g is None:
            return False, "Raised transfer gripper feedback unavailable; inspect object"
        if g >= grip - sorter.EMPTY_MARGIN_CLS.get(o["cls"], sorter.EMPTY_MARGIN):
            arm.gripper(arm.GRIP_OPEN)
            return False, "\ube48\uc190 (gripper %d / command %d)" % (g, grip)
        send(arm, up_held)
        send(arm, carry)
        send(arm, down)
        arm.gripper(arm.GRIP_OPEN)
        # main's LOOK call uses raised_move_pose: rise here first, then turn.
        return True, "%s (%d,%d), gripper %s; carry 200 mm, grip command %d" % (
            side, dx, dy, g, grip)

    arm.move_pose = raised_move_pose
    arm._raised_transport_applied = True
    sorter.pick_and_place = raised_pick_and_place
    print("[transport] CARRY_Z=200; cup wall=168 deg, fallback=145 deg; main H/limits retained",
          flush=True)
