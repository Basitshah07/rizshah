import os

from .app import run_dev_server

if __name__ == "__main__":
    run_dev_server(host=os.environ.get("RIZSHAH_HOST", "127.0.0.1"),
                   port=int(os.environ.get("RIZSHAH_PORT", "8765")))
