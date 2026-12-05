# Fetch a student page and report its transfer size and runtime dependencies.
import argparse
import gzip
from pathlib import Path
from urllib.request import urlopen


# Download the page and print its raw, compressed, and dependency measurements.
def measure_page(token, base_url):
    url = base_url.rstrip("/") + "/r/" + token
    with urlopen(url) as response:
        page = response.read()
    compressed = gzip.compress(page)
    requirement_file = Path(__file__).resolve().parent / "requirements.txt"
    dependencies = [
        line.strip()
        for line in requirement_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    names = [dependency.split("==", 1)[0] for dependency in dependencies]
    print("Raw bytes: " + str(len(page)))
    print("Gzip bytes: " + str(len(compressed)))
    print("Under 5 KB budget: " + ("yes" if len(page) < 5120 else "no"))
    print("Runtime dependencies: " + str(len(names)) + " (" + ", ".join(names) + ")")


# Read the token and optional base URL from command-line arguments.
def main():
    parser = argparse.ArgumentParser(description="Measure a student page response.")
    parser.add_argument("token", help="a room's secret token")
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    measure_page(args.token, args.base_url)


if __name__ == "__main__":
    main()
