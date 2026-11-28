import lift_100mm_3s as m
g={"joint2_height_mm":128,"contact_length_mm":190,"upper_arm_mm":82.85,"forearm_mm":82.85}
p=[92,32,64,34,89,129]
class Fake:
 def __init__(self,pose=None, sdk_error=False):
  self.p=list(p if pose is None else pose); self.commands=[]; self.sdk_error=sdk_error
 def Arm_serial_servo_read(self,i): return self.p[i-1]
 def Arm_serial_servo_write6(self,*args):
  self.commands.append(args)
  if self.sdk_error: print("I2C error")
  else: self.p=list(args[:6])
q=m.plan_lift(p,g)
assert q["duration_ms"]==3000 and q["target"][4:]==p[4:]
assert abs(q["planned_final_model"]["tcp_tabletop_xyz_mm"][2]-q["initial_model"]["tcp_tabletop_xyz_mm"][2]-100)<2
assert q["max_modeled_horizontal_deviation_mm"]<10
a=Fake(); m.execute_lift(a,p,g,False,sleep=lambda _:None); assert not a.commands
a=Fake(); waits=[]; r=m.execute_lift(a,p,g,True,sleep=waits.append)
assert len(a.commands)==1 and a.commands[0][-1]==3000 and a.commands[0][4:6]==(89,129) and 3.2 in waits
a=Fake([80]+p[1:])
try: m.execute_lift(a,p,g,True,sleep=lambda _:None)
except RuntimeError: pass
else: raise AssertionError("Changed start accepted")
assert not a.commands
a=Fake(sdk_error=True)
try: m.execute_lift(a,p,g,True,sleep=lambda _:None)
except RuntimeError: pass
else: raise AssertionError("SDK error swallowed")
assert len(a.commands)==1
try: m.plan_lift(p[:5]+[30],g)
except ValueError: pass
else: raise AssertionError("Open gripper accepted")
print("TIMED_LIFT_GUARDS_PASS")
