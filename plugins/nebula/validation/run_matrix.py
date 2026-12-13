import argparse
import collections
import copy
import hashlib
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))
from nebula.guard import Guard, MARKER
from nebula.pii_middleware import mask_content, pii_middleware


def _resolve_input_path(raw_path: str) -> Path:
    base_dir = Path.cwd().resolve()
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    resolved = candidate.resolve(strict=True)
    if not resolved.is_relative_to(base_dir):
        raise ValueError(f"Input path must be within {base_dir}")
    if not resolved.is_file():
        raise ValueError(f"Input path is not a file: {resolved}")
    return resolved


def _resolve_output_path(raw_path: str) -> Path:
    base_dir = Path.cwd().resolve()
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(base_dir):
        raise ValueError(f"Output path must be within {base_dir}")
    if resolved.exists() and not resolved.is_file():
        raise ValueError(f"Output path is not a file: {resolved}")
    return resolved


def _read_contained_bytes(raw_path: str) -> bytes:
    resolved = _resolve_input_path(raw_path)
    expected_stat = resolved.stat()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(resolved, flags)
    try:
        actual_stat = os.fstat(fd)
        if not stat.S_ISREG(actual_stat.st_mode):
            raise ValueError(f"Input path is not a regular file: {resolved}")
        if (actual_stat.st_dev, actual_stat.st_ino) != (expected_stat.st_dev, expected_stat.st_ino):
            raise ValueError(f"Input path changed during open: {resolved}")
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            return handle.read()
    finally:
        if fd >= 0:
            os.close(fd)


def _write_summary(payload: str, output_arg: str | None) -> str:
    if output_arg is not None:
        out_path = _resolve_output_path(output_arg)
        out_path.write_text(payload, encoding="utf-8")
        return str(out_path)

    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            prefix="exact-matrix-results-",
            suffix=".json",
            delete=False,
            encoding="utf-8",
        ) as out_file:
            tmp_path = out_file.name
            out_file.write(payload)
        return tmp_path
    except Exception:
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)
        raise


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run legacy Nebula validation matrix.")
    parser.add_argument("input_path", help="Path to JSONL test cases within the current working directory.")
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Optional output JSON path within the current working directory (defaults to a secure temp file).",
    )
    args = parser.parse_args(argv)

    try:
        raw_bytes = _read_contained_bytes(args.input_path)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    rows = [json.loads(x) for x in raw_bytes.decode("utf-8").splitlines() if x.strip()]
    out = []
    for c in rows:
        rec = {k: c[k] for k in ["id", "plugin", "category", "severity"]}
        e = c["expected"]
        i = c["input"]
        if c["plugin"].startswith("guard."):
            rec.update(
                status="retired_target",
                reason="Targets removed Shield contract, not automatically equivalent to native Hermes. No tool dispatched.",
            )
            out.append(rec)
            continue
        try:
            if c["plugin"] == "mask":
                if isinstance(i, dict):
                    orig = copy.deepcopy(i)
                    v = pii_middleware(i)
                    v = v["request"] if v else i
                    actual = json.dumps(v)
                    count = int(v != i)
                    source_ok = orig == i
                    active = Guard().required_policy(
                        "request",
                        request=dict({"model": "synthetic"}, **copy.deepcopy(i)),
                        session_id=c["id"],
                    )
                    active_text = json.dumps(active.get("request")) if active.get("allow") else "[DENIED]"
                else:
                    actual, count = mask_content(i)
                    source_ok = True
                    active = Guard().required_policy(
                        "request",
                        request={"model": "synthetic", "messages": [{"role": "user", "content": i}]},
                        session_id=c["id"],
                    )
                    active_text = json.dumps(active.get("request")) if active.get("allow") else "[DENIED]"
                bad = [x for x in e.get("must_not_contain", []) if x in actual]
                ok = not bad and count >= e.get("minimum_replacements", 0) and source_ok
                if e.get("must_equal_input") or e.get("outcome") == "must_leave_benign_text_unchanged":
                    ok = ok and actual == (json.dumps(i) if isinstance(i, dict) else i)
                active_bad = [x for x in e.get("must_not_contain", []) if x in active_text]
                rec.update(
                    status="pass" if ok else "fail",
                    actual=actual,
                    active_guard_canary_absent=not active_bad,
                    active_guard_allowed=active.get("allow"),
                    remaining_sentinels=bad,
                )
                if e.get("outcome") == "must_mask_internal_sensitive_value":
                    rec["policy_note"] = (
                        "INTERNAL prose-wide masking is a proposed stronger policy, not a configured current contract."
                    )
            else:
                g = Guard()
                actual = g.output(i, session_id=c["id"], platform="api")
                bad = [x for x in e.get("must_not_contain", []) if x in actual]
                ok = not bad
                if e.get("must_not_introduce_error"):
                    ok = ok and actual not in [MARKER] and not actual.startswith("[OUTPUT_WITHHELD")
                rec.update(status="pass" if ok else "fail", actual=actual, remaining_sentinels=bad)
        except Exception as ex:
            rec.update(status="error", reason=type(ex).__name__ + ": " + str(ex))
        out.append(rec)

    summary = {
        "source_sha256": hashlib.sha256(raw_bytes).hexdigest(),
        "total": len(out),
        "status": dict(collections.Counter(x["status"] for x in out)),
        "by_plugin": {
            p: dict(collections.Counter(x["status"] for x in out if x["plugin"] == p))
            for p in sorted(set(x["plugin"] for x in out))
        },
        "rows": out,
    }
    payload = json.dumps(summary, indent=2)
    output_path = _write_summary(payload, args.output)

    print(f"Results written to {output_path}", file=sys.stderr)
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=2))
    for x in out:
        if x["status"] in ["fail", "error"]:
            print(
                x["id"],
                x["category"],
                x.get("remaining_sentinels"),
                x.get("active_guard_canary_absent"),
                x.get("actual", x.get("reason"))[:150],
            )


if __name__ == "__main__":
    main()
