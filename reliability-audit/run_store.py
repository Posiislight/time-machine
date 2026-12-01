import os, sys
sys.path.insert(0, r'C:\Users\adele\time-machine')
from store.app import make_server
from store.model import Store
srv = make_server(Store(os.environ['STORE_DATA']), os.environ['STORE_ADMIN_TOKEN'], host='127.0.0.1', port=int(os.environ.get('QA_STORE_PORT', 8870)))
print('qa store on 127.0.0.1:8870', flush=True); srv.serve_forever()
