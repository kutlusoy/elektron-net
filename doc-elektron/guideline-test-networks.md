# Elektron Net - Test Networks Guideline

- **Version:** 0.1
- **Date:** December 8, 2026
- **Audience:** developers, pool operators, wallet and explorer maintainers
- **Reference implementation:** `src/kernel/chainparams.cpp` (`CTestNetParams`, `CTestNet4Params`, `CRegTestParams`), `src/pow.cpp` (`enforce_BIP94`)
- **See also:** `CHANGELOG-bech32-hrp.md`, `guideline-pq-benchmarks.md`

---

## Decision

Testnet4 is the test network of Elektron Net. New tests, pools, wallets and explorers use `-testnet4`. The older Testnet (`-testnet`) stays in the node and is not removed, but no new work is built on it.

## The two networks

| | Testnet (`-testnet`) | Testnet4 (`-testnet4`) |
| --- | --- | --- |
| P2P port, RPC port | 18333, 18332 | 48333, 48332 |
| Genesis block | own | own, with its own genesis message |
| Magic bytes | `0b110907` | `1c163f28` |
| Address prefix (Bech32 HRP) | `tbe` | `tbe` |
| MuHash attestation active from height | 250 | 1 |
| Intra-block attestation fix from height | 260 | 1 |
| `enforce_BIP94` | false | true |
| 60 s block time, minimum difficulty for a block more than 120 s after its predecessor (twice the block time) | yes | yes |
| Prune depth and checkpoint interval (blocks) | 300 | 197280 (as mainnet) |
| PQ activation (EIP-0002) | off | off |

Testnet4 follows the mainnet pruning and checkpoint schedule: the first checkpoint and snapshot come after 197,280 blocks (about 137 days), so it is the rehearsal network for mainnet. To watch the checkpoint, snapshot and pruning cycle within hours, use Testnet (`-testnet`, interval 300) or regtest.

The attestation rules that have proven themselves are active on Testnet4 from the first block. The heights that are still to be tested (PQ activation) are set in a later release with lead time. Both networks use the same address prefix `tbe`, so an address does not tell the network; the coins and the chains are separate and nodes of one network do not connect to the other.

## What Bitcoin changed in Testnet4 (BIP 94)

Read from the Bitcoin Wiki and Bitcoin Optech, not from the BIP text itself (the BIP page was not reachable when this was written):

- The retarget at the end of a period takes its base from the first block of that period, and the first block of a period must not use the minimum difficulty. In Testnet3 a minimum-difficulty block at the end of a period reset the difficulty of the next period and caused block storms.
- Time warp bound: the timestamp of the first block of a period must be at least the timestamp of the previous block minus 600 seconds.
- The rule that a block more than 20 minutes (twice the 10 minute block time of Bitcoin) after its predecessor may use the minimum difficulty is kept inside a period. Elektron Net has a 60 second block time, so the same rule applies after 120 seconds there (`src/pow.cpp`).
- New chain: new genesis block, port 48333, own magic bytes, own data directory.
- A limit that Optech reports: an attack similar to time warp can still lower the difficulty to a sixteenth.

Elektron Net follows the retarget and time warp rules of BIP 94 on Testnet4 through `enforce_BIP94`.

## Support in the components

| Component | Testnet4 | Note |
| --- | --- | --- |
| `elektron-net` (node) | yes | `-testnet4`, section `[testnet4]` in `elektron.conf` |
| `elektron-net-mobile` | yes | the testnet flavor uses HRP `tbe` and Testnet4 (branch `DOAPQ`) |
| `elektron-net-ppool`, `elektron-net-pool` | yes | `NETWORK=testnet4` (same address format as `testnet`); the node chooses the chain |
| `elektron-net-photonpool` | yes | `pool.network = "testnet4"`; chain name `testnet4`, rules from height 1. `testnet` (chain `test`, from height 260) still works |
| `elektron-net-electrs` | in the code | the network name `testnet4` exists; it has not been run against an Elektron Testnet4 node here |
| `elektron-net-mempool` | in the code | upstream support for `testnet4` is present; not run against Elektron Testnet4 here |
| `elektron-net-seeder` | no | only the option `--testnet` (`SEEDER_TESTNET`) exists; which chain it serves was not checked. Open item |

## Open items

- Seeder: add a Testnet4 option with the right magic bytes and the Testnet4 DNS seeds, or document which chain `--testnet` serves.
- electrs and the explorer: run both against a Testnet4 node and record the result.
- Examples in `elektron-net-stack` and in the StartOS packages name only the mainnet; add Testnet4 examples where a test deployment is meant.
