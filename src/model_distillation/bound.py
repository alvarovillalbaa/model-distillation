"""Strict, context-bound preference acceptance over portable JSON evidence.

The decimal policy loads the installed decimal checker on demand. Evidence is
an unsigned assertion. Hashes and time checks do not authenticate execution or
provide durable replay protection. The caller owns the policy, clock and
pending-request registry.
"""

import argparse
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time

from .distillation import Task, TeacherResponse, _difficulty_as_float, _require_distinct_responses


CHECKER = "exact_match/v2"
DECIMAL_CHECKER = "decimal_tolerance/v1"
MAX_REQUEST_BYTES = 65536
MAX_BATCH_BYTES = 32 * 1024 * 1024
MAX_EXAMPLES = 128
TASK_KEYS = {"task_id", "domain", "prompt", "difficulty", "expected_answer"}
RESPONSE_KEYS = {"task_id", "teacher_id", "response", "license", "allowed_for_distillation"}
REQUEST_KEYS = {"schema", "request_id", "issued_at", "expires_at", "task", "candidate",
                "reference", "checker", "configuration"}
EVIDENCE_KEYS = {"schema", "request_id", "request_sha256", "task_sha256", "candidate_sha256",
                 "reference_sha256", "checker", "configuration_sha256", "completed_at", "accepted", "reason"}
_COMMON_POLICY_KEYS = {"schema", "expected_checker", "max_age_seconds", "max_request_lifetime_seconds"}


def _text(value, name, *, nonempty=False):
    if type(value) is not str:
        raise ValueError(f"{name} must be a native UTF-8 string")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{name} must be a native UTF-8 string") from exc
    if nonempty and not value.strip():
        raise ValueError(f"{name} must be nonempty")
    return value


def _owned(value, ancestors=None, depth=0):
    if depth > 64:
        raise ValueError("JSON nesting exceeds the consumer's bounded depth")
    kind = type(value)
    if value is None or kind in (bool, int):
        return value
    if kind is str:
        return _text(value, "JSON string")
    if kind is float:
        if not math.isfinite(value):
            raise ValueError("JSON numbers must be finite")
        return value
    if kind not in (list, dict):
        raise ValueError("Only native JSON values are accepted")
    ancestors = set() if ancestors is None else ancestors
    if id(value) in ancestors:
        raise ValueError("Cyclic JSON values are invalid")
    ancestors.add(id(value))
    try:
        if kind is list:
            return [_owned(item, ancestors, depth + 1) for item in value]
        return {_text(key, "JSON object key"): _owned(item, ancestors, depth + 1)
                for key, item in value.items()}
    finally:
        ancestors.remove(id(value))


def canonical_json(value):
    """Independent implementation of the versioned native-JSON wire encoding."""
    try:
        return json.dumps(_owned(value), sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, allow_nan=False)
    except (OverflowError, RecursionError) as exc:
        raise ValueError("JSON value exceeds the supported representation") from exc


def json_sha256(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _raw_sha256(value):
    return hashlib.sha256(_text(value, "hash input").encode("utf-8")).hexdigest()


def _bounded_owned(value, limit=MAX_REQUEST_BYTES):
    serialized = canonical_json(value)
    if len(serialized.encode("utf-8")) > limit:
        raise ValueError("Record exceeds its canonical UTF-8 byte limit")
    return json.loads(serialized)


def _unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON object keys are invalid")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Nonfinite JSON constants are invalid")


def _transport_float(token):
    value = float(token)
    if value == 0.0 and any(digit in "123456789" for digit in token.lower().partition("e")[0]):
        raise ValueError("JSON number underflows to zero")
    return value


def read_json(text, *, max_bytes=MAX_BATCH_BYTES):
    """Reject duplicate keys, nonfinite numbers and non-native/deep JSON."""
    _text(text, "JSON transport")
    if len(text.encode("utf-8")) > max_bytes:
        raise ValueError("JSON transport exceeds its byte limit")
    try:
        value = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant,
                           parse_float=_transport_float)
        return _bounded_owned(value, max_bytes)
    except (RecursionError, OverflowError) as exc:
        raise ValueError("Invalid bounded JSON transport") from exc


def _keys(value, expected, name):
    if type(value) is not dict or set(value) != expected:
        raise ValueError(f"{name} has missing or unknown fields")


def _integer(value, name, *, positive=False):
    if type(value) is not int or value < (1 if positive else 0):
        raise ValueError(f"{name} must be a native {'positive' if positive else 'nonnegative'} integer")
    return value


def _normalization(value):
    if type(value) is not str or value not in ("strip", "identity"):
        raise ValueError("normalization must be 'strip' or 'identity'")
    return value


@dataclass(frozen=True)
class BoundPolicy:
    expected_checker: str = CHECKER
    normalization: str = "strip"
    max_age_seconds: int = 300
    max_request_lifetime_seconds: int = 600

    def __post_init__(self):
        if type(self.expected_checker) is not str or self.expected_checker != CHECKER:
            raise ValueError("This consumer supports exact_match/v2 only")
        _normalization(self.normalization)
        _integer(self.max_age_seconds, "max_age_seconds")
        _integer(self.max_request_lifetime_seconds, "max_request_lifetime_seconds", positive=True)


@dataclass(frozen=True)
class ExactMatchContrastPolicy(BoundPolicy):
    """Require the rejected response to fail the same exact-match comparison."""


def _decimal_support():
    try:
        import verification_runtime.decimal_tolerance as decimal_tolerance
    except ModuleNotFoundError as exc:
        if exc.name != "verification_runtime.decimal_tolerance":
            raise
        raise ValueError("Decimal contrast requires Verification Runtime with decimal tolerance support") from exc
    return decimal_tolerance


@dataclass(frozen=True)
class DecimalToleranceContrastPolicy:
    """Require a valid decimal on each side of a trusted tolerance boundary."""

    absolute: str
    relative: str
    expected_checker: str = DECIMAL_CHECKER
    max_age_seconds: int = 300
    max_request_lifetime_seconds: int = 600

    def __post_init__(self):
        if type(self.expected_checker) is not str or self.expected_checker != DECIMAL_CHECKER:
            raise ValueError("Decimal contrast requires checker decimal_tolerance/v1")
        _decimal_support().parse_tolerances({"absolute": self.absolute, "relative": self.relative})
        _integer(self.max_age_seconds, "max_age_seconds")
        _integer(self.max_request_lifetime_seconds, "max_request_lifetime_seconds", positive=True)


_POLICIES = {
    "bound-verification-policy/v1": (BoundPolicy, _COMMON_POLICY_KEYS | {"normalization"}),
    "exact-match-contrast-policy/v1": (ExactMatchContrastPolicy, _COMMON_POLICY_KEYS | {"normalization"}),
    "decimal-tolerance-contrast-policy/v1": (
        DecimalToleranceContrastPolicy, _COMMON_POLICY_KEYS | {"absolute", "relative"},
    ),
}


def policy_from_record(record):
    record = _bounded_owned(record)
    schema = record.get("schema") if type(record) is dict else None
    if type(schema) is not str or schema not in _POLICIES:
        raise ValueError("Unsupported trusted policy schema")
    policy_type, keys = _POLICIES[schema]
    _keys(record, keys, "trusted policy")
    return policy_type(**{key: record[key] for key in keys if key != "schema"})


def _task_record(task):
    if type(task) is not Task:
        raise ValueError("task must be the declared Task type")
    difficulty = task.difficulty
    if type(difficulty) not in (int, float):
        raise ValueError("Task difficulty must be a finite number, not bool")
    difficulty = _difficulty_as_float(difficulty)
    if not math.isfinite(difficulty):
        raise ValueError("Task difficulty must be finite")
    reference = task.expected_answer
    if reference is not None:
        _text(reference, "expected_answer")
    return {"task_id": _text(task.task_id, "task_id", nonempty=True),
            "domain": _text(task.domain, "domain"), "prompt": _text(task.prompt, "prompt"),
            "difficulty": difficulty, "expected_answer": reference}


def _response_record(response):
    if type(response) is not TeacherResponse:
        raise ValueError("response must be the declared TeacherResponse type")
    if type(response.allowed_for_distillation) is not bool:
        raise ValueError("Teacher eligibility must be a strict boolean")
    result = {"task_id": _text(response.task_id, "response task_id", nonempty=True),
              "teacher_id": _text(response.teacher_id, "teacher_id", nonempty=True),
              "response": _text(response.response, "response"),
              "license": _text(response.license, "license"),
              "allowed_for_distillation": response.allowed_for_distillation}
    return _bounded_owned(result)


def _request_id(value):
    _text(value, "request_id", nonempty=True)
    if len(value.encode("utf-8")) > 256:
        raise ValueError("request_id exceeds 256 UTF-8 bytes")
    return value


def create_verification_request(task, chosen, *, request_id, issued_at, expires_at, normalization):
    return _create_request(task, chosen, request_id=request_id, issued_at=issued_at, expires_at=expires_at,
                           checker=CHECKER, configuration={"normalization": _normalization(normalization)})


def create_decimal_verification_request(task, chosen, *, request_id, issued_at, expires_at, absolute, relative):
    """Create a bound decimal request with explicit absolute and relative tolerances."""
    config = {"absolute": absolute, "relative": relative}
    request = _create_request(task, chosen, request_id=request_id, issued_at=issued_at, expires_at=expires_at,
                              checker=DECIMAL_CHECKER, configuration=config)
    _decimal_support().DecimalComparison(request["reference"], request["configuration"])
    return request


def _create_request(task, chosen, *, request_id, issued_at, expires_at, checker, configuration):
    task_record = _task_record(task)
    chosen_record = _response_record(chosen)
    if chosen_record["task_id"] != task_record["task_id"]:
        raise ValueError("Chosen response must belong to the task")
    _integer(issued_at, "issued_at")
    _integer(expires_at, "expires_at")
    if expires_at <= issued_at:
        raise ValueError("expires_at must be after issued_at")
    return _bounded_owned({
        "schema": "verification-request/v1", "request_id": _request_id(request_id),
        "issued_at": issued_at, "expires_at": expires_at, "task": task_record,
        "candidate": chosen_record["response"], "reference": task_record["expected_answer"],
        "checker": checker, "configuration": configuration,
    })


def _validate_request(request):
    request = _bounded_owned(request)
    _keys(request, REQUEST_KEYS, "verification request")
    if request["schema"] != "verification-request/v1" or request["checker"] not in (CHECKER, DECIMAL_CHECKER):
        raise ValueError("Unsupported request schema or checker")
    _request_id(request["request_id"])
    _integer(request["issued_at"], "issued_at")
    _integer(request["expires_at"], "expires_at")
    if request["expires_at"] <= request["issued_at"]:
        raise ValueError("Invalid request lifetime")
    _keys(request["task"], TASK_KEYS, "request task")
    _task_record(Task(**request["task"]))
    _text(request["candidate"], "candidate")
    if request["reference"] is not None:
        _text(request["reference"], "reference")
    if request["checker"] == CHECKER:
        _keys(request["configuration"], {"normalization"}, "request configuration")
        _normalization(request["configuration"]["normalization"])
    return request


def _validate_evidence(evidence):
    evidence = _bounded_owned(evidence)
    _keys(evidence, EVIDENCE_KEYS, "verification evidence")
    if evidence["schema"] != "verification-evidence/v1":
        raise ValueError("Unsupported evidence schema")
    _request_id(evidence["request_id"])
    _text(evidence["checker"], "evidence checker")
    _text(evidence["reason"], "evidence reason")
    _integer(evidence["completed_at"], "completed_at")
    if type(evidence["accepted"]) is not bool:
        raise ValueError("Evidence accepted must be a strict boolean")
    for name in ("request_sha256", "task_sha256", "candidate_sha256", "reference_sha256", "configuration_sha256"):
        value = evidence[name]
        if name == "reference_sha256" and value is None:
            continue
        if type(value) is not str or re.fullmatch("[0-9a-f]{64}", value) is None:
            raise ValueError(f"{name} must be a lowercase SHA-256 digest")
    return evidence


def _check_decimal_contrast(request, reason, rejected):
    comparison = _decimal_support().DecimalComparison(request["reference"], request["configuration"])
    accepted, expected_reason = comparison.compare(request["candidate"])
    if not accepted:
        raise ValueError("Accepted verdict differs from the decimal tolerance rule")
    if reason != expected_reason:
        raise ValueError("Accepted diagnostic differs from the decimal tolerance rule")
    _require_distinct_responses(request["candidate"], rejected)
    accepted, rejected_reason = comparison.compare(rejected)
    if accepted:
        raise ValueError("Rejected response is inside the trusted decimal tolerance")
    if rejected_reason != "outside_tolerance":
        raise ValueError("Rejected response must be a valid decimal")


def _check_exact_contrast(request, reason, rejected, policy):
    normalize = str.strip if policy.normalization == "strip" else (lambda text: text)
    reference = normalize(request["reference"])
    if normalize(request["candidate"]) != reference:
        raise ValueError("Accepted verdict differs from the exact-match rule")
    if reason != "matched expected answer":
        raise ValueError("Accepted diagnostic differs from the exact-match rule")
    _require_distinct_responses(request["candidate"], rejected)
    if type(policy) is ExactMatchContrastPolicy and normalize(rejected) == reference:
        raise ValueError("Rejected response matches the expected answer under the trusted exact-match rule")


def build_bound_preference_pair(task, chosen, rejected, request, evidence, *, policy, now):
    """Accept only an exact pending context under a separately supplied policy."""
    if type(policy) not in (BoundPolicy, ExactMatchContrastPolicy, DecimalToleranceContrastPolicy):
        raise ValueError("Provide a separate trusted BoundPolicy")
    _integer(now, "trusted now")
    task_record = _task_record(task)
    chosen_record, rejected_record = _response_record(chosen), _response_record(rejected)
    if any(row["task_id"] != task_record["task_id"] for row in (chosen_record, rejected_record)):
        raise ValueError("Both responses must belong to the current task")
    if not all(row["allowed_for_distillation"] is True for row in (chosen_record, rejected_record)):
        raise ValueError("Both teacher responses must be eligible for distillation")
    request, evidence = _validate_request(request), _validate_evidence(evidence)
    decimal = type(policy) is DecimalToleranceContrastPolicy
    configuration = ({"absolute": policy.absolute, "relative": policy.relative} if decimal else
                     {"normalization": policy.normalization})
    expected_request = _create_request(
        task, chosen, request_id=request["request_id"], issued_at=request["issued_at"],
        expires_at=request["expires_at"], checker=policy.expected_checker, configuration=configuration,
    )
    if canonical_json(request) != canonical_json(expected_request):
        raise ValueError("Pending request differs from the full current task, response or trusted configuration")
    if task_record["expected_answer"] is None:
        raise ValueError("A verified preference requires an explicit reference")
    expected = {"request_id": request["request_id"], "request_sha256": json_sha256(request),
                "task_sha256": json_sha256(task_record), "candidate_sha256": _raw_sha256(chosen_record["response"]),
                "reference_sha256": _raw_sha256(task_record["expected_answer"]),
                "checker": policy.expected_checker, "configuration_sha256": json_sha256(request["configuration"])}
    if any(evidence[name] != value for name, value in expected.items()):
        raise ValueError("Evidence does not bind the pending request and current verification context")
    issued, completed, expires = request["issued_at"], evidence["completed_at"], request["expires_at"]
    if not issued <= completed <= now <= expires:
        raise ValueError("Evidence or trusted now is outside the pending request window")
    if now - completed > policy.max_age_seconds:
        raise ValueError("Verification evidence is stale under the trusted policy")
    if expires - issued > policy.max_request_lifetime_seconds:
        raise ValueError("Request lifetime exceeds the trusted policy")
    if evidence["accepted"] is not True:
        raise ValueError("Verification evidence must be accepted before constructing a pair")
    if decimal:
        _check_decimal_contrast(request, evidence["reason"], rejected_record["response"])
    else:
        _check_exact_contrast(request, evidence["reason"], rejected_record["response"], policy)
    return {"schema": "bound-preference/v1", "task_id": task_record["task_id"],
            "chosen": chosen_record["response"], "rejected": rejected_record["response"],
            "source": f"{chosen_record['teacher_id']}_over_{rejected_record['teacher_id']}",
            **expected, "evidence_sha256": json_sha256(evidence), "issued_at": issued,
            "verified_at": completed, "accepted_at": now}


def accept_batch(examples, *, policy, now):
    """Validate the complete batch; request-digest replay rejection is batch-local."""
    if type(examples) is not list or not 1 <= len(examples) <= MAX_EXAMPLES:
        raise ValueError("A batch must contain 1..128 examples")
    pairs, seen = [], set()
    for example in examples:
        example = _bounded_owned(example, MAX_BATCH_BYTES)
        _keys(example, {"task", "chosen", "rejected", "request", "evidence"}, "batch example")
        _keys(example["task"], TASK_KEYS, "current task")
        for field in ("chosen", "rejected"):
            _keys(example[field], RESPONSE_KEYS, field)
        pair = build_bound_preference_pair(
            Task(**example["task"]), TeacherResponse(**example["chosen"]),
            TeacherResponse(**example["rejected"]), example["request"], example["evidence"],
            policy=policy, now=now,
        )
        if pair["request_sha256"] in seen:
            raise ValueError("A verification request cannot be accepted twice in one batch")
        seen.add(pair["request_sha256"])
        pairs.append(pair)
    return pairs


def _check_export_bytes(raw, pairs, *, selection):
    mismatch = f"accepted export differs from the selected {selection} batch"
    offset = 0
    for pair in pairs:
        encoded = (canonical_json(pair) + "\n").encode("utf-8")
        if not raw.startswith(encoded, offset):
            raise ValueError(mismatch)
        offset += len(encoded)
    if offset != len(raw):
        raise ValueError(mismatch)


def verify_bound_export(raw, examples, *, policy, now):
    """Replay selected verification evidence and match each canonical JSONL row."""
    if type(raw) is not bytes or not raw:
        raise ValueError("expected nonempty bound preference JSONL bytes")
    pairs = accept_batch(examples, policy=policy, now=now)
    _check_export_bytes(raw, pairs, selection="bound preference")
    return pairs


def _read_file(path, limit):
    with Path(path).open("rb") as handle:
        payload = handle.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("Input file exceeds its bounded transport size")
    return read_json(payload.decode("utf-8"), max_bytes=limit)


def _write_new_jsonl(output, pairs):
    output = Path(output)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=output.parent,
                                         prefix=".bound-preference-", suffix=".tmp", delete=False) as handle:
            temporary = Path(handle.name)
            for pair in pairs:
                handle.write(canonical_json(pair) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        # Atomic no-clobber publication on the same filesystem; never replace.
        os.link(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--policy", type=Path, required=True, help="Separate caller-trusted policy JSON")
    parser.add_argument("--output", type=Path, required=True, help="New JSONL dataset path")
    parser.add_argument("--now", type=int, help="Caller-trusted Unix seconds; defaults to the local clock")
    args = parser.parse_args(argv)
    try:
        policy = policy_from_record(_read_file(args.policy, MAX_REQUEST_BYTES))
        batch = _read_file(args.input, MAX_BATCH_BYTES)
        _keys(batch, {"schema", "examples"}, "preference batch")
        if batch["schema"] != "bound-preference-batch/v1":
            raise ValueError("Unsupported preference batch schema")
        pairs = accept_batch(batch["examples"], policy=policy,
                             now=int(time.time()) if args.now is None else args.now)
        _write_new_jsonl(args.output, pairs)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"schema": "bound-preference-acceptance/v1", "accepted_pairs": len(pairs)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
