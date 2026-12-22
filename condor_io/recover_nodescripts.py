#!/usr/bin/env python3
"""Recover missing production scripts for held gemc jobs on the submit node.

Run without options to preview all affected submissions. Use --submission 12287
to limit the scan and --apply to create missing files. Existing files, MySQL
records and queue state are never changed. Review any missing inputs before
releasing jobs separately.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from db_io.database import Database


def held_submissions(submission=None):
    constraint = ('Owner == "gemc" && JobStatus == 5 && HoldReasonCode == 13 '
                  '&& HoldReasonSubCode == 2 && regexp("/nodescript[.]sh:", HoldReason)')
    result = subprocess.run(
        ["condor_q", "-constraint", constraint, "-json", "-attributes", "ClusterId,Iwd"],
        check=True, stdout=subprocess.PIPE, universal_newlines=True,
    )
    counts = Counter()
    for ad in json.loads(result.stdout):
        directory = Path(ad["Iwd"])
        match = re.fullmatch(r"job_([1-9][0-9]*)", directory.name)
        if not match:
            raise ValueError("Unexpected working directory: {}".format(directory))
        uid = int(match.group(1))
        if submission is None or uid == submission:
            counts[uid, int(ad["ClusterId"]), directory] += 1
    return counts


def publish(path, data, mode):
    """Publish a complete file atomically without replacing a concurrent restore."""
    with tempfile.NamedTemporaryFile(dir=str(path.parent)) as tmp:
        tmp.write(data)
        tmp.flush()
        os.fchmod(tmp.fileno(), mode)
        os.link(tmp.name, str(path))


def recover(db, root, uid, cluster, directory, apply):
    directory = directory.resolve(strict=True)
    if directory.parent.parent != root or directory.name != "job_{}".format(uid):
        raise ValueError("Unexpected staging path: {}".format(directory))

    row = db.query_one(
        "SELECT user, pool_node, runscript_text, clas12_condor_text FROM submissions "
        "WHERE user_submission_id = %s", [uid],
    )
    if not row or str(row["pool_node"]) != str(cluster):
        raise ValueError("No matching production submission and cluster")
    if directory.parent.name != row["user"]:
        raise ValueError("Staging directory does not match the submission user")
    script = row["runscript_text"] or ""
    card = row["clas12_condor_text"] or ""
    if not script.startswith("#!/bin/bash\n") or "# Submission ID: {}".format(uid) not in script.splitlines():
        raise ValueError("Missing or mismatched stored nodescript")
    inputs = re.search(r"^transfer_input_files[ \t]*=[ \t]*(.+)$", card, re.I | re.M)
    if not inputs:
        raise ValueError("Missing stored Condor card or transfer_input_files")
    names = {name.strip() for name in inputs.group(1).split(",")}
    if not {"functions.sh", "nodescript.sh"} <= names or any(Path(n).name != n or not n for n in names):
        raise ValueError("Unexpected transfer_input_files list")

    missing = []
    for name in sorted(names - {"nodescript.sh"}):
        path = directory / name
        if not path.is_file() or not os.access(str(path), os.R_OK):
            missing.append(name)
    if missing:
        raise ValueError("Missing or unreadable inputs: {}".format(", ".join(missing)))

    pending = []
    for name, text, mode in [("clas12.condor", card, 0o644), ("nodescript.sh", script, 0o755)]:
        path = directory / name
        data = text.encode("utf-8")
        if path.is_symlink():
            raise ValueError("Refusing symlink: {}".format(path))
        if path.exists():
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError("Existing file differs from database: {}".format(path))
            if name == "nodescript.sh" and not os.access(str(path), os.X_OK):
                raise ValueError("Existing script is not executable: {}".format(path))
        else:
            pending.append((path, data, mode))

    for path, data, mode in pending:
        if apply:
            publish(path, data, mode)
        print("  {} {}".format("Restored" if apply else "Would restore", path))
    if not pending:
        print("  Existing scripts match the database.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", type=int, help="Limit to one portal submission ID")
    parser.add_argument("--apply", action="store_true", help="Create missing files (default is dry run)")
    args = parser.parse_args()
    counts = held_submissions(args.submission)
    print("{}: {} held jobs in {} groups".format(
        "Apply" if args.apply else "Dry run", sum(counts.values()), len(counts)))
    if not counts:
        return 0

    root = (Path.home() / "osgOutput").resolve(strict=True)
    failed = 0
    with Database(database_name="CLAS12OCR") as db:
        for (uid, cluster, directory), count in sorted(counts.items()):
            print("Submission {} / cluster {} / {} held".format(uid, cluster, count))
            try:
                recover(db, root, uid, cluster, directory, args.apply)
            except (ValueError, OSError, RuntimeError) as exc:
                print("  ERROR: {}".format(exc))
                failed += 1
    print("{} groups with errors. No jobs released.".format(failed))
    return int(bool(failed))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        sys.exit("Recovery failed: {}".format(exc))
