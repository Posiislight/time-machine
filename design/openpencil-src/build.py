import sys, os, json, re, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import op
HERE = os.path.dirname(os.path.abspath(__file__))
PAGES = {"cover": "1576279038:7252", "ds": "1576279038:7296", "screens": "1576279038:7297"}
IDS = os.path.join(HERE, "ids.json")
PRE = lambda: open(os.path.join(HERE, "prelude.js"), encoding="utf-8").read() + "\n"

def load_ids():
    return json.load(open(IDS)) if os.path.exists(IDS) else {}

def idle(limit=120):
    t0 = time.time(); ok = 0
    time.sleep(1.5)
    while time.time() - t0 < limit and ok < 3:
        t = time.time(); op.tool("get_current_page", document_id=op.DOC)
        ok = ok + 1 if time.time() - t < 0.3 else 0
        time.sleep(1)

def render(jsx, **kw):
    idle()
    t = time.time()
    res = op.r(PRE() + jsx, **kw)
    if not isinstance(res, dict) or "id" not in res:
        raise SystemExit("FAILED " + json.dumps(res)[:3000])
    if res.get("warnings"): print("WARN", json.dumps(res["warnings"])[:1500])
    print(f"  rendered {res['name']} in {time.time()-t:.1f}s")
    return res

def find_slots(root):
    out = {}
    def walk(n):
        if n.get("name", "").startswith("slot:"): out[n["name"][5:]] = n["id"]
        for c in n.get("children", []) or []: walk(c)
    tree = op.tool("get_page_tree", document_id=op.DOC, root_id=root, node_types=["FRAME"])
    walk(tree.get("tree", tree))
    return out

def split(src):
    """File = shell JSX, then '//== slotname' sections."""
    parts = re.split(r'^//== *(\S+) *$', src, flags=re.M)
    shell = parts[0]; slots = {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}
    return shell, slots

def build(name, page, x, y, only=None, maxEdge=1440):
    src = open(os.path.join(HERE, name + ".jsx"), encoding="utf-8").read()
    shell, slots = split(src)
    ids = load_ids()
    if only:  # re-render one slot inside an existing screen
        sid = ids[name + ":" + only]
        res = render(slots[only], replace_id=sid, page_id=PAGES[page])
        ids[name + ":" + only] = res["id"]
    else:
        if name in ids:
            old = op.tool("get_bounds", id=ids[name], document_id=op.DOC)
            if isinstance(old, dict) and "x" in old: x, y = old["x"], old["y"]
            op.tool("delete_nodes", ids=[ids[name]], document_id=op.DOC)
        res = render(shell, x=x, y=y, page_id=PAGES[page])
        ids = {k: v for k, v in ids.items() if not k.startswith(name + ":")}
        ids[name] = res["id"]
        done = set()
        while True:
            found = {k: v for k, v in find_slots(res["id"]).items() if k in slots and k not in done}
            if not found: break
            for sname, sid in found.items():
                r2 = render(slots[sname], replace_id=sid, page_id=PAGES[page])
                ids[name + ":" + sname] = r2["id"]; done.add(sname)
        missing = set(slots) - done
        if missing: print("  missing slots", missing)
    json.dump(ids, open(IDS, "w"), indent=1)
    p = op.shot(ids[name], name, maxEdge=maxEdge)
    print(name, ids[name], p)

if __name__ == "__main__":
    a = sys.argv
    build(a[1], a[2], float(a[3]) if len(a) > 3 else 0, float(a[4]) if len(a) > 4 else 0,
          only=(a[5] if len(a) > 5 and a[5] != '-' else None), maxEdge=int(a[6]) if len(a) > 6 else 1440)
