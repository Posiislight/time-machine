import json, sys, urllib.request, os
URL="http://127.0.0.1:7600/mcp"
SF=os.path.join(os.path.dirname(__file__),"op_session.txt")
def post(body, sid=None):
    h={"Content-Type":"application/json","Accept":"application/json, text/event-stream"}
    if sid: h["Mcp-Session-Id"]=sid; h["MCP-Protocol-Version"]="2025-06-18"
    try:
        tok=json.load(open(os.path.join(os.environ["LOCALAPPDATA"],"OpenPencil","mcp.json"))).get("authToken")
        if tok: h["Authorization"]="Bearer "+tok
    except Exception: pass
    r=urllib.request.urlopen(urllib.request.Request(URL,json.dumps(body).encode(),h),timeout=300)
    sid2=r.headers.get("Mcp-Session-Id"); raw=r.read().decode("utf-8")
    out=None
    for line in raw.splitlines():
        if line.startswith("data:"):
            try: out=json.loads(line[5:])
            except: pass
    if out is None and raw.strip():
        try: out=json.loads(raw)
        except: out=raw
    return sid2,out
def session(new=False):
    if not new and os.path.exists(SF): return open(SF).read().strip()
    sid,_=post({"jsonrpc":"2.0","id":0,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"cli","version":"1"}}})
    post({"jsonrpc":"2.0","method":"notifications/initialized"},sid)
    open(SF,"w").write(sid); return sid
def call(method, params, retry=True):
    sid=session()
    try: return post({"jsonrpc":"2.0","id":1,"method":method,"params":params},sid)[1]
    except urllib.error.HTTPError as e:
        if e.code in (404,400) and retry:
            session(True); return call(method,params,False)
        raise
if __name__=="__main__":
    if sys.argv[1]=="list":
        res=call("tools/list",{})
        for t in res["result"]["tools"]:
            print("##",t["name"],"-",t.get("description","")[:300].replace("\n"," "))
            if len(sys.argv)>2: print(json.dumps(t.get("inputSchema"))[:1500])
    else:
        name=sys.argv[1]; args=json.loads(open(sys.argv[2],encoding="utf-8").read()) if len(sys.argv)>2 else {}
        res=call("tools/call",{"name":_name,"arguments":args})
        if isinstance(res,dict) and "result" in res:
            for c in res["result"].get("content",[]):
                if c.get("type")=="text": print(c["text"][:20000])
                elif c.get("type")=="image":
                    import base64; p=os.path.join(os.path.dirname(__file__),"shot.png"); open(p,"wb").write(base64.b64decode(c["data"])); print("IMAGE ->",p)
            if res["result"].get("isError"): print("ISERROR")
        else: print(json.dumps(res)[:5000])

def tool(_name, **args):
    res=call("tools/call",{"name":_name,"arguments":args})
    if not (isinstance(res,dict) and "result" in res): return {"error":res}
    out=[]
    for c in res["result"].get("content",[]):
        if c.get("type")=="text":
            try: out.append(json.loads(c["text"]))
            except: out.append(c["text"])
        elif c.get("type")=="image": out.append({"image":c["data"]})
    r=out[0] if len(out)==1 else out
    if res["result"].get("isError"): return {"ISERROR":r}
    return r

DOC="tab-3"
def r(jsx, **kw):
    return tool("render", jsx=jsx, document_id=DOC, **kw)
def shot(id, name="shot", scale=1, maxEdge=1440):
    import base64
    res=tool("export_image", ids=[id], document_id=DOC, scale=scale, maxEdge=maxEdge)
    items = res if isinstance(res,list) else [res]
    for it in items:
        if isinstance(it,dict) and "image" in it:
            p=os.path.join(os.path.dirname(os.path.abspath(__file__)),name+".png"); open(p,"wb").write(base64.b64decode(it["image"])); return p
    return res
