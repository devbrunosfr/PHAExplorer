#!/usr/bin/env python3
"""Teste finito HTTP local. FakeModel é exclusivo deste processo de teste, nunca champion."""
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from werkzeug.serving import make_server
from backend.app import create_app
from backend.tests.conftest import FakeModel

FEATURES = json.loads((ROOT/'public/data/asteroids.snapshot.json').read_text())['objects'][0]['orbit']


def call(url, payload=None, origin=None):
    data = None if payload is None else json.dumps(payload).encode()
    headers = {'Content-Type': 'application/json'}
    if origin:
        headers['Origin'] = origin
    req = urllib.request.Request(url,data=data,headers=headers)
    try:
        response = urllib.request.urlopen(req,timeout=4)
    except urllib.error.HTTPError as error:
        response=error
    with response:
        return response.status,json.loads(response.read()),dict(response.headers)


def serve(app):
    server=make_server('127.0.0.1',0,app,threaded=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    return server,'http://127.0.0.1:'+str(server.server_port)


results=[]
server,base=serve(create_app({'TESTING':True,'TEST_TYPE':'http-integration','JSONL_LOG_PATH':str(ROOT/'docs/validation/http-api.jsonl')}))
try:
    status,body,_=call(base+'/health')
    assert status==200 and body['model_loaded'] is False
    results.append({'case':'health real sem champion','status':status,'model_loaded':False})
    status,body,_=call(base+'/predict',{'features':FEATURES})
    assert status==503 and body['error']['code']=='model_unavailable'
    results.append({'case':'predict sem champion','status':status,'error':body['error']['code']})
    status,body,_=call(base+'/predict',{'features':{**FEATURES,'H':15}})
    assert status==400
    results.append({'case':'schema extras rejeitado','status':status})
    status,body,headers=call(base+'/predict',{'features':FEATURES},'https://unauthorized.example')
    assert status==403 and 'Access-Control-Allow-Origin' not in headers
    results.append({'case':'CORS não autorizado','status':status})
finally:
    server.shutdown();server.server_close()

server,base=serve(create_app({'TESTING':True,'TEST_MODEL':FakeModel(),'TEST_TYPE':'http-mock-only','JSONL_LOG_PATH':str(ROOT/'docs/validation/http-api.jsonl')}))
try:
    node_code = r'''
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {createMLService} from './js/mlService.js';
const object=JSON.parse(readFileSync('public/data/asteroids.snapshot.json')).objects[0];
const client=createMLService({baseUrl:process.argv[1]});
const health=await client.health();assert.equal(health.status,'success');assert.equal(health.data.model_version,'test-only');
const result=await client.classify(object);assert.equal(result.status,'success');assert.equal(result.data.prediction,1);assert.equal(result.data.score,.75);assert.equal(result.data.model_version,'test-only');assert.equal(result.data.is_official_label,false);
const cache=await client.classify(object);assert.equal(cache.fromCache,true);
console.log(JSON.stringify({case:'Node -> HTTP Flask fixture explícita de teste',status:result.status,version:result.data.model_version,score:result.data.score,cache:cache.fromCache}));
'''
    output=subprocess.run(['node','--input-type=module','-e',node_code,base],cwd=ROOT,capture_output=True,text=True,check=True)
    results.append(json.loads(output.stdout.strip()))
finally:
    server.shutdown();server.server_close()

out=ROOT/'docs/validation/http-integration.json'
out.write_text(json.dumps({'note':'FakeModel apenas teste. Nenhum champion real foi fornecido ou avaliado.','results':results},indent=2,ensure_ascii=False)+'\n')
print(out.read_text())
