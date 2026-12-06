# Elektron Net: `verifychain` Level 4 Attestation Fix Report

- **Version:** 0.1 (draft)
- **Date:** December 6, 2026
- **Audience:** Node operators, core developers
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - `src/validation.cpp` (`Chainstate::ConnectBlock`, `CVerifyDB::VerifyDB`, `ValidateUTXOCheckpoint`) - treat as ground truth for anything the doc references
- **See also:** [`fix-report-verifydb-pruned-undo-false-positive.md`](./fix-report-verifydb-pruned-undo-false-positive.md), [`guideline-functional-test-framework.md`](./guideline-functional-test-framework.md)

---

## 1. Symptom

`verifychain 4 0` and `-checklevel=4` reported `found unconnectable block ... (bad-utxo-attestation, UTXO attestation mismatch ...)` on any chain, including a fresh regtest chain of five blocks. The default check level 3 was not affected.

## 2. Cause

Level 4 reconnects blocks on a scratch `CCoinsViewCache` after disconnecting them. `ValidateUTXOCheckpoint` computes the attestation from the backend of the view it is given. For the scratch cache the backend is the real chainstate at the tip, not the parent state of the block being reconnected, so the recomputed hash never matched.

## 3. Fix

`ConnectBlock` does not run `ValidateUTXOCheckpoint` when `update_muhash` is false. Only `CVerifyDB` passes false. Every block was validated with the attestation when it was connected for real. Normal block validation, mining and relay are unchanged.

## 4. Impact and verification

The false report could make an operator believe a healthy database was corrupted, and on a pruned node the remedy, a full `-reindex`, means a complete resync. Checked on regtest: `verifychain 4 0` and `verifychain 3 0` return true, mining continues afterwards, and `rpc_blockchain.py` runs level 4.

## 5. Checklist

- [x] Skip the attestation check in the scratch reconnect
- [x] `rpc_blockchain.py` uses level 4 again
- [ ] A dedicated functional test for `-checklevel=4` at startup
