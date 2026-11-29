#!/usr/bin/env python3
"""Fuzz the Gamma market-record parser in core/pmapi.py with Atheris.

PROTECTED CORE — the trading agent must not edit files under core/.

Every scan, bet, forecast and real twin reads a Gamma market record fetched
from the network through pmapi.token_ids, pmapi.market_tokens and
pmapi.tradable. Their contract is to answer None (or False) for a record they
cannot read, never to raise: core/scan.py skips such a market instead of
crashing the scan, and core/ledger.py and core/forecast.py reject the bet.
This harness builds Gamma-shaped records from fuzzed bytes and checks that
contract.

CI runs it for a bounded time on every pull request and push to main
(.github/workflows/ci.yml). To run it yourself on Linux x86_64:

    python3 -m pip install --require-hashes -r core/requirements-fuzz.txt
    python3 core/fuzz_pmapi.py -max_total_time=60

A crash leaves its input in ./crash-<sha1>; replay it with
`python3 core/fuzz_pmapi.py crash-<sha1>`.
"""
import json
import pathlib
import sys

import atheris

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
with atheris.instrument_imports():
    import pmapi  # noqa: E402

# Gamma fields the parser reads. outcomes and clobTokenIds arrive as
# JSON-encoded strings, positionIds as a plain array.
FIELDS = ("outcomes", "clobTokenIds", "positionIds")
VERSIONS = ["v1", "v2", "v3", "", None, 2]


def fuzzed_value(fdp, depth=0):
    """A JSON-like value: what a decoded Gamma field could hold."""
    kind = fdp.ConsumeIntInRange(0, 7 if depth < 2 else 5)
    if kind == 0:
        return None
    if kind == 1:
        return fdp.ConsumeBool()
    if kind == 2:
        return fdp.ConsumeInt(fdp.ConsumeIntInRange(1, 64))
    if kind == 3:
        return fdp.ConsumeRegularFloat()
    if kind == 4:
        return fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 32))
    if kind == 5:
        # A decimal V2 position id: a module byte above a 248-bit index.
        return str((fdp.ConsumeIntInRange(0, 3) << 248)
                   + fdp.ConsumeIntInRange(0, (1 << 248) - 1))
    if kind == 6:
        return [fuzzed_value(fdp, depth + 1)
                for _ in range(fdp.ConsumeIntInRange(0, 4))]
    return {fdp.ConsumeUnicodeNoSurrogates(8): fuzzed_value(fdp, depth + 1)}


def fuzzed_field(fdp):
    """A Gamma field as the wire carries it, or a malformed one."""
    shape = fdp.ConsumeIntInRange(0, 3)
    if shape == 0:
        return json.dumps(fuzzed_value(fdp))
    if shape == 1:
        return fuzzed_value(fdp)
    # Raw text, usually not valid JSON.
    return fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 512))


def market_record(data):
    fdp = atheris.FuzzedDataProvider(data)
    market = {}
    if fdp.ConsumeBool():
        market["version"] = fdp.PickValueInList(VERSIONS)
    if fdp.ConsumeBool():
        market["negRisk"] = fuzzed_value(fdp)
    for key in FIELDS:
        if fdp.ConsumeBool():
            market[key] = fuzzed_field(fdp)
    return market


def TestOneInput(data):
    market = market_record(data)
    ids = pmapi.token_ids(market)
    if ids is not None:
        outcomes = json.loads(market["outcomes"])
        assert isinstance(ids, list) and ids and len(ids) == len(outcomes), ids
    tokens = pmapi.market_tokens(market)
    assert (tokens is None) == (ids is None), (tokens, ids)
    assert tokens is None or isinstance(tokens, dict), tokens
    assert isinstance(pmapi.tradable(market), bool)


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
