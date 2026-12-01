"""Create a short-lived lab token locally using JWT_SECRET from the environment."""

import argparse
import os
import time

import jwt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("subject", nargs="?", default="student-01")
    parser.add_argument("--expires-in", type=int, default=900, metavar="SECONDS")
    args = parser.parse_args()

    secret = os.environ.get("JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32 or not secret.strip():
        parser.error("Set JWT_SECRET to a secret of at least 32 bytes.")
    if not args.subject.strip():
        parser.error("subject must not be blank")

    now = int(time.time())
    print(
        jwt.encode(
            {"sub": args.subject, "iat": now, "exp": now + args.expires_in},
            secret,
            algorithm="HS256",
        )
    )


if __name__ == "__main__":
    main()
