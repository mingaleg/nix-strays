import json
import os

import uvicorn

from .app import create_app
from .store import Place, Store


def main() -> None:
    with open(os.environ["NIX_STRAYS_COLLECTOR_CONFIG"]) as f:
        config = json.load(f)
    places = [Place(p["name"], frozenset(p["hosts"])) for p in config["places"]]
    app = create_app(Store(config["db"], places), config["staticDir"])
    uvicorn.run(app, host=config["listenAddress"], port=config["listenPort"], log_level="info")


if __name__ == "__main__":
    main()
