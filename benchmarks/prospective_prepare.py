"""Aggregate-only benchmark of the approved capture, with no ledger access."""

import argparse
import json
import resource
from statistics import median
import sys
from time import perf_counter
import tracemalloc

import prospective_receipt as receipt


def inputs(provenance):
    capture = receipt.load_capture(*receipt.APPROVED[0])
    protocol = receipt.declare(capture, receipt.stamp("2026-12-06T07:57:46Z"),
                               receipt.model_digest(provenance))
    return (capture, receipt.stamp("2026-12-06T07:57:50Z"), protocol,
            receipt.digest(receipt.canonical(protocol)), {}, {}, {})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("warm", "process", "idle"))
    mode = parser.parse_args().mode
    start = perf_counter()
    provenance = receipt.implementation()
    args = inputs(provenance)
    if mode == "idle":
        capture, now, protocol, protocol_sha, _, batches, provenance = args
        locked = dict.fromkeys(event["game"] for event in protocol["members"])
        args = capture, now, protocol, protocol_sha, locked, batches, provenance
    output = receipt.prepare(*args)
    dry_ms = (perf_counter() - start) * 1000
    assessments, locks, history, _ = output
    summary = {
        "assessed": len(assessments), "candidate_locks": len(locks), "prior_finals": len(history),
        "config_sha256": args[2]["config_sha256"],
        "output_sha256": receipt.digest(receipt.canonical(output)),
        "python": sys.version.split()[0],
    }
    if mode in ("warm", "idle"):
        del output, assessments, locks, history
        samples = []
        for _ in range(11):
            start = perf_counter()
            receipt.prepare(*args)
            samples.append((perf_counter() - start) * 1000)
        tracemalloc.start()
        receipt.prepare(*args)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        summary.update(median_ms=median(samples), min_ms=min(samples), max_ms=max(samples),
                       traced_prepare_peak_bytes=peak)
        if mode == "idle":
            snapshot = getattr(receipt, "SnapshotFeatures", None)
            replay = snapshot.__init__ if snapshot else receipt.features
            calls = 0

            def count_replays(frame, event, arg):
                nonlocal calls
                if event == "call" and frame.f_code is replay.__code__:
                    calls += 1

            previous = sys.getprofile()
            try:
                sys.setprofile(count_replays)
                receipt.prepare(*args)
            finally:
                sys.setprofile(previous)
            summary.update(feature_replays=calls, feature_history_visits=calls * summary["prior_finals"])
    else:
        # macOS reports bytes and Linux reports KiB.
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        summary.update(dry_ms=dry_ms, process_peak_rss_bytes=rss if sys.platform == "darwin" else rss * 1024)
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
