"""Generate bounded demo traffic for the Lab 3 RED dashboard."""

import argparse
import math
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


MAX_IN_FLIGHT = 8
REQUEST_TIMEOUT = 5


def positive_number(value):
    try:
        number = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a positive finite number") from error
    if not math.isfinite(number) or number <= 0:
        raise argparse.ArgumentTypeError("must be a positive finite number")
    return number


def nonnegative_integer(value):
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("must be a nonnegative integer") from error
    if number < 0:
        raise argparse.ArgumentTypeError("must be a nonnegative integer")
    return number


def base_url(value):
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and parsed.port != 0
            and parsed.username is None
            and parsed.password is None
            and not parsed.query
            and not parsed.fragment
            and not any(character.isspace() for character in value)
        )
    except ValueError:
        valid = False
    if not valid:
        raise argparse.ArgumentTypeError(
            "use an HTTP(S) base URL without credentials, query or fragment"
        )
    return value.rstrip("/")


def request_once(url, path, method):
    data = b"{}" if method == "POST" else None
    request = Request(
        url + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            response.read(1024)
            return str(response.status)
    except HTTPError as error:
        error.close()
        return str(error.code)
    except (URLError, OSError, ValueError):
        return "ERROR"


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", type=base_url, default="http://127.0.0.1:8001")
    parser.add_argument(
        "--duration", type=positive_number, default=60, metavar="SECONDS",
        help="scheduling duration, up to 86400 seconds",
    )
    parser.add_argument(
        "--rps", type=positive_number, default=5,
        help="target requests per second, up to 1000",
    )
    parser.add_argument(
        "--error-every", type=nonnegative_integer, default=10, metavar="N",
        help="send every Nth request to /demo/error; 0 disables",
    )
    parser.add_argument(
        "--slow-every", type=nonnegative_integer, default=5, metavar="N",
        help="send every Nth request to /demo/slow; 0 disables",
    )
    args = parser.parse_args()
    if args.duration > 86400:
        parser.error("--duration must not exceed 86400 seconds")
    if args.rps > 1000:
        parser.error("--rps must not exceed 1000")
    return args


def main():
    args = parse_args()
    counts = Counter()
    pending = set()
    submitted = 0
    skipped = 0
    interrupted = False
    started = time.monotonic()
    deadline = started + args.duration
    next_request = started
    interval = 1 / args.rps

    print(
        f"Target: {args.rps:g} requests/s for {args.duration:g}s; "
        f"at most {MAX_IN_FLIGHT} concurrent requests."
    )
    with ThreadPoolExecutor(max_workers=MAX_IN_FLIGHT) as executor:
        try:
            while True:
                now = time.monotonic()
                if now >= deadline:
                    break
                if now < next_request:
                    time.sleep(min(next_request - now, deadline - now))
                    continue

                finished = [future for future in pending if future.done()]
                for future in finished:
                    counts[future.result()] += 1
                    pending.remove(future)

                if len(pending) >= MAX_IN_FLIGHT:
                    skipped += 1
                else:
                    submitted += 1
                    if args.error_every and submitted % args.error_every == 0:
                        path, method = "/demo/error", "GET"
                    elif args.slow_every and submitted % args.slow_every == 0:
                        path, method = "/demo/slow", "GET"
                    else:
                        path, method = "/orders", "POST"
                    pending.add(executor.submit(request_once, args.url, path, method))
                next_request += interval
        except KeyboardInterrupt:
            interrupted = True
            print("Stopping; waiting for in-flight requests.")

        for future in as_completed(pending):
            counts[future.result()] += 1

    elapsed = time.monotonic() - started
    completed = sum(counts.values())
    print(f"Completed: {completed} in {elapsed:.1f}s ({completed / elapsed:.2f} requests/s).")
    statuses = ", ".join(f"{status}={count}" for status, count in sorted(counts.items()))
    print("Statuses: " + (statuses or "none"))
    if skipped:
        print(f"Skipped {skipped} scheduled requests while all {MAX_IN_FLIGHT} slots were busy.")
    return 130 if interrupted else int(completed > 0 and counts["ERROR"] == completed)


if __name__ == "__main__":
    raise SystemExit(main())
