"""Run the independent deterministic/model routing service without the Studio UI."""
from pathlib import Path
import argparse
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from lion_studio.routing_broker import create_broker_server


def main():
    parser = argparse.ArgumentParser(description="LION independent routing broker")
    parser.add_argument("--workspace", default=str(Path(__file__).resolve().parent / "workspace"))
    parser.add_argument("--port", type=int, default=18866)
    parser.add_argument("--token-file")
    args = parser.parse_args()
    server = create_broker_server(args.workspace, args.port, args.token_file)
    print("LION broker http://127.0.0.1:" + str(server.server_port), flush=True)
    print("Token file: " + str(server.token_file.resolve()), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
