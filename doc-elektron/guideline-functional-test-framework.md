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

Status on December 7, 2026: the runner (`test/functional/test_runner.py -j4`, 448 entries) ends with 427 passed, 21 skipped (previous releases are not installed, no IPv6 in the container, no ZMQ in the build) and no failure.

Repaired in the last pass:

- **Values of Bitcoin.** `interface_bitcoin_cli.py`, `feature_coinstatsindex.py`, `mempool_accept.py`, `wallet_avoid_mixing_output_types.py` run with `start_subsidy = 50`; `feature_framework_testshell.py` expects the 5 coins of this chain. `rpc_getblockfrompeer.py` no longer expects the prune heights of Bitcoin's block files.
- **Names.** `elektron.conf` and `elektron-cli` in `interface_bitcoin_cli.py` and `rpc_signer.py`, the default datadir `.elektron` in `test_framework/util.py`, the exe names in `tool_bitcoin.py`, the HRP in the unit test of `segwit_addr.py`.
- **Conflicts with the mandatory pruning.** `-txindex` and `-txospenderindex` are not used in `rpc_rawtransaction.py`, `mempool_accept.py`, `wallet_avoid_mixing_output_types.py`, `rpc_misc.py` and `feature_init.py`; `-reindex-chainstate` is not tested in `feature_reindex.py` and `feature_coinstatsindex.py`; `feature_reindex_init.py` keeps all blocks.
- **Blocks the test builds.** `example_test.py` waits until the node has a block before it builds the next one; `feature_bip68_sequence.py` lets the node mine the two reorg blocks; `rpc_getattestationbatch.py` switches the attestation hook off for the block that must keep a wrong attestation.
- **No IPv6 in the container.** `test_framework/netutil.py` treats a missing `/proc/net/tcp6` as "nothing bound".
- **Peers older than WTXID relay.** `p2p_sendtxrcncl.py` no longer connects a peer with protocol 70015 (the minimum is 70017).
- **Benchmarks.** The `ConnectBlock*` and `BlockAssemblerAddPackageTxns` benchmarks build blocks with dependent transactions and run with `-testintrablockfixheight=0`; `TestChain100Setup::PopulateMempool` stops after 10,000 failed attempts in a row (with 5 coins per block the funds run out before 1,000 transactions fit, and the loop never ended).

Removed because the test cannot exist on this chain: `feature_remove_pruned_files_on_startup.py` (manual pruning), `wallet_assumeutxo.py` (background validation needs all blocks from genesis, no node keeps them), `feature_csv_activation.py` (BIP68, 112 and 113 are active from block 1 on every network, there is no activation), `mining_mainnet.py` and `rpc_getblockstats.py` (data of Bitcoin's chain), and, because they build whole chains or side chains before they send anything and a block needs the attestation of the state it builds on, `feature_assumevalid.py`, `feature_chain_tiebreaks.py`, `feature_signet.py`, `feature_taproot.py` (the script rules are covered by `script_tests` of the unit tests), `feature_versionbits_warning.py`, `p2p_fingerprint.py`, `p2p_unrequested_blocks.py` and `p2p_v2_encrypted.py` (BIP324 is covered by the other v2 tests).

## 4.1 Findings on the node

- A node in initial block download that had written its own checkpoint snapshot stopped requesting blocks at the next checkpoint, because any snapshot file counted as a bootstrap source (`net_processing.cpp`). Only a snapshot above the active tip counts now.
- Every Elektron Net node is pruned, so limited peers are always desired (`NODE_NETWORK_LIMITED_ALLOW_CONN_BLOCKS` is 10,000,000). The 24 hour window of `p2p_handshake.py` was replaced by a check of this behaviour.

- `verifychain` with check level 4 reported every healthy chain as corrupted (`bad-utxo-attestation`). The scratch reconnect of `CVerifyDB` validated the attestation against the real tip instead of the parent state. `ConnectBlock` now skips the attestation check when `update_muhash` is false, which only the scratch check uses. Normal block validation is unchanged. See `fix-report-verifychain-level4-attestation.md`.
- Forks that a test builds with `create_empty_fork` are relayed to connected nodes while they are made. The helper invalidates them on the peers passed with `peers=` and `submit_fork()` reconsiders them there.

- The default `elektron.conf` that a node wrote on its first start had `seednode`, `addnode` and `rpcbind` at the top, which testnet4, testnet and regtest refuse: the second start with `-testnet4` over the same file failed. The template now has a section per network (`[main]`, `[testnet4]`, `[regtest]`) and is written only for the default file of the datadir, not with `-noconf` and not when `-conf` names another file.
- `elektron node`, `elektron rpc` and the other commands of the wrapper started `bitcoind`, `bitcoin-cli` and so on, which do not exist; the version line of `elektrond` ended in `bitcoind`.
- `elektron-cli -netinfo` refused every Elektron Net node, because it compared the version with Bitcoin's 0.21; the messages "Fee rates larger than ... 1BTC/kvB" named the wrong unit.
- Testnet and Testnet4 carried Bitcoin's size estimates (245 GB, 31 GB) and warned about disk space; both now assume 1 GB.
- **Fixed.** Reindexing (`-test=reindex_after_failure_noninteractive_yes`, block index removed) aborted with `Assertion this->CanFlushToDisk() failed` (`FlushStateToDisk`) when an automatic snapshot file was present: `MaybeActivateAutomaticSnapshot` discarded the old chainstate while the import thread was still running. The activation now waits until block files are indexed and no import is running. Verified with 10 repeated runs (no abort) and the full functional runner (428 passed, 21 skipped, 0 failed).
- **Regression test.** `feature_reindex_snapshot.py` starts from a chain of 200 blocks with an automatic snapshot file, removes the block index and restarts with the reindex six times (each time from the same copy of the data directory). With the guard in `MaybeActivateAutomaticSnapshot` switched off the test failed in 2 of 3 runs with the abort at start; with the guard it passed 6 of 6 runs (36 cycles).
- **Known limit, not changed.** A node whose chain is only the genesis block and whose block index is removed aborts at start with `Assertion cs->setBlockIndexCandidates.empty()` in `Chainstate::LoadChainTip` (also with a fresh data directory and no snapshot). `LoadGenesisBlock` adds the genesis block to the candidates before `LoadChainTip` runs; the ordering is the one of Bitcoin Core and was not checked against an upstream binary. Nothing is lost in that state (delete the data directory), and the start-up code of the chainstate is not touched for it. It is the reason that the cycles of the test above start from a copy of the data directory: a reindex of a pruned chain leaves only the genesis block.
- **Fixed.** The unit test `miner_tests/CreateNewBlock_validity` now runs on regtest with `-teststartsubsidy=50`; see `BITCOIN_CORE_DIFF.md`. It exposed an `assert` in the legacy path of `ComputeBlockUTXOAttestationHash` for a mempool entry with a missing input; the function now returns no hash and the miner returns no template, as before for other failures. All 784 unit tests and 428 functional tests pass.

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
