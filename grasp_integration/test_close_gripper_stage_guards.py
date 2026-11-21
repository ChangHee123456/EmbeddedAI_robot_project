import close_gripper_stage as m
class Fake:
 def __init__(self, frozen=False, drift=False):
  self.p=[92,32,54,46,90,30]; self.commands=[]; self.frozen=frozen; self.drift=drift
 def Arm_serial_servo_read(self,i):
  return self.p[i-1]
 def Arm_serial_servo_write(self,i,a,t):
  assert i==6
  self.commands.append(a)
  if not self.frozen: self.p[5]=a
  if self.drift: self.p[0]+=4
p=[92,32,54,46,90,30]
a=Fake(); r=m.close_stage(a,p,90,False,sleep=lambda t:None); assert not a.commands
a=Fake(); r=m.close_stage(a,p,90,True,sleep=lambda t:None); assert a.commands==list(range(33,91,3)) and r["final"][5]==90
a=Fake(True); r=m.close_stage(a,p,90,True,sleep=lambda t:None); assert len(a.commands)==3 and r["status"]=="stopped_on_gripper_readback_difference"
a=Fake(drift=True)
try: m.close_stage(a,p,90,True,sleep=lambda t:None)
except RuntimeError: pass
else: raise AssertionError("arm drift not rejected")
assert len(a.commands)==1
a=Fake()
try: m.close_stage(a,[80,32,54,46,90,30],90,True,sleep=lambda t:None)
except RuntimeError: pass
else: raise AssertionError("bad start not rejected")
assert not a.commands
for target in [136,29,True]:
 try: m.close_stage(a,p,target,True,sleep=lambda t:None)
 except ValueError: pass
 else: raise AssertionError("bad target not rejected")
print("GRIPPER_GUARDS_PASS")
