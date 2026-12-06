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

## 3. Other repositories

Done on the branch `DOAPQ` of each repository:

| Repository | Change |
|---|---|
| `elektron-net-mempool` | `address-utils.ts`, `regex.utils.ts`, `qrcode.component.ts`: `tbe1` and `rbe1`; `transaction.utils.ts`: one function picks `be`, `tbe` or `rbe` for the addresses derived from scripts (it used `bc` on mainnet before); sample addresses of the API documentation |
| `elektron-net-photonpool` | `config.rs`, `photon/gateway.rs`: `tbe` and `rbe`; example configuration, unit test and Python tests |
| `elektron-net-pool`, `elektron-net-ppool` | `elektron-network.ts`: `elektronRegtest` uses `rbe`, new `elektronTestnet` with `tbe`; `NETWORK=testnet` in the address validator, `StratumV1Client` and (ppool) `resolveConfiguredNetwork`; spec for the three networks |

| `elektron-net-mobile` | testnet flavor `BECH32_HRP` is `tbe`, `AddressCheck` default, `LogSanitizer`, contract file (`regtest_hrp` is `rbe`), unit and integration tests, plans |
| `elektron-net-electrs` | documentation only: electrs works on script hashes and never parses an address |
| `elektron-net-electrum` | documentation only: the test network classes still carry Bitcoin testnet parameters, so their HRPs change together with the rest of the fork (`tbe`, `rbe`, BOLT11 `lntbe`, `lnrbe`) |
| EIP-2 documents | PQ addresses on test networks are `tbe1z...` and `rbe1z...` (75 characters there, 74 on mainnet) |

The mobile testnet flavor still starts the node with `-testnet` (Testnet), not Testnet4.

## 4. Checklist

- [x] HRPs in `chainparams.cpp`
- [x] Unit test data and help texts re-encoded, `key_io_tests` pass
- [x] Test framework and functional tests
- [x] Whitepaper and project documents
- [x] Explorer and pools: HRPs of the test networks
- [x] Mobile wallet, electrs, EIP-2 documents
- [ ] Electrum fork: fork the test network classes with the HRPs `tbe` and `rbe`
- [ ] Mobile testnet flavor: switch to Testnet4 (`-testnet4`)
- [ ] Testnet4 seeds, faucet and explorer links with the new address format
