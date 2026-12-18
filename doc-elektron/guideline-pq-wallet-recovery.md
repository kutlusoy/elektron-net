# Elektron Net: PQ Wallet Recovery and Sweep Guideline

- **Version:** 0.1 (draft)
- **Date:** December 17, 2026
- **Audience:** Wallet users, node operators, wallet developers
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - `src/wallet/pq_wallet.cpp`, `src/wallet/rpc/pq.cpp`, `src/wallet/wallet.cpp` (`ScanUTXOSet`), tests `test/functional/wallet_pq_restore.py`, `wallet_pq_vectors.py`, `wallet_pq_state.py`; mobile: `PqWallet.kt`, `SweepEngine.kt` in [`elektron-net-mobile`](https://github.com/kutlusoy/elektron-net-mobile) - treat as ground truth for anything the doc references
- **See also:** [`eip-0002.md`](https://github.com/kutlusoy/elektron-net-eip/blob/main/eip-0002.md), [`guideline-pq-suite-maintenance.md`](./guideline-pq-suite-maintenance.md), [`guideline-pq-address-guard.md`](./guideline-pq-address-guard.md)

---

## 1. Purpose

PQ outputs (`be1z...`, regtest `rbe1z...`) are opt-in. The default address stays `be1q...`. This guideline states how PQ coins are found again from a recovery phrase or the master key and from the UTXO set of the node alone.

## 2. PQ seed and Master Root Isolation

The PQ seed is derived only from the BIP32 master key:

```
k       = private key of the hardened child m/2'/0'   (2' = EIP number, 0' = derivation version)
pq_seed = HMAC-SHA256(key = "ElektronNet/DOA-PQ/v2/master-key", data = k)
```

The path contains no coin type, account, chain or index, so one master key gives one PQ seed whatever the classical descriptors look like. No classical key and no classical public key on the chain leads to the seed: a quantum adversary who recovers a spending key with Shor's algorithm learns nothing about the PQ branch. Hardened derivation does not help against an adversary who already holds the master xpub, so the master xpub must not be shared.

Test vectors (BIP32 seed, PQ seed) are in `test/functional/wallet_pq_vectors.py` and in the mobile `PqRestoreSweepIntegrationTest`:

```
000102030405060708090a0b0c0d0e0f -> 563e43b5893553fdfc27b9197356ccf7b8d4ce393f2cf8bc85250dab0a6ca494
```

The master key is looked up in every descriptor of the wallet, active or not and of any address type, so the classical configuration does not matter. It is read as typed key material inside the wallet, temporary values live in secure memory and are cleansed. A recovery phrase of 12 or 24 words works; 24 words (256 bit) are recommended because a 128 bit secret leaves about 64 bit against Grover. The optional BIP39 passphrase changes the master key and with it the PQ seed. No extra backup is needed.

## 3. Restore

| Situation | Command or action |
|---|---|
| Wallet restored from phrase, descriptors with the master xprv, or wallet file | `importpqseed` without argument derives the seed from the master key; the wallet then scans the UTXO set |
| Only the PQ seed is known | `importpqseed <hex>` |
| Several different master keys in one wallet, also inside one multisig descriptor | `importpqseed` without argument fails with "more than one master key"; import the seed you mean explicitly |
| No master key (account-level extended key, single WIF) | `importpqseed` without argument fails with "no master key"; nothing is guessed, import the seed explicitly |
| Pruned node (mandatory pruning) | block rescans are refused; the wallet recovers from the UTXO set (`ScanUTXOSet`), `importpqseed` does this itself on a pruned node after the initial block download |
| Wallet reloaded after recovery | PQ outputs are counted again after loading |

Outputs recovered from the UTXO set are spent under their real outpoint. The suite used for signing is the one authorized at the next block height, so a wallet restored after the standby switch signs with the standby suite.

## 4. Sweep a private key (mobile)

The "Sweep a private key" screen takes a WIF key and moves the classical coins behind it. A single key has no master key, so it never leads to PQ coins; those come back through the recovery words or the PQ seed. The switch "Send to a PQ address" is off by default and sends to a normal `be1q` address of the wallet; on, it sends to a PQ address of the wallet and asks for the wallet passphrase.

## 4a. Recovery independent of the lookahead

The lookahead window (default 20, at most 1000) only serves normal operation. A UTXO scan recognises PQ outputs at any index: the first 6 bytes of the 40-byte program give the index (rejected above 2^32-1), the 2-byte recognition tag is only a filter, and the wallet claims the output only when the complete program derived for that index equals it. Cost per foreign output is one HMAC, per own output one key derivation, and the wallet stores one program record per recovered output, never the indices below it. Addresses between the handed-out ones and a far index are recognised when their outputs exist in the UTXO set. At index 2^32-1 the wallet creates no further change address and reports that the index space is exhausted instead of wrapping around.

A seed import on a pruned node or during the initial block download stores a pending recovery in the wallet database. The pending flag survives restarts and interrupted scans, the existing UTXO scan runs again after snapshot activation, at wallet load, after a wallet unlock and with new blocks once the node is synced, and the flag is cleared only after a complete scan with a usable seed. A scan that is interrupted reports an error, marks nothing as spent and can be repeated without crediting twice. Seed, programs and next index are written in one database transaction, and a failed write leaves memory and database unchanged, so the call can be repeated. A seed import stores the pending recovery flag in that same transaction, and an import that finds its own pending recovery resumes it without replacing the seed. The recoverer distinguishes foreign outputs, recovered outputs and failed registrations: a failed write aborts the scan with an error, keeps the flag and marks nothing as spent, so a persistence failure is never read as a negative ownership result. The credit of a classical or PQ output reports not mine, credited or failed in the same way: a failed `WriteTx` or `AddToWallet` restores the previous in-memory state, aborts the scan and keeps the flag. Send and address creation persist the change program before the transaction is committed or broadcast.

## 5. Test coverage

- `wallet_pq_vectors.py`: vectors, independence from account, chain and coin type, no seed without a master key, explicit seed import.
- `wallet_pq_restore.py`: wallet file, descriptors with the master xprv, explicit seed, wrong seed, watch-only, encrypted backup, reinstall, single WIF, standby suite, independent BIP32 check.
- `wallet_pq_state.py`: attestation, snapshot, pruning, reindex, reorg, fresh node via snapshot.
- `feature_pq_irongate.py`: both halves of the Iron Gate predicate, the standby switch at the same address, reorgs.
- Mobile: `PqRestoreSweepIntegrationTest` (vectors, wallet seed from the phrase with and without BIP39 passphrase, pruned node restore, key sweep to normal and PQ address, coin type independence).

All run on regtest only.

Added coverage: `wallet_pq_recovery.py` (indices 3, 25, 1000, 1500, 70000 and 2^32-1, wrong tag, wrong commitment, index above 32 bits, repeated scan, restart, spend), `wallet_pq_deferred.py` (import before any chain, restart, interrupted scans, completion, restart after completion) and `pq_wallet_tests` (failing database writes during seed setup, address creation, atomic import with the recovery flag, claim results, and a scan that fails, keeps the flag and succeeds on retry without duplicates).

## 6. Open Questions

1. Native review of the translations of the new mobile strings.
2. Whether the wallet should warn when a wallet has only 12 words.
