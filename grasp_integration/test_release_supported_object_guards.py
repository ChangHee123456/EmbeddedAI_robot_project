import release_supported_object as m
p=[111,41,37,59,90,129]
class Fake:
 def __init__(self,pose=None,error=False):
  self.p=list(p if pose is None else pose); self.calls=[]; self.error=error
 def Arm_serial_servo_read(self,i): return self.p[i-1]
 def Arm_serial_servo_write(self,i,a,t):
  self.calls.append((i,a,t))
  if self.error: print("I2C error")
  else: self.p[i-1]=a
a=Fake(); m.release(a,p,False,False,sleep=lambda _:None); assert not a.calls
a=Fake(); r=m.release(a,p,True,True,sleep=lambda _:None); assert a.calls==[(6,30,1500)] and r["final"][:5]==p[:5]
for a,expected,contact in [(Fake(),p,False),(Fake([90]+p[1:]),p,True),(Fake(error=True),p,True)]:
 try: m.release(a,expected,contact,True,sleep=lambda _:None)
 except (ValueError,RuntimeError): pass
 else: raise AssertionError("Guard failed")
 assert len(a.calls)<=1
print("SUPPORTED_RELEASE_GUARDS_PASS")
