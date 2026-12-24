import argparse
from .api import run


def main():
    p = argparse.ArgumentParser(prog="sindhuli-maps", description="Sindhuli maps by Charan Bhattarai")
    p.add_argument("--project", required=True)
    p.add_argument("--asset-root")
    p.add_argument("--out", default="output")
    a = p.parse_args()
    print("Saved to", run(a.project, a.asset_root, a.out))


if __name__ == "__main__":
    main()
