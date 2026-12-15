"""CLI argument parsing and local server lifecycle."""
import argparse
import errno
import os
import threading
import webbrowser
from pathlib import Path
from http.server import ThreadingHTTPServer
from toolkit_config import PROJECT_ROOT, DEFAULT_PORT
from services.state import State
from .handler import Handler

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=DEFAULT_PORT)
    parser.add_argument('--data-dir',type=Path,default=PROJECT_ROOT/'runtime')
    parser.add_argument('--auto-port',action='store_true',help='Try the next nine ports if the selected port is busy')
    parser.add_argument('--open-browser',action='store_true')
    args=parser.parse_args()
    if not 0 <= args.port <= 65535:parser.error('Port must be between 0 and 65535.')
    for offset in range(10 if args.auto_port and args.port else 1):
        port=args.port+offset
        if port>65535:raise ValueError('No available port in the requested range.')
        try:
            server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
            break
        except OSError as error:
            if error.errno not in {errno.EADDRINUSE, errno.EACCES} or offset==9 or not args.auto_port:raise
    server.state=State(args.data_dir)
    # An in-place local service reload can keep already-open review forms valid.
    resumed_token=os.environ.pop('SEDIMENT_RELOAD_SESSION_TOKEN',None)
    if resumed_token and len(resumed_token)==32 and all(c.isascii() and (c.isalnum() or c in '_-') for c in resumed_token):
        server.state.token=resumed_token
    if args.open_browser:
        threading.Thread(target=webbrowser.open,args=(f'http://127.0.0.1:{server.server_port}',),daemon=True).start()
    print(f'http://127.0.0.1:{server.server_port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        server.state.close();server.server_close()
