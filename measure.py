# Fetch and report the student page's raw and compressed sizes.
import argparse
import gzip
from urllib.request import urlopen


# Download the page for one room token and print its transfer size.
def measure_page(token, base_url):
    url = base_url.rstrip("/") + "/r/" + token
    with urlopen(url) as response:
        page = response.read()
    compressed = gzip.compress(page)
    print("Raw bytes: " + str(len(page)))
    print("Gzip bytes: " + str(len(compressed)))
    print("Under 5 KB budget: " + ("yes" if len(page) < 5120 else "no"))


# Read the token and optional base URL from command-line arguments.
def main():
    parser = argparse.ArgumentParser(description="Measure a student page response.")
    parser.add_argument("token", help="a room's secret token")
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    args = parser.parse_args()
    measure_page(args.token, args.base_url)


if __name__ == "__main__":
    main()
