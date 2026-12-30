"""Create a synthetic request; verification and acceptance are separate operations."""

import argparse
import time
import uuid

from model_distillation import Task, TeacherResponse
from model_distillation.bound import canonical_json, create_verification_request


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issued-at", type=int, default=None)
    parser.add_argument("--request-id", default=None)
    args = parser.parse_args(argv)
    issued = int(time.time()) if args.issued_at is None else args.issued_at
    task = Task("demo-math-1", "math", "2+2?", 0.1, "4")
    chosen = TeacherResponse("demo-math-1", "authored-teacher", " 4\n", "MIT", True)
    request = create_verification_request(
        task, chosen, request_id=args.request_id or uuid.uuid4().hex,
        issued_at=issued, expires_at=issued + 60, normalization="strip",
    )
    print(canonical_json(request))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
