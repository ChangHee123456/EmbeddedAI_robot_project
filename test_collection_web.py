import json, tempfile, time, os
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
import cv2, numpy as np
from collection_web import PhotoCollector, CollectionServer
with tempfile.TemporaryDirectory() as root:
 c=PhotoCollector(root)
 s=CollectionServer(0,c)
 base='http://127.0.0.1:'+str(s.http.server_port)
 def api(action, body):
  req=Request(base+'/api/collection/'+action,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
  return json.loads(urlopen(req,timeout=5).read().decode())
 try:
  frame=np.zeros((40,40,3),dtype=np.uint8)
  try:
   api('start',dict(interval=0.5,limit=2))
   raise AssertionError('accepted missing camera')
  except HTTPError as e:
   assert e.code==400
  c.update(frame)
  assert b'<html' in urlopen(base).read()
  api('start',dict(interval=0.5,limit=2))
  c.update(frame)
  c.update(frame)
  assert c.status()['count']==1
  time.sleep(0.52)
  c.update(frame)
  assert c.status()['count']==2 and not c.status()['active']
  folder=c.status()['folder']
  assert len(os.listdir(folder))==2
  assert cv2.imread(os.path.join(folder,'000001.jpg')).max()==0
  c.update(frame)
  assert len(os.listdir(folder))==2
  for bad in [dict(interval=0,limit=1),dict(interval=1,limit=0),dict(interval=1,limit=2.5)]:
   try:
    api('start',bad)
    raise AssertionError('accepted bad input')
   except HTTPError as e:
    assert e.code==400
  api('start',dict(interval=0.5,limit=5))
  c.update(frame)
  api('stop',{})
  count=c.status()['count']
  time.sleep(0.52)
  c.update(frame)
  assert c.status()['count']==count and not c.status()['active']
  api('start',dict(interval=0.5,limit=5))
  with patch('collection_web.cv2.imencode',return_value=(False,None)):
   c.update(frame)
  assert not c.status()['active'] and c.status()['error']
  try:
   urlopen(base+'/missing')
   raise AssertionError('missing route')
  except HTTPError as e:
   assert e.code==404
  print('PASS: HTTP page, validation, interval, auto-stop, raw JPEG, explicit stop, save error')
 finally:
  s.close()
