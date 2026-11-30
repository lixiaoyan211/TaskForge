"""Launch the current UI on a separate port without replacing an existing server."""
import argparse
import os

from dotenv import load_dotenv

from agentloop.runtime import AgentLoop
from agentloop.ui import build_ui


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", default=os.getenv("AGENTLOOP_HOME", ".agentloop"))
    parser.add_argument("--port", type=int, default=7861)
    args = parser.parse_args()
    build_ui(AgentLoop(args.home)).launch(server_name="127.0.0.1", server_port=args.port,
                                        share=False, show_error=True)


if __name__ == "__main__":
    main()
