# Elektron Net: PQ Wallet Recovery and Sweep Guideline

- **Version:** 0.1 (draft)
- **Date:** December 17, 2026
- **Audience:** Wallet users, node operators, wallet developers
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - `src/wallet/pq_wallet.cpp`, `src/wallet/rpc/pq.cpp`, `src/wallet/wallet.cpp` (`ScanUTXOSet`), tests `test/functional/wallet_pq_restore.py`, `wallet_pq_cointypes.py`, `wallet_pq_state.py`; mobile: `PqWallet.kt`, `PqSweep.kt`, `SweepEngine.kt` in [`elektron-net-mobile`](https://github.com/kutlusoy/elektron-net-mobile) - treat as ground truth for anything the doc references
- **See also:** [`eip-0002.md`](https://github.com/kutlusoy/elektron-net-eip/blob/main/eip-0002.md), [`guideline-pq-suite-maintenance.md`](./guideline-pq-suite-maintenance.md), [`guideline-pq-address-guard.md`](./guideline-pq-address-guard.md)

---

## 1. Purpose

PQ outputs (`be1z...`, regtest `rbe1z...`) are opt-in. The default address stays `be1q...`. This guideline states how PQ coins are found again from a recovery phrase or a private key and from the UTXO set of the node alone.

## 2. PQ seed

The PQ seed is derived from the wallet key:

```
pq_seed = HMAC-SHA256(key = "ElektronNet/DOA-PQ/v2/wallet-key",
                      data = private key at index 0 of the active native segwit receive chain)
```

The receive chain is `m/84'/1370'/0'/0` on mainnet and `m/84'/1'/0'/0` on test networks. Coin type 1370 is the standard for the mobile wallet and for the Qt and node wallets from 4.0.4 on. A recovery phrase of 12 or 24 words works; 24 words (256 bit) are recommended because a 128 bit secret leaves about 64 bit against Grover. No extra backup is needed: the phrase or the key of that address is the backup.

## 3. Restore

| Situation | Command or action |
|---|---|
| Wallet restored from phrase, descriptors or wallet file | `importpqseed` without argument uses the seed of the wallet key; the wallet then scans the UTXO set |
| Only the PQ seed is known | `importpqseed <hex>` |
| Single private key (WIF) | the key yields the PQ seed of that key only (see section 5) |
| Pruned node (mandatory pruning) | block rescans are refused; the wallet recovers from the UTXO set (`ScanUTXOSet`), `importpqseed` does this itself on a pruned node after the initial block download |
| Wallet reloaded after recovery | PQ outputs are counted again after loading |

Outputs recovered from the UTXO set are spent under their real outpoint. The suite used for signing is the one authorized at the next block height, so a wallet restored after the standby switch signs with the standby suite.

## 4. Coin types

New wallets use coin type 1370 only. Coin type 0 matters only for Core wallets created before 4.0.4 whose active receive chain is still `84'/0'`. Their PQ seed hangs on that chain. `listpqseeds` returns the seeds of all native segwit receive chains of the unlocked wallet, active first:

```
elektron-cli -rpcwallet=<name> listpqseeds
elektron-cli -rpcwallet=<name> importpqseed <seed>
```

The mobile wallet checks the active seed first and tries the coin type 0 candidate only if the active one holds no PQ coins.

## 5. Sweep a private key (mobile)

The existing "Sweep a private key" screen takes a WIF key and moves everything behind it:

- classic coins at the addresses of the key,
- PQ coins of the PQ seed derived from that key (index 0 of the receive chain).

The switch "Send to a PQ address" is off by default and sends to a normal `be1q` address of the wallet; on, it sends to a PQ address of the wallet and asks for the wallet passphrase. Classic and PQ coins are two transactions. PQ coins of other indexes of the chain are not reached by a single key; use the recovery phrase for those.

## 6. Test coverage

- `wallet_pq_restore.py`: wallet file, descriptors with keys, explicit seed, wrong seed, watch-only, encrypted backup, reinstall, single WIF, standby suite.
- `wallet_pq_cointypes.py`: early coin type 0 wallet, coin types 1370 and 0 together, `listpqseeds`.
- `wallet_pq_state.py`: attestation, snapshot, pruning, reindex, reorg, fresh node via snapshot.
- Mobile: `PqRestoreSweepIntegrationTest` (pruned node restore, seed sweep, key sweep with classic and PQ coins, coin type 0).

All run on regtest only.

## 7. Open Questions

1. Whether a single key sweep should also scan further indexes of the receive chain.
2. Whether the two sweep transactions need an all-or-nothing wrapper.
3. Native review of the translations of the new mobile strings.
