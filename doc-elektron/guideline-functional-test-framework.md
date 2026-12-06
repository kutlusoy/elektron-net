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
| Regtest difficulty | `REGTEST_N_BITS` is `0x207fffff` again: regtest sets `PowLimitFixActivationHeight = -1`, so the bits are constant regardless of block timing |
| Coinbase reward | `create_coinbase` pays 5 coins with the regtest halving period |
| `create_block` | with a `getblocktemplate` result it adds the attestation and witness commitment outputs from `coinbase_required_outputs` and the 32-byte witness nonce. They are valid only for the transactions the template was built for |
| Hand-built blocks | the regtest-only hidden RPC `attestblock` adds the attestation of the next block to a block that builds on the tip; `CBlock.solve()` calls it through `set_attestation_node()`, `attest_block()` does it explicitly |
| Block subsidy of 50 | Tests written for Bitcoin's 50 coin blocks set `self.start_subsidy = 50`. The framework then starts the nodes with the regtest-only options `-teststartsubsidy=50` (first block subsidy in coins, default 5), `-testintrablockfixheight=0` and `-testmandatoryprunedepth=100000`, builds its own chain cache (`cache_subsidy50`, made by `create_cache_subsidy50.py` before the tests run) and `create_coinbase()` pays 50 coins. About 40 wallet and RPC tests use it. A test that needs the default chain (checkpoint snapshots, `feature_assumeutxo.py`) leaves it unset |
| Regtest checkpoint interval | `-testmandatoryprunedepth=<n>` (regtest only) raises the checkpoint interval of 100 blocks for tests that sync longer chains |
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

Passing after repair: `p2p_ibd_stalling.py`, `p2p_initial_headers_sync.py`, `p2p_outbound_eviction.py`, `p2p_headers_sync_with_minchainwork.py`, `interface_rpc.py`, `mining_basic.py`, `mining_template_verification.py`, `p2p_handshake.py`, `p2p_leak.py`, `p2p_compactblocks.py`, `p2p_invalid_block.py`, `p2p_eviction.py`, `p2p_invalid_messages.py`, `p2p_mutated_blocks.py`, `mempool_reorg.py`, `feature_assumeutxo.py`, `rpc_blockchain.py`, `rpc_generate.py`, `rpc_help.py`, `feature_muhash_attestation_activation.py`, `feature_generateblock_utxo_attestation.py`, `feature_utxo_attestation_intra_block_chain.py`, `rpc_getattestationbatch.py`, `rpc_dumptxoutset_rollback_muhash.py`, `feature_reindex_init.py`, `wallet_reindex.py`, `mempool_resurrect.py`, `mempool_truc.py`, `mempool_updatefromblock.py`, `mempool_packages.py`, `mempool_ephemeral_dust.py`, `wallet_v3_txs.py`, `feature_includeconf.py`, `feature_settings.py`, `rpc_users.py`, `rpc_whitelist.py`.

Removed: `rpc_txoutproof.py` (needs `-txindex`) and `rpc_gettxspendingprevout.py` (needs `-txospenderindex`); both indexes are refused on pruned nodes and the node is always pruned. `p2p_node_network_limited.py` is removed because a limited peer of Elektron Net serves the last 197,280 blocks (`NODE_NETWORK_LIMITED_MIN_BLOCKS`), which needs a chain that long. The test of manual pruning in `mining_basic.py` is removed for the same reason as the index tests: pruning is mandatory and not triggered by `pruneblockchain`.

Still failing, by cause:

1. **Bitcoin amounts and values in the test body.** `wallet_basic.py` (50 coins), `rpc_psbt.py`, `wallet_send.py`, `feature_utxo_set_hash.py` (fixed hashes).
2. **Hand-built blocks on side branches.** A block needs the UTXO attestation of the state it builds on. `CBlock.solve()` asks the node (`attestblock`, regtest only) for blocks that build on the current tip, which covers tests that send block after block. Tests that create a whole chain or several branches before sending anything cannot be attested. `feature_block.py`, `p2p_sendheaders.py` and `p2p_segwit.py` were removed for this reason; they test Bitcoin block, header announcement and SegWit rules that Elektron Net does not change.
3. **Options that conflict with mandatory pruning.** `feature_reindex.py` (`-reindex-chainstate`), `mempool_accept.py` and `rpc_rawtransaction.py` (`-txindex`) need a rewrite of the parts that use them.
4. **Needs its own repair.** `p2p_unrequested_blocks.py` (needs side chains of `MIN_BLOCKS_TO_KEEP` = 2880 blocks that connect, so a second node would have to build them), `p2p_fingerprint.py`, `p2p_invalid_tx.py`, `p2p_v2_encrypted.py`, `p2p_sendtxrcncl.py`, `feature_nulldummy.py`, `feature_segwit.py`, `rpc_dumptxoutset.py`, `feature_pruning.py`. Several sync a chain longer than the checkpoint interval of regtest (100 blocks); a fresh node then waits for a snapshot instead of requesting blocks. These tests start the node with `-testmandatoryprunedepth=100000` and let a second node build the chain they send (`generatetoaddress` and `getblock`), because every block needs the attestation of the state it builds on.

## 4.1 Findings on the node

- A node in initial block download that had written its own checkpoint snapshot stopped requesting blocks at the next checkpoint, because any snapshot file counted as a bootstrap source (`net_processing.cpp`). Only a snapshot above the active tip counts now.
- Every Elektron Net node is pruned, so limited peers are always desired (`NODE_NETWORK_LIMITED_ALLOW_CONN_BLOCKS` is 10,000,000). The 24 hour window of `p2p_handshake.py` was replaced by a check of this behaviour.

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
