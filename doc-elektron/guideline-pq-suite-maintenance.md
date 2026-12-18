# Elektron Net: PQ Suite Maintenance and Review Guideline

- **Version:** 0.1 (draft)
- **Date:** December 17, 2026
- **Audience:** Core maintainers, wallet developers, release managers, pool and service operators
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - no standby verifier exists yet; this guideline describes the process around the suites defined in EIP-2, not code
- **See also:** [`eip-0002.md`](https://github.com/kutlusoy/elektron-net-eip/blob/eip-0002-doa-pq/eip-0002.md), [`eip-0002-doa-pq-research-paper.md`](https://github.com/kutlusoy/elektron-net-eip/blob/eip-0002-doa-pq/docs/eip-0002-doa-pq-research-paper.md), [`guideline-pq-address-guard.md`](./guideline-pq-address-guard.md), [`guideline-pq-benchmarks.md`](./guideline-pq-benchmarks.md)

---

## 1. Purpose and scope

EIP-2 (DOA-PQ) commits every PQ output to two suites: ML-DSA-44 as the primary and SLH-DSA-SHA2-128s as the standby. The standby is inactive until a height-based activation. If neither suite is attacked, the standby may stay unused for decades.

An unused path ages silently: libraries drift, parameters change, tests are forgotten. This guideline defines the recurring work that keeps both suites and the standby switch usable. It is process only. It changes no consensus rule and no byte of the EIP-2 contract.

## 2. Principles

1. Both suites MUST be tested with every release, not only the active one.
2. The standby MUST be exercised end to end at regular intervals, including signing in a wallet.
3. Suite status MUST be reviewed on a fixed schedule, independent of news.
4. Existing commitments never change suite semantics in place. A weakened suite is answered by new outputs with a new suite pair (a separate EIP) and by rotation of old outputs, never by redefining a committed leaf.
5. The standby leaf is inactive and therefore not attackable before its activation. A weakened standby costs insurance, not funds.

## 3. Release checks (every release)

Each release candidate MUST pass:

1. Official known-answer tests (NIST ACVP) for ML-DSA-44 and SLH-DSA-SHA2-128s against the vendored verifiers, including deterministic key generation from the seed formats of EIP-2 (32 bytes for ML-DSA-44, 48 bytes for SLH-DSA-SHA2-128s).
2. A regtest scenario that activates the standby at a configured height, covering the ordered two-leaf commitment, the three-item witness, wrong sibling order, wrong leaf domain, and rejection of the inactive suite on both sides of the boundary.
3. A regtest reorg across the activation height, verifying rule restoration, validation cache invalidation and mempool eviction.
4. Native Android/ARM64 build and verification of both suites on a representative low-end device.
5. A check that both vendored libraries are pinned by exact version and hash, and that any update ships only with unchanged test vectors or a documented reason.

## 4. Fire drill (every 2 years, SHOULD)

On Testnet4 or regtest, run the full standby path once:

1. Create PQ outputs in the Core wallet and a mobile wallet; the PQ seed follows from the master key (`m/2'/0'`, see `guideline-pq-wallet-recovery.md`).
2. Activate the standby by height.
3. Spend with the standby suite from both wallets, including recovery from the recovery words or the master key on a clean node with pruned history, which uses the UTXO set only.
4. Record signing time, verification time and peak memory on the reference phone, and compare with the previous drill.

The result is a short dated note stored next to this guideline family. A failed drill blocks the next release until fixed.

## 5. Suite review (every 2 years, SHOULD; earlier on trigger)

A review covers both suites and records:

- Current NIST status and any change to parameter sets or security categories.
- Published cryptanalysis relevant to ML-DSA-44 and SLH-DSA-SHA2-128s, rated with the threat levels of the research paper (Section 5.2).
- Maintenance state of the vendored libraries and of at least one independent alternative implementation.
- Whether a newer suite pair would be preferable for new outputs.

An earlier review MUST start on any of these triggers:

- A published practical attack or a reduction of the claimed security level of either suite.
- A NIST change to FIPS 204 or FIPS 205 parameters, or a deprecation notice.
- A security advisory against a vendored library.

## 6. Responses by finding

| Finding | Response |
|---|---|
| Standby weakened, primary intact | Wallets stop recommending new receipts under the old pair once a replacement pair exists. Old outputs are rotated while the primary is secure. No consensus change is needed, because the standby is inactive. |
| Primary weakened, standby intact | Prepare the standby activation height with the lead time defined by the EIP-2 deployment plan. Wallets warn on new ML-DSA receipts. |
| Both weakened | Publish a new pair as a separate EIP. Wallets prompt rotation of all outputs still on the old pair. |
| Library advisory only | Patch or replace the library, re-run Section 3, ship a release. |

## 7. Wallet duties

Wallets SHOULD:

1. Store a suite generation per PQ address and show it.
2. Warn when an output sits on a generation flagged by a review, and offer a batch rotation with a fee estimate.
3. Remind the user of outputs that have not moved for a long time. Dormant outputs do not migrate by themselves, which is the same for every design.

## 8. Ownership and records

- Name one owner per release for Section 3 and one owner per review for Section 5.
- Keep drill and review notes under version control, one dated file each.
- Test vectors and their sources live in the repository, so the work does not depend on individuals.

## 9. Checklist

- [ ] Known-answer tests for both suites pass in CI.
- [ ] Standby activation, boundary and reorg regtests pass.
- [ ] Both libraries are pinned by version and hash.
- [ ] Last fire drill is less than 2 years old.
- [ ] Last suite review is less than 2 years old.
- [ ] Wallets show suite generation and warn on flagged outputs.

## 10. Open Questions

1. Exact lead time between a finding and the standby activation height (to be fixed in the EIP-2 deployment plan).
2. Which independent implementation serves as the cross-check for each suite.
3. Whether the review interval of 2 years is right once the first real PQ outputs exist.
