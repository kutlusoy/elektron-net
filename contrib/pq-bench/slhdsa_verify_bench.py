#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Verification cost of SLH-DSA-SHA2-128s signatures (EIP-0002), single and per full block.

Needs pyspx (pip install pyspx), the SPHINCS+ reference code with the sha2-128s-simple
parameter set. Sizes equal SLH-DSA-SHA2-128s (7,856 byte signature, 32 byte public key);
the hashing differs slightly from the final FIPS 205 text, so the timing is
representative, not exact. Run with the PQ_VERIFY_ROUNDS environment variable to change
the number of verifications per run (default 200).
"""
import os
import statistics
import time

import pyspx.sha2_128s as spx

PAYMENTS_PER_BLOCK = 469
BLOCK_SECONDS = 60


def main():
    rounds = int(os.environ.get("PQ_VERIFY_ROUNDS", "200"))
    pk, sk = spx.generate_keypair(os.urandom(spx.crypto_sign_SEEDBYTES))
    sigs = []
    t0 = time.perf_counter()
    for i in range(8):
        msg = os.urandom(32)
        sigs.append((msg, spx.sign(msg, sk)))
    sign_ms = (time.perf_counter() - t0) / 8 * 1000
    assert len(sigs[0][1]) == 7856 and len(pk) == 32

    times = []
    for i in range(rounds):
        msg, sig = sigs[i % len(sigs)]
        t = time.perf_counter()
        assert spx.verify(msg, sig, pk)
        times.append((time.perf_counter() - t) * 1000)
    times.sort()
    mean = statistics.mean(times)
    print(f"sign: {sign_ms:.0f} ms")
    print(f"verify mean: {mean:.3f} ms, median {times[len(times) // 2]:.3f} ms, p99 {times[int(len(times) * 0.99)]:.3f} ms")
    block = mean * PAYMENTS_PER_BLOCK / 1000
    print(f"full block ({PAYMENTS_PER_BLOCK} signatures), one thread: {block:.3f} s ({block / BLOCK_SECONDS * 100:.2f}% of a {BLOCK_SECONDS} s block interval)")
    print(f"signatures per second and thread: {1000 / mean:.0f}")
    print(f"headroom: one thread verifies {BLOCK_SECONDS / block:.0f} full blocks per block interval")


if __name__ == "__main__":
    main()
