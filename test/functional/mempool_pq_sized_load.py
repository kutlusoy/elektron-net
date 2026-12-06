#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Mempool, relay and template load with payments of the size of EIP-2 (DOA-PQ).

Witness version 2 spends are not standard before activation, so the mempool cannot take
them. A P2WSH spend is standard and can carry the same witness size: 98 stack items of
80 bytes and one of 53 bytes (7,893 bytes, as in a PQ spend) plus a 100 byte script
that drops them. The outputs are real witness version 2 outputs with 40 byte programs.
This measures what the size alone costs in the mempool, in relay, in compact block
reconstruction and in the template. Signature verification is measured by
contrib/pq-bench/slhdsa_verify_bench.py.

Set PQ_TXS (default 200) for a longer run. The results are logged as "PQ-BENCH" lines.
"""

import json
import os
import time

from test_framework.messages import (
    COIN,
    COutPoint,
    CTransaction,
    CTxIn,
    CTxInWitness,
    CTxOut,
)
from test_framework.script import CScript, OP_1, OP_2, OP_DROP
from test_framework.script import sha256 as script_sha256
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_raises_rpc_error
from test_framework.wallet import MiniWallet

FANOUT = 100
INPUT_VALUE = 4_000_000
FEE = 20_000  # about 2.3 lep/vB at 8.5 kWU, above the relay minimum
EXPECTED_WEIGHT_MIN = 8_400
ITEMS = [bytes([i % 251]) * 80 for i in range(98)] + [b"\x07" * 53]
WITNESS_SCRIPT = CScript([OP_DROP] * 99 + [OP_1])


def p2wsh_script():
    return CScript([0, script_sha256(WITNESS_SCRIPT)])


def pq_script(seed):
    return CScript([OP_2, seed.to_bytes(8, "big") + bytes(32)])


class PQMempoolLoadTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 3
        self.extra_args = [
            ["-testmandatoryprunedepth=100000", "-maxmempool=1000"],
            ["-testmandatoryprunedepth=100000", "-maxmempool=1000"],
            ["-testmandatoryprunedepth=100000", "-maxmempool=5"],  # small pool to see eviction
        ]

    def log_bench(self, name, value, unit=""):
        self.log.info(f"PQ-BENCH {name}: {value}{(' ' + unit) if unit else ''}")

    def make_payment(self, outpoints, index):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(o, nSequence=0xfffffffe) for o in outpoints]
        out_value = (len(outpoints) * (self.input_value - FEE) - 2_000) // 2
        tx.vout = [CTxOut(out_value, pq_script(2 * index + 1)), CTxOut(out_value, pq_script(2 * index + 2))]
        tx.wit.vtxinwit = []
        for _ in outpoints:
            wit = CTxInWitness()
            wit.scriptWitness.stack = ITEMS + [bytes(WITNESS_SCRIPT)]
            tx.wit.vtxinwit.append(wit)
        return tx

    def run_test(self):
        total = int(os.environ.get("PQ_TXS", "200"))
        node, peer, small = self.nodes
        self.input_value = INPUT_VALUE
        self.connect_nodes(0, 2)
        wallet = MiniWallet(node)
        fanouts = -(-total // FANOUT)

        self.generate(wallet, 110 + fanouts, sync_fun=self.no_op)
        utxos = wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)[:fanouts]
        funding = []
        for n, utxo in enumerate(utxos):
            count = min(FANOUT, total - n * FANOUT)
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(COutPoint(int(utxo["txid"], 16), utxo["vout"]), nSequence=0xfffffffe)]
            tx.vout = [CTxOut(INPUT_VALUE, p2wsh_script()) for _ in range(count)]
            tx.vout.append(CTxOut(int(utxo["value"] * COIN) - count * INPUT_VALUE - 100_000, bytearray(wallet.get_output_script())))
            wallet.sign_tx(tx)
            node.sendrawtransaction(tx.serialize().hex())
            funding.append(tx)
        self.generate(node, 1)

        payments = []
        for tx in funding:
            for vout, out in enumerate(tx.vout):
                if len(payments) < total and out.nValue == INPUT_VALUE:
                    payments.append(self.make_payment([COutPoint(int(tx.txid_hex, 16), vout)], len(payments)))
        assert_equal(len(payments), total)
        weight = payments[0].get_weight()
        self.log_bench("weight of one payment", weight, "WU")
        assert weight >= EXPECTED_WEIGHT_MIN

        self.log.info("Submit to the first node")
        t0 = time.perf_counter()
        for tx in payments:
            node.sendrawtransaction(tx.serialize().hex())
        submit_s = time.perf_counter() - t0
        self.log_bench("mempool accept", f"{total / submit_s:.1f}", "payments/s")
        info = node.getmempoolinfo()
        self.log_bench("mempool bytes", info["bytes"])
        self.log_bench("mempool memory usage", info["usage"])
        assert_equal(info["size"], total)

        self.log.info("Relay to the second node")
        t0 = time.perf_counter()
        self.wait_until(lambda: peer.getmempoolinfo()["size"] == total, timeout=900)
        self.log_bench("relay time to the second node", f"{time.perf_counter() - t0:.2f}", "s")

        self.log.info("Small mempool node (-maxmempool=5)")
        small_info = small.getmempoolinfo()
        self.log_bench("small node mempool", f"{small_info['size']} of {total} payments, usage {small_info['usage']} of {small_info['maxmempool']}")
        assert small_info["usage"] <= small_info["maxmempool"]

        self.log.info("Template")
        t0 = time.perf_counter()
        template = node.getblocktemplate({"rules": ["segwit"]})
        self.log_bench("getblocktemplate", f"{(time.perf_counter() - t0) * 1000:.0f}", "ms")
        self.log_bench("getblocktemplate response", f"{len(json.dumps(template)) / 1e6:.2f}", "MB of JSON")
        t0 = time.perf_counter()
        node.getblocktemplate({"rules": ["segwit"]})
        self.log_bench("getblocktemplate, second call", f"{(time.perf_counter() - t0) * 1000:.0f}", "ms")
        # What the pool sends to a miner: the coinbase and the merkle branch, not the payments.
        n_tx = len(template["transactions"]) + 1
        self.log_bench("merkle branch length for the stratum job", f"{max(1, (n_tx - 1).bit_length())} hashes, {max(1, (n_tx - 1).bit_length()) * 32} bytes")
        self.log_bench("template payments", len(template["transactions"]))
        self.log_bench("template weight", sum(t["weight"] for t in template["transactions"]), "WU")

        self.log.info("Pool load: one template per payout address against the batch call")
        for k in (1, 10, 50):
            scripts = ["0014" + os.urandom(20).hex() for _ in range(k)]
            t0 = time.perf_counter()
            batch = node.getattestationbatch({"candidates": [{"outputs": [{"scriptPubKey": sc}]} for sc in scripts]})
            batch_s = time.perf_counter() - t0
            self.log_bench(f"batch call, {k} payout addresses", f"{batch_s * 1000:.0f} ms, {len(json.dumps(batch)) / 1e6:.2f} MB of JSON, {len(batch['transactions'])} payments in the template")
        for k in (1, 10):
            t0 = time.perf_counter()
            size = 0
            for _ in range(k):
                size += len(json.dumps(node.getblocktemplate({"rules": ["segwit"], "coinbaseaddress": wallet.get_address()})))
            self.log_bench(f"one getblocktemplate per address, {k} addresses", f"{(time.perf_counter() - t0) * 1000:.0f} ms, {size / 1e6:.1f} MB of JSON")

        self.log.info("Mine and propagate full blocks (compact blocks)")
        rounds = 0
        while node.getmempoolinfo()["size"] > 0:
            t0 = time.perf_counter()
            block_hash = self.generate(node, 1, sync_fun=self.no_op)[0]
            built = time.perf_counter() - t0
            block = node.getblock(block_hash, 1)
            t0 = time.perf_counter()
            self.wait_until(lambda: peer.getbestblockhash() == block_hash, timeout=120)
            prop = time.perf_counter() - t0
            rounds += 1
            self.log_bench(f"block {rounds}", f"{len(block['tx']) - 1} payments, weight {block['weight']}, built {built * 1000:.0f} ms, reached the second node after {prop * 1000:.0f} ms")
            assert block["weight"] <= 4_000_000
        self.sync_blocks()
        assert_equal(node.getbestblockhash(), peer.getbestblockhash())
        self.log_bench("blocks needed", rounds)


        self.log.info("Payout: many inputs in one payment (a miner paying out 500 ELEK from 5 ELEK coins)")
        limit_inputs = 400_000 // 8_200  # about 48 inputs fit the standard weight of 400,000 WU
        self.generate(wallet, 101 + 1, sync_fun=self.no_op)
        utxo = wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)[0]
        count = limit_inputs + 6
        each = min(INPUT_VALUE, (int(utxo["value"] * COIN) - 100_000) // (count + 1))
        self.input_value = each
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(COutPoint(int(utxo["txid"], 16), utxo["vout"]), nSequence=0xfffffffe)]
        tx.vout = [CTxOut(each, p2wsh_script()) for _ in range(count)]
        tx.vout.append(CTxOut(int(utxo["value"] * COIN) - count * each - 100_000, bytearray(wallet.get_output_script())))
        wallet.sign_tx(tx)
        node.sendrawtransaction(tx.serialize().hex())
        self.generate(node, 1)
        coins = [COutPoint(int(tx.txid_hex, 16), v) for v in range(count)]
        accepted = 0
        for n in range(1, count + 1):
            payment = self.make_payment(coins[:n], 0)
            if payment.get_weight() > 400_000:
                break
            accepted = n
        self.log_bench("[payout] largest payment under the standard weight limit", f"{accepted} inputs, {self.make_payment(coins[:accepted], 0).get_weight()} WU")
        node.sendrawtransaction(self.make_payment(coins[:accepted], 0).serialize().hex())
        too_big = self.make_payment(coins[:accepted + 1], 0)
        self.log_bench("[payout] one input more", f"{too_big.get_weight()} WU")
        assert_raises_rpc_error(-26, "tx-size", node.sendrawtransaction, too_big.serialize().hex())
        self.log_bench("[payout] 500 ELEK from 5 ELEK coins", f"100 inputs, about {100 * 8_060 + 450} WU, {100 * 8_060 / 4_000_000 * 100:.0f} % of a block, needs {-(-100 // accepted)} payments of at most {accepted} inputs in the mempool")
        self.generate(node, 1)

        self.log.info("Baseline: the same number of small transactions")
        self.generate(wallet, 101 + fanouts, sync_fun=self.no_op)
        self.generate(wallet, 101 + fanouts, sync_fun=self.no_op)
        small_utxos = []
        for _ in range(fanouts):
            res = wallet.send_self_transfer_multi(from_node=node, num_outputs=FANOUT)
            small_utxos.extend(res["new_utxos"])
        self.generate(node, 1)
        small_utxos = small_utxos[:total]
        t0 = time.perf_counter()
        for utxo in small_utxos:
            wallet.send_self_transfer(from_node=node, utxo_to_spend=utxo)
        self.log_bench("small transactions accepted", f"{len(small_utxos) / (time.perf_counter() - t0):.1f}", "tx/s")
        t0 = time.perf_counter()
        self.wait_until(lambda: peer.getmempoolinfo()["size"] == len(small_utxos), timeout=900)
        small_s = time.perf_counter() - t0
        self.log_bench("relay time of the small transactions", f"{small_s:.2f}", "s")
        self.log_bench("relay rate of the small transactions", f"{len(small_utxos) / max(small_s, 1e-3):.1f}", "tx/s")


if __name__ == '__main__':
    PQMempoolLoadTest(__file__).main()
