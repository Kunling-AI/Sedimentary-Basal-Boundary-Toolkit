"""CLI argument parsing and local server lifecycle."""
import argparse
import os
from pathlib import Path
from http.server import ThreadingHTTPServer
from toolkit_config import PROJECT_ROOT, DEFAULT_PORT
from services.state import State
from .handler import Handler

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=DEFAULT_PORT)
    parser.add_argument('--data-dir',type=Path,default=PROJECT_ROOT/'runtime')
    args=parser.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler); server.state=State(args.data_dir)
    # An in-place local service reload can keep already-open review forms valid.
    resumed_token=os.environ.pop('SEDIMENT_RELOAD_SESSION_TOKEN',None)
    if resumed_token and len(resumed_token)==32 and all(c.isascii() and (c.isalnum() or c in '_-') for c in resumed_token):
        server.state.token=resumed_token
    print(f'http://127.0.0.1:{server.server_port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.state.close();server.server_close()
