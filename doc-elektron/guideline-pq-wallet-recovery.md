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

## 5. Test coverage

- `wallet_pq_vectors.py`: vectors, independence from account, chain and coin type, no seed without a master key, explicit seed import.
- `wallet_pq_restore.py`: wallet file, descriptors with the master xprv, explicit seed, wrong seed, watch-only, encrypted backup, reinstall, single WIF, standby suite, independent BIP32 check.
- `wallet_pq_state.py`: attestation, snapshot, pruning, reindex, reorg, fresh node via snapshot.
- `feature_pq_irongate.py`: both halves of the Iron Gate predicate, the standby switch at the same address, reorgs.
- Mobile: `PqRestoreSweepIntegrationTest` (vectors, wallet seed from the phrase with and without BIP39 passphrase, pruned node restore, key sweep to normal and PQ address, coin type independence).

All run on regtest only.

## 6. Open Questions

1. Native review of the translations of the new mobile strings.
2. Whether the wallet should warn when a wallet has only 12 words.
