# Elektron Net: Functional Test Framework Guideline

- **Version:** 0.1 (draft)
- **Date:** December 6, 2026
- **Audience:** Core developers, release engineers
- **Reference implementation:** [`elektron-net`](https://github.com/kutlusoy/elektron-net) - `test/functional/test_framework/`, `src/rpc/mining.cpp` (`getblocktemplate`) - treat as ground truth for anything the doc references
- **See also:** [`BITCOIN_CORE_DIFF.md`](./BITCOIN_CORE_DIFF.md), [`guideline-attestation-batch-rpc.md`](./guideline-attestation-batch-rpc.md), [`guideline-pq-address-guard.md`](./guideline-pq-address-guard.md)

---

## 1. Purpose

The functional test framework was inherited from Bitcoin Core and did not run against Elektron Net. This guideline records what was repaired, how to run it from an out-of-tree build, and what still fails and why. It prepares the regtest and testnet rehearsals of EIP-2.

## 2. Repaired

| Area | Change |
|---|---|
| Binary names | `get_binary_paths` looks for `elektron`, `elektrond`, `elektron-cli`, `elektron-util`, `elektron-tx`, `elektron-chainstate`, `elektron-wallet` |
| P2P version | `P2P_VERSION` is 70017, the minimum protocol version of the node |
| Files | PID file `elektrond.pid`, configuration file `elektron.conf` (also in `feature_includeconf.py`, `feature_config_args.py`, `feature_settings.py`, `rpc_users.py`, `rpc_whitelist.py`) |
| Regtest difficulty | `REGTEST_N_BITS` is `0x1f07ffff` (blocks from height 1 use `powLimitPostFix`) |
| Coinbase reward | `create_coinbase` pays 5 coins with the regtest halving period |
| `create_block` | with a `getblocktemplate` result it adds the attestation and witness commitment outputs from `coinbase_required_outputs` and the 32-byte witness nonce. They are valid only for the transactions the template was built for |
| Regtest forks | `create_empty_fork` lets the node build the blocks and `submit_fork` makes the node consider them |
| `getblocktemplate` | `coinbase_required_outputs` and `coinbase_script_sig_prefix` are documented in the RPC result, which fixes the RPC self-check |

## 3. Running from an out-of-tree build

`test_runner.py` reads `config.ini` next to the source tree. Run the copy in the build directory:

```
python3 <build>/test/functional/test_runner.py -j4 rpc_getattestationbatch.py
```

Single tests accept `--configfile=<build>/test/config.ini`.

## 4. Tests relevant for the EIP-2 rehearsals

Elektron Net should move away from Bitcoin assumptions, so a test is repaired when it covers behaviour that matters for the rehearsals (reorg, restart, snapshot, mining, wallet, P2P between old and new nodes) and removed when it covers something that cannot exist here.

Passing after repair: `rpc_blockchain.py`, `rpc_generate.py`, `rpc_help.py`, `feature_muhash_attestation_activation.py`, `feature_generateblock_utxo_attestation.py`, `feature_utxo_attestation_intra_block_chain.py`, `rpc_getattestationbatch.py`, `rpc_dumptxoutset_rollback_muhash.py`, `feature_reindex_init.py`, `wallet_reindex.py`, `mempool_resurrect.py`, `mempool_truc.py`, `mempool_updatefromblock.py`, `mempool_packages.py`, `mempool_ephemeral_dust.py`, `wallet_v3_txs.py`, `feature_includeconf.py`, `feature_settings.py`, `rpc_users.py`, `rpc_whitelist.py`.

Removed: `rpc_txoutproof.py` (needs `-txindex`) and `rpc_gettxspendingprevout.py` (needs `-txospenderindex`). Both indexes are refused on pruned nodes and the node is always pruned.

Still failing, by cause:

1. **Bitcoin amounts and values in the test body.** `wallet_basic.py` (50 coins), `rpc_psbt.py`, `wallet_send.py`, `feature_utxo_set_hash.py` (fixed hashes).
2. **Difficulty and work after time jumps.** `mempool_reorg.py`: blocks whose timestamp is more than two block spacings after the parent use the minimum difficulty, so a fork built in real time carries less work than a chain built after a mock time jump. This is the standard minimum difficulty rule of the test chains. It should be reviewed before reorg rehearsals on testnet4.
3. **Hand-built blocks.** `feature_block.py`, `p2p_segwit.py`, `mining_template_verification.py`, `feature_assumeutxo.py`, `p2p_compactblocks.py`, `p2p_sendheaders.py` build blocks without a node-made attestation or with the wrong bits for the time gap.
4. **Options that conflict with mandatory pruning.** `feature_reindex.py` (`-reindex-chainstate`), `mempool_accept.py` and `rpc_rawtransaction.py` (`-txindex`) need a rewrite of the parts that use them.
5. **Not yet analysed.** `mining_basic.py` (a node stays at its old height after a block with a current timestamp following 200 blocks with mock time), `p2p_handshake.py`, `rpc_dumptxoutset.py`, `feature_pruning.py`.

## 4.1 Findings on the node

- `verifychain` with check level 4 reported every healthy chain as corrupted (`bad-utxo-attestation`). The scratch reconnect of `CVerifyDB` validated the attestation against the real tip instead of the parent state. `ConnectBlock` now skips the attestation check when `update_muhash` is false, which only the scratch check uses. Normal block validation is unchanged. See `fix-report-verifychain-level4-attestation.md`.
- Forks that a test builds with `create_empty_fork` are relayed to connected nodes while they are made. The helper invalidates them on the peers passed with `peers=` and `submit_fork()` reconsiders them there.

## 5. Checklist

- [x] Binary names, protocol version, file names
- [x] Regtest difficulty and reward constants
- [x] `create_block` with template outputs
- [x] `getblocktemplate` result documentation
- [x] Rehearsal tests repaired where the cause was known (Section 4)
- [ ] Attestation helper for hand-built blocks
- [ ] Adapt Bitcoin amounts and values in the remaining tests
- [ ] Rewrite or remove tests that use `-txindex` or `-reindex-chainstate`
- [ ] Analyse the tests of item 5
- [ ] Full suite run and a list of tests that are skipped on purpose
