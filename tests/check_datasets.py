"""Save the results of the five evaluation datasets, to compare two versions.

Needs internet. Run from the project root:
    python tests/check_datasets.py after.txt
"""
import asyncio
import os
import sys
import time

sys.path.insert(0, os.getcwd())

print("Loading ProFAIR...", flush=True)

import app.main
from app.main import get_custom_fields_for_profile, normalize_by_source
from app.services.evaluator import load_profile, run_assessment
from app.services.retriever import fetch_by_doi
from app.services.vocabulary_service import assess_vocab_fairness

DATASETS = [
    ("DS1", "10.5281/zenodo.3490058", "generic"),
    ("DS2", "10.5281/zenodo.18761663", "agriculture"),
    ("DS3", "10.5281/zenodo.5660088", "life_sciences"),
    ("DS4", "10.1594/PANGAEA.982881", "environmental"),
    ("DS5", "10.5281/zenodo.14547765", "social_sciences"),
]


async def assess(raw: dict, doi: str, profile: str) -> str:
    metadata = normalize_by_source(
        raw, doi, get_custom_fields_for_profile(profile))
    fairness = await assess_vocab_fairness(load_profile(profile))
    r = run_assessment(metadata, profile, vocab_fairness=fairness)
    lines = [
        f"overall {r.overall_score} | F {r.f_score} A {r.a_score}"
        f" I {r.i_score} R {r.r_score}",
        "  ".join(f"{m.metric_id}:{m.status}" for m in r.results),
    ]
    lines += [f"{m.metric_id}: {m.evidence}" for m in r.results
              if m.metric_id in ("F2", "I1", "I2")]
    return "\n".join(lines)


async def main(path: str):
    # Every result is written at once, so the file is useful even when the
    # script is stopped halfway.
    version = "NEW" if hasattr(app.main, "PROFAIR_CONFIG") else "OLD"
    print(f"This is the {version} code, in {os.getcwd()}", flush=True)
    with open(path, "w", encoding="utf-8") as out:
        out.write(f"{version} code\n\n")
        for label, doi, domain in DATASETS:
            print(f"{label}: fetching {doi} ...", flush=True)
            try:
                raw = await fetch_by_doi(doi)
            except Exception as e:
                print(f"   could not be fetched: {e!r}", flush=True)
                out.write(f"== {label} {doi}: not retrieved ({e!r})\n\n")
                out.flush()
                continue
            for profile in (domain, "fuji_equivalent",
                            "fairchecker_equivalent"):
                print(f"   {profile} ...", end=" ", flush=True)
                start = time.time()
                try:
                    text = await assess(raw, doi, profile)
                    print(f"done ({time.time() - start:.0f} s)", flush=True)
                except Exception as e:
                    text = f"ERROR {e!r}"
                    print(text, flush=True)
                out.write(f"== {label} {doi} | {profile}\n{text}\n\n")
                out.flush()
    print(f"\nFinished. Saved in: {os.path.abspath(path)}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "results.txt"))
