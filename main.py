import os

import uvicorn

from gateway.config import load_config

if __name__ == "__main__":
    cfg = load_config(os.environ.get("GATEWAY_CONFIG", "config.json"))
    uvicorn.run("gateway.app:app", host=cfg.server.host, port=cfg.server.port)
