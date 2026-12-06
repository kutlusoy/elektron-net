# Elektron Net: Bech32 HRP Changelog for Test Networks

- **Version:** 0.1 (draft)
- **Date:** December 6, 2026
- **Audience:** Node operators, wallet, explorer, pool and service developers
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - `src/kernel/chainparams.cpp` (`bech32_hrp`), `src/test/data/key_io_valid.json`, `src/test/data/key_io_invalid.json`, `test/functional/test_framework/address.py` - treat as ground truth for anything the doc references
- **See also:** [`BITCOIN_CORE_DIFF.md`](./BITCOIN_CORE_DIFF.md), [`guideline-wallet-integration.md`](./guideline-wallet-integration.md), [`guideline-electrs-fork-integration.md`](./guideline-electrs-fork-integration.md), [`guideline-pq-address-guard.md`](./guideline-pq-address-guard.md)

---

## 1. Change

The Bech32 human readable parts of the test networks collided with Bitcoin's. A Bitcoin testnet address (`tb1...`) or regtest address (`bcrt1...`) was a valid address on the Elektron Net test networks, and the other way round.

| Network | Old HRP | New HRP | Address examples |
|---|---|---|---|
| Mainnet | `be` | `be` (unchanged) | `be1q...`, `be1p...`, `be1z...` |
| Testnet, Testnet4, Signet | `tb` | `tbe` | `tbe1q...`, `tbe1p...`, `tbe1z...` |
| Regtest | `bcrt` | `rbe` | `rbe1q...`, `rbe1p...`, `rbe1z...` |

Base58 prefixes, magic bytes, ports, genesis blocks and coin types are not changed. The change applies to the Testnet4 start with the early-deployment release and is not a mainnet change.

## 2. Code and data

- `src/kernel/chainparams.cpp`: `bech32_hrp` of Testnet, Testnet4, Signet and Regtest.
- Regtest: the assumeutxo block hash of height 110 changed together with the regtest difficulty (`PowLimitFixActivationHeight = -1`, see `fix-report-powlimit-retarget-overflow.md`). The UTXO hash is unchanged.
- Addresses with a checksum in help texts, unit test data (`key_io_valid.json`, `key_io_invalid.json`), GUI placeholders and the functional tests were re-encoded. Vectors that must be invalid for a specific reason (wrong checksum position, mixed case, wrong encoding) keep that property.
- Test framework: `address.py` and `segwit_addr.py` use `be`, `tbe` and `rbe`; the constants `ADDRESS_BCRT1_*` are named `ADDRESS_RBE1_*`; descriptor checksums that contain an address were recomputed.
- `contrib/testgen/gen_key_io_test_vectors.py` uses the new HRPs.

## 3. Affected software outside this repository

Each of these decodes or builds addresses and MUST use the new HRPs on test networks. Their code was not changed by this entry. The locations are starting points: `elektron-net-mobile` was searched for `bcrt`, the others come from the impact report of EIP-2 and have to be confirmed by a search for `tb`, `tb1` and `bcrt`.

| Repository | Where |
|---|---|
| `elektron-net-mobile` | `wallet/Bech32.kt`, `wallet/AddressCheck.kt` (prefix per network), `node/LogSanitizer.kt`, `native-build/contract/contract.json`, `doc-elektron/guideline-mobile-fullnode-wallet-plan.md` |
| `elektron-net-mempool` | `frontend/src/app/shared/address-utils.ts` (testnet and regtest address patterns) and the backend network constants |
| `elektron-net-electrum` | chain constants of the test networks (`electrum/constants.py`, `electrum/bitcoin.py`) |
| `elektron-net-electrs` | `rust-bitcoin` `Network` mapping, only where addresses are shown or parsed (`guideline-electrs-fork-integration.md`) |
| `elektron-net-pool`, `elektron-net-ppool`, `elektron-net-photonpool` | payout address validation for test networks (`bitcoinjs-lib` network objects, `src/addr.rs`) |
| EIP-2 documents | PQ addresses on test networks are `tbe1z...` and `rbe1z...` (the length is 75 characters there, 74 on mainnet) |

## 4. Checklist

- [x] HRPs in `chainparams.cpp`
- [x] Unit test data and help texts re-encoded, `key_io_tests` pass
- [x] Test framework and functional tests
- [x] Whitepaper and project documents
- [ ] Mobile wallet, explorer, Electrum fork, pools: HRPs of the test networks
- [ ] Testnet4 seeds, faucet and explorer links with the new address format
