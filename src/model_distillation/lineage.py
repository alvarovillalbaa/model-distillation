"""Accept preference data against pinned teacher and emission records."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import time

from . import bound


_REGISTRY_LIMIT = 64 * 1024
_EMISSIONS_LIMIT = 1024 * 1024
_REGISTRY_KEYS = {"teacher_id", "model", "revision", "license", "approved_for_distillation"}
_EMISSION_KEYS = {"event_id", "teacher_id", "teacher_sha256", "task_sha256", "generation_config_sha256",
                  "response_sha256", "generated_at"}


def _digest(value, label):
    if type(value) is not str or re.fullmatch("[0-9a-f]{64}", value) is None:
        raise ValueError(f"{label} must be a lowercase SHA-256 digest")
    return value


def _name(value, label):
    bound._text(value, label, nonempty=True)
    if len(value.encode("utf-8")) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ValueError(f"{label} must fit 256 UTF-8 bytes without control characters")
    return value


def _pinned(payload, expected, limit, label):
    _digest(expected, f"expected {label} digest")
    if type(payload) is not bytes or len(payload) > limit:
        raise ValueError(f"{label} must be bounded UTF-8 JSON bytes")
    if sha256(payload).hexdigest() != expected:
        raise ValueError(f"{label} differs from its independent pin")
    return bound.read_json(payload.decode("utf-8"), max_bytes=limit)


def _teachers(document):
    bound._keys(document, {"schema", "teachers"}, "teacher registry")
    rows = document["teachers"]
    if document["schema"] != "teacher-registry/v1" or type(rows) is not list or not 1 <= len(rows) <= 128:
        raise ValueError("expected teacher-registry/v1 with 1..128 teachers")
    teachers = {}
    for row in rows:
        bound._keys(row, _REGISTRY_KEYS, "teacher record")
        for name in ("teacher_id", "model", "revision", "license"):
            _name(row[name], name)
        if type(row["approved_for_distillation"]) is not bool:
            raise ValueError("registry eligibility must be a strict boolean")
        key = row["teacher_id"]
        if key in teachers:
            raise ValueError("duplicate teacher ID")
        teachers[key] = row, bound.json_sha256(row)
    return teachers


def _emissions(document, teachers):
    bound._keys(document, {"schema", "emissions"}, "teacher emissions")
    rows = document["emissions"]
    if document["schema"] != "teacher-emissions/v1" or type(rows) is not list or not 1 <= len(rows) <= 1024:
        raise ValueError("expected teacher-emissions/v1 with 1..1024 emissions")
    emissions = {}
    for row in rows:
        bound._keys(row, _EMISSION_KEYS, "emission record")
        event = _name(row["event_id"], "event ID")
        teacher = teachers.get(_name(row["teacher_id"], "emission teacher ID"))
        bound._integer(row["generated_at"], "generated_at")
        for field in ("teacher_sha256", "task_sha256", "generation_config_sha256", "response_sha256"):
            _digest(row[field], field)
        if teacher is None or teacher[1] != row["teacher_sha256"]:
            raise ValueError("emission does not bind a teacher record from the pinned registry")
        if event in emissions:
            raise ValueError("duplicate emission ID")
        emissions[event] = row
    return emissions


def _role(response, event_id, task_sha256, latest_time, teachers, emissions):
    emission = emissions.get(_name(event_id, "selected emission ID"))
    if emission is None:
        raise ValueError("selected emission is absent from the pinned ledger")
    teacher, teacher_sha256 = teachers[emission["teacher_id"]]
    if teacher["approved_for_distillation"] is not True or teacher["license"] != response["license"]:
        raise ValueError("response license or eligibility differs from the pinned teacher registry")
    if (emission["teacher_id"] != response["teacher_id"] or emission["task_sha256"] != task_sha256
            or emission["response_sha256"] != bound._raw_sha256(response["response"])):
        raise ValueError("emission does not bind the selected teacher response and full task")
    if emission["generated_at"] > latest_time:
        raise ValueError("emission time is after the selected acceptance boundary")
    return {"event_id": event_id, "event_sha256": bound.json_sha256(emission),
            "teacher_id": teacher["teacher_id"], "teacher_sha256": teacher_sha256,
            "model": teacher["model"], "revision": teacher["revision"], "license": teacher["license"],
            "generation_config_sha256": emission["generation_config_sha256"],
            "response_sha256": emission["response_sha256"]}


def accept_lineage_batch(examples, *, registry_bytes, expected_registry_sha256, emissions_bytes,
                         expected_emissions_sha256, policy, now):
    """Verify both teacher roles and the existing full-context acceptance rules."""
    teachers = _teachers(_pinned(registry_bytes, expected_registry_sha256, _REGISTRY_LIMIT, "teacher registry"))
    emissions = _emissions(
        _pinned(emissions_bytes, expected_emissions_sha256, _EMISSIONS_LIMIT, "emission ledger"), teachers,
    )
    examples = bound._bounded_owned(examples, bound.MAX_BATCH_BYTES)
    if type(examples) is not list or not 1 <= len(examples) <= bound.MAX_EXAMPLES:
        raise ValueError("A batch must contain 1..128 lineage examples")
    for row in examples:
        bound._keys(row, {"example", "chosen_event_id", "rejected_event_id"}, "lineage example")
    pairs = bound.accept_batch([row["example"] for row in examples], policy=policy, now=now)
    seen_comparisons = set()
    for row, pair in zip(examples, pairs, strict=True):
        if row["chosen_event_id"] == row["rejected_event_id"]:
            raise ValueError("chosen and rejected roles require distinct emissions")
        lineage = {"registry_sha256": expected_registry_sha256, "emissions_sha256": expected_emissions_sha256}
        for role, latest_time in (("chosen", pair["issued_at"]), ("rejected", now)):
            lineage[role] = _role(row["example"][role], row[f"{role}_event_id"], pair["task_sha256"],
                                  latest_time, teachers, emissions)
        comparison = frozenset((lineage["chosen"]["event_id"], lineage["rejected"]["event_id"]))
        if comparison in seen_comparisons:
            raise ValueError("the same two emissions can be compared only once per lineage batch")
        seen_comparisons.add(comparison)
        pair.update(schema="lineage-bound-preference/v1", teacher_lineage=lineage)
    return pairs


def verify_lineage_export(raw, examples, *, registry_bytes, expected_registry_sha256, emissions_bytes,
                          expected_emissions_sha256, policy, now):
    """Rebuild the selected batch and check every byte of an accepted JSONL export."""
    if type(raw) is not bytes or not raw:
        raise ValueError("expected nonempty lineage JSONL bytes")
    pairs = accept_lineage_batch(examples, registry_bytes=registry_bytes,
                                 expected_registry_sha256=expected_registry_sha256,
                                 emissions_bytes=emissions_bytes, expected_emissions_sha256=expected_emissions_sha256,
                                 policy=policy, now=now)
    bound._check_export_bytes(raw, pairs, selection="lineage")
    return pairs


def _read_pinned_transport(path, limit):
    with path.open("rb") as source:
        return source.read(limit + 1)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "policy", "registry", "emissions", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--registry-sha256", required=True)
    parser.add_argument("--emissions-sha256", required=True)
    parser.add_argument("--now", type=int, help="Caller-trusted Unix seconds for replay")
    args = parser.parse_args(argv)
    try:
        batch = bound._read_file(args.input, bound.MAX_BATCH_BYTES)
        bound._keys(batch, {"schema", "examples"}, "lineage batch")
        if batch["schema"] != "lineage-bound-preference-batch/v1":
            raise ValueError("unsupported lineage batch schema")
        policy = bound.policy_from_record(bound._read_file(args.policy, bound.MAX_REQUEST_BYTES))
        pairs = accept_lineage_batch(
            batch["examples"], registry_bytes=_read_pinned_transport(args.registry, _REGISTRY_LIMIT),
            expected_registry_sha256=args.registry_sha256,
            emissions_bytes=_read_pinned_transport(args.emissions, _EMISSIONS_LIMIT),
            expected_emissions_sha256=args.emissions_sha256, policy=policy,
            now=int(time.time()) if args.now is None else args.now,
        )
        bound._write_new_jsonl(args.output, pairs)
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.error(str(error))
    print(json.dumps({"schema": "lineage-bound-acceptance/v1", "accepted_pairs": len(pairs)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
