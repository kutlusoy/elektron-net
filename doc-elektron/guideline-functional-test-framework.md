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
| `getblocktemplate` | `coinbase_required_outputs` and `coinbase_script_sig_prefix` are documented in the RPC result, which fixes the RPC self-check |

## 3. Running from an out-of-tree build

`test_runner.py` reads `config.ini` next to the source tree. Run the copy in the build directory:

```
python3 <build>/test/functional/test_runner.py -j4 rpc_getattestationbatch.py
```

Single tests accept `--configfile=<build>/test/config.ini`.

## 4. Passing and failing

Pass: `feature_generateblock_utxo_attestation.py`, `feature_utxo_attestation_intra_block_chain.py`, `rpc_getattestationbatch.py`, `wallet_reindex.py`, `rpc_help.py`.

Full default run of the suite after these repairs (December 6, 2026): 141 passed, 129 failed, 22 skipped. The conf file fix of Section 2 then moved `feature_includeconf.py`, `feature_settings.py`, `rpc_users.py` and `rpc_whitelist.py` to passing.

Still failing, by cause:

1. **Bitcoin assumptions in the test body.** Amounts of 50 coins (`wallet_basic.py`), the field list of `getblockchaininfo` (`rpc_blockchain.py`), the reported minimum fee (`mining_basic.py`).
2. **Hand-built blocks.** Tests that build blocks without a template (`feature_block.py`, `p2p_segwit.py`, `mempool_reorg.py`) need a helper that produces a valid attestation for arbitrary block content, and the correct difficulty bits at retarget heights (`bad-diffbits`).
3. **Options that conflict with mandatory pruning.** `-txindex`, `-txospenderindex` and `-reindex-chainstate` are refused on pruned nodes (`feature_reindex.py` and others). These tests need a rewrite or are skipped on purpose.
4. **Compact blocks.** `p2p_compactblocks.py` is rejected with `bad-witness-nonce-size`.

## 5. Checklist

- [x] Binary names, protocol version, file names
- [x] Regtest difficulty and reward constants
- [x] `create_block` with template outputs
- [x] `getblocktemplate` result documentation
- [ ] Attestation helper for hand-built blocks
- [ ] Adapt Bitcoin amounts and field lists in the remaining tests
- [ ] Replace `-reindex-chainstate` usage
- [ ] Full suite run and a list of tests that are skipped on purpose
