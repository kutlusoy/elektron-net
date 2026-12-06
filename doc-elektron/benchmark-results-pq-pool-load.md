# Benchmark Results: Pool Load with Mixed Normal and PQ-sized Transactions

Status: run A (6,000 mixed transactions, 100 miners, `ppool`, PPLNS). Run B (stale and duplicate measurement) follows below when finished.

## Setup

- Date: December 6, 2026. One container, 4 cores, 16 GB RAM, regtest. Node, pool, simulated miners and the test client share the same cores, as pool and node usually do on one machine.
- Node: `elektron-net`, branch `DOAPQ`. Pool: `elektron-net-ppool` with the shared block template (`84d9f7c`), `TEMPLATE_SHARE_MS` 0 and 1000.
- Mempool: 3,000 normal transactions and 3,000 PQ-sized payments (one input with a 7,893 byte witness, two witness version 2 outputs, 8,708 WU), see `mempool_pq_sized_load.py` for why a standard P2WSH spend stands in for the not yet standard PQ spend.
- 100 simulated Stratum miners (`elektron-net-ppool/test/load/stratum-sim.js`), user agent NerdMinerV2.
- Test: `test/functional/pool_pq_mixed_load.py`, started as

```bash
PPOOL_DIR=/path/to/elektron-net-ppool PQ_TXS=3000 MINERS=100 PQ_RESULTS_FILE=results.txt \
  python3 test/functional/pool_pq_mixed_load.py --configfile=build/test/config.ini
```

## Run A: raw results

```
pool address: rbe1q6du4jmle0x0yhxthklzm848dtxquahk959e7jn
PQ-sized payment: 8708 WU
mixed mempool: 6000 transactions (3000 normal, 3000 PQ-sized), 6.84 MB, accepted 57 tx/s
relay of the mixed mempool: 287.5 s
getblocktemplate with the mixed mempool: 132 ms, 6.74 MB of JSON, 3315 transactions, 3988020 WU
[TEMPLATE_SHARE_MS=0] 100 miners connected and got a job: 14.0 s, 100 getblocktemplate calls
[TEMPLATE_SHARE_MS=0] new block 1: 161 getblocktemplate calls, all 100 miners hold the new job after 19204 ms (median 10792 ms)
[TEMPLATE_SHARE_MS=0] new block 2: 238 getblocktemplate calls, all 100 miners hold the new job after 51205 ms (median 25552 ms)
[TEMPLATE_SHARE_MS=0] new block 3: 200 getblocktemplate calls, all 100 miners hold the new job after 31296 ms (median 22460 ms)
[TEMPLATE_SHARE_MS=0] CPU for the 3 blocks: pool 181.5 s, node 25.0 s
[TEMPLATE_SHARE_MS=0] pool peak memory: 3688 MB
[TEMPLATE_SHARE_MS=1000] 100 miners connected and got a job: 1.0 s, 1 getblocktemplate calls
[TEMPLATE_SHARE_MS=1000] new block 1: 1 getblocktemplate calls, all 100 miners hold the new job after 300 ms (median 271 ms)
[TEMPLATE_SHARE_MS=1000] new block 2: 1 getblocktemplate calls, all 100 miners hold the new job after 333 ms (median 294 ms)
[TEMPLATE_SHARE_MS=1000] new block 3: 1 getblocktemplate calls, all 100 miners hold the new job after 378 ms (median 335 ms)
[TEMPLATE_SHARE_MS=1000] CPU for the 3 blocks: pool 0.8 s, node 0.5 s
[TEMPLATE_SHARE_MS=1000] pool peak memory: 260 MB
100 blocks found through the pool: answer to the miner: median 1 ms; block accepted by the node: median 51 ms, max 155 ms
transactions in those blocks: first 3315 (3989100 WU), total 6000, mempool left 0
payout: 100 miners, 24907999168 lep, one transaction 53cfe7a713438e47
payout transaction: 39393 WU, 99 inputs, 101 outputs
ledger, transaction and miner wallet agree: 100 miners, 24907999168 lep, all CONFIRMED
pool peak memory over the whole run: 387 MB
```

## Reading of run A

Template sharing, 100 miners, mempool of 6,000 mixed transactions (a full template is 6.7 MB of JSON):

| | one call per miner (`TEMPLATE_SHARE_MS=0`) | shared (`TEMPLATE_SHARE_MS=1000`) |
| --- | --- | --- |
| `getblocktemplate` calls per new block | 161, 238, 200 | 1 |
| time until all 100 miners hold the new job | 19 s, 51 s, 31 s (median 11 to 26 s) | 0.30 s, 0.33 s, 0.38 s |
| pool CPU for 3 blocks | 181.5 s | 0.8 s |
| node CPU for 3 blocks | 25.0 s | 0.5 s |
| pool peak memory | 3,688 MB | 260 MB |

- The time until all miners hold the new job is the window in which a miner still works on the old block and finds only stale shares. Against a 60 s block interval, 19 to 51 s is a large part of the interval; 0.3 s is half a percent. Without sharing, a pool with 100 connected miners and full PQ blocks does not keep up.
- More calls than miners (161 to 238 for 100 miners): the periodic refresh of the miners (every 30 s) adds to the burst at each block.
- The sharing makes the cost independent of the number of miners; it depends on the template size only (70 to 130 ms of node time per call).

Found blocks, 100 miners each find one block through the pool:

- The pool answers the miner after 1 ms (before the accounting and the block submission are finished). The node has the block after a median of 51 ms, at most 155 ms.
- The first block holds 3,315 transactions (3,989,100 WU), the second the remaining 2,685. All 6,000 transactions are mined.
- Payout: one transaction for 100 miners, 99 inputs (coinbase outputs of the pool wallet), 101 outputs, 39,393 WU. The ledger, the transaction outputs and the miner wallets agree to the lepton (24,907,999,168 lep), every ledger row is `CONFIRMED`.

Consequence for PQ: the payout transaction spends 99 coinbase outputs. With PQ signatures every input carries about 8 KB of witness. 99 PQ inputs are about 800,000 WU, twice the standard limit of 400,000 WU per transaction (see `guideline-pq-benchmarks.md`, payout case). `ppool` sends one `sendmany` for all miners; with PQ inputs this transaction is not standard and is not relayed. The pool wallet needs to consolidate its coinbase outputs or `ppool` has to split a payout into several transactions.

## Limits of these results

- Regtest, one machine. No network latency and no real ASIC hardware. The simulated miners send no work; shares carry random nonces. Block propagation between several nodes is not part of this test.
- The PQ-sized payments carry a standard P2WSH witness of the size of a PQ spend, not a PQ signature. The cost of verifying real signatures is in `guideline-pq-benchmarks.md`.
- Only `ppool` (PPLNS) is covered. `pool` (solo) and `photonpool` (solo, PPLNS, PPS) are not yet part of this test.
