import sys, subprocess, os, time, json
import op, build
name, page, x, y = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
title = None
for attempt in range(4):
    r = subprocess.run([sys.executable, "build.py", name, page, x, y], capture_output=True, text=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    print(r.stdout[-400:])
    if r.returncode == 0: break
    print("attempt", attempt, "failed:", (r.stdout + r.stderr)[-200:])
    time.sleep(10); build.idle(180)
    src = open(name + ".jsx", encoding="utf-8").read()
    import re
    ids = build.load_ids()
    tree = op.tool("get_page_tree", document_id=op.DOC, depth=1, page_id=build.PAGES[page])
    num = name[1:]
    stale = [c["id"] for c in tree["children"] if c["name"].startswith(num + " —") and c["id"] != ids.get(name)]
    if stale: op.tool("delete_nodes", ids=stale, document_id=op.DOC)
    op.tool("save_document", document_id=op.DOC)
    build.idle(180)
