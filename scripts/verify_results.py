"""Cross-check two published VRAM Lab comparisons offline, without running a model."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median
from zipfile import ZipFile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_kv(log):
    # The 64-token diagnostic and the timed 4,096-token runs are separate.
    lines = log.splitlines()
    require(any("prompt_tokens=64;" in s and "GGML_SCHED_DEBUG=2" in s for s in lines),
            "missing 64-token scheduler diagnostic")
    variants = [
        ("default", "q8_0", "CUDA", 11435.4, 238),
        ("default", "q4_0", "CPU", 132.415, 182),
        ("all-quants", "q4_0", "CUDA", 11412, 182),
    ]
    results = []
    for build, value, backend, expected_rate, expected_buffer in variants:
        name = f"matrix-pp-p4096-{build}-kq8_0-v{value}"
        matches = [line for line in lines if line.startswith(name + " | ")]
        require(len(matches) == 1, f"{name}: missing or duplicate run")
        fields = dict(item.split("=", 1) for item in matches[0].split(" | ")[1:])
        require((fields["length"], fields["build"], fields["K"], fields["V"],
                 fields["outcome"]) == ("4096", build, "q8_0", value, "PASS"), name)
        raw = [float(x) for x in fields["raw_samples_tok_s"].split(",")]
        require(len(raw) == 3 and fields["raw_samples_tok_s"] == fields["selected_samples_tok_s"],
                f"{name}: unexpected PP sample selection")
        rate, buf = median(raw), float(fields["kv_buffer_mib"])
        require(rate == float(fields["selected_median_tok_s"]) == expected_rate and
                buf == expected_buffer, f"{name}: reported median or KV size mismatch")

        label = f"{build.replace('-', '_')}_q8_0_{value}: FLASH_ATTN scheduler assignments "
        entries = [line[len(label):] for line in lines if line.startswith(label)]
        require(len(entries) == 1, f"{name}: missing or duplicate diagnostic")
        counts = dict(piece.split("=") for piece in entries[0].split())
        expected = {"CPU": "0", "CUDA": "0", "other": "0"}
        expected[backend] = "280"
        require(counts == expected, f"{name}: unexpected scheduler counts")
        results.append((rate, buf))
        print(f"  {build:10} q8_0/{value}  {rate:10,.3f} tok/s  {buf:3.0f} MiB  {backend} 280/280")
    control, default, enabled = results
    print(f"  Mixed PP ratio (ON/OFF): {enabled[0]/default[0]:.2f}x")
    print(f"  KV buffer reduction vs q8_0/q8_0: {100*(1-enabled[1]/control[1]):.1f}%")


def check_streaming(rows, records):
    # Every process has a separate probe and wrapper in the public records ZIP.
    seen, hashes, groups = set(), defaultdict(set), defaultdict(list)
    for row in rows:
        pair, state = row["pair"], row["cache_state"]
        require(state in {"empty", "reused"} and row["repeat"] in {"1", "2", "3"},
                f"{pair}: unknown cache state or repetition")
        path = f"primary-v1/{pair}/{state}"
        require(path not in seen, f"{path}: duplicate")
        seen.add(path)
        wrapper = json.loads(records.read(path + "/wrapper.json"))
        probe = json.loads(records.read(path + "/probe.json"))
        require(wrapper["exit_code"] == 0 and wrapper["status"] == "EXECUTED" and
                (wrapper["pair"], wrapper["cache_state"]) == (pair, state), path)
        size = int(row["requested_rows"])
        spec = {k: row[k] for k in ("study", "format", "mode")}
        require(wrapper["spec"] == dict(spec, rows=size, repeat=int(row["repeat"])), path)
        require(all(str(probe[k]) == row[k] for k in
                    (*spec, "requested_rows", "actual_rows", "ordered_sha256")) and
                int(row["actual_rows"]) == size, f"{path}: probe mismatch")
        hashes[size].add(row["ordered_sha256"])
        if row["study"] == "hub":
            continue
        require(row["study"] == "http", path)
        gets = [item for item in wrapper["requests"] if item["method"] == "GET"]
        complete = sum(item["body_written"] for item in gets if item["aborted"] is False)
        aborted = sum(item["body_written"] for item in gets if item["aborted"] is True)
        require(complete == int(row["completed_get_body_bytes"]) and
                aborted == int(row["aborted_get_body_written"]) and
                complete + aborted == int(row["server_body_written"]) == wrapper["server_body_written"],
                f"{path}: HTTP accounting mismatch")
        groups[size, row["format"], row["mode"], state].append(complete)
    expected = {s.rsplit("/", 1)[0] for s in records.namelist()
                if s.startswith("primary-v1/") and s.endswith("/wrapper.json")}
    require(len(seen) == 60 and seen == expected, "incomplete process matrix")
    require(set(hashes) == {5, 1000, 200000} and all(len(h) == 1 for h in hashes.values()),
            "inconsistent ordered row digests")
    require(len(groups) == 16 and all(len(g) == 3 for g in groups.values()), "HTTP matrix")
    print("  60 process records, 48 HTTP runs, ordered digests agree by row count")
    prefix_bytes = {
        ("csv", "normal"): (78288901, 0),
        ("csv", "stream"): (5505024, 5505024),
        ("parquet", "normal"): (58908496, 0),
        ("parquet", "stream"): (37773687, 37773687),
    }
    for (fmt, mode), totals in prefix_bytes.items():
        amounts = [groups[1000, fmt, mode, state] for state in ("empty", "reused")]
        require(amounts == [[n] * 3 for n in totals], f"{fmt}/{mode}: unexpected 1k GET totals")
        first, second = (median(g) / 2**20 for g in amounts)
        print(f"  {fmt:7} {mode:6}  {first:5.2f} -> {second:5.2f} MiB")


def main(root):
    print("Prompt processing (4,096 tokens) | KV buffer | separate 64-token diagnostic")
    log = root / "static/logs/llama-cpp-mixed-kv-cache-rtx-5060-ti-20260825.txt"
    check_kv(log.read_text(encoding="utf-8"))
    print("Completed GET bodies (first 1,000 rows): empty -> reused app cache")
    data = root / "static/data"
    with (data / "hf-streaming-20261002.csv").open(encoding="utf-8", newline="") as f:
        with ZipFile(data / "hf-streaming-20261002-records.zip") as records:
            check_streaming(csv.DictReader(f), records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, nargs="?", default=Path(__file__).resolve().parents[1],
                        help="VRAM Lab checkout (default: this checkout)")
    main(parser.parse_args().repo)
