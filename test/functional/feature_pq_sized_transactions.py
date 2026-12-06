#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Load test with transactions of the size of EIP-2 (DOA-PQ) payments.

There is no PQ verifier yet. An output with witness version 2 and a 40 byte program is
not restricted by consensus before activation, so a spend with the witness of a PQ
payment (a signature of 7,856 bytes and a public key of 32 bytes, SLH-DSA-SHA2-128s)
has the size of a real one. This test builds such payments and measures what size alone
costs: block assembly with the UTXO attestation, block connection and propagation between
nodes. The mempool cannot be measured this way: it checks with the standard script
flags, which reject witness version 2 before activation.

It does not measure signature verification. That needs the verifier of the PQ branch.

Set PQ_TXS (payments per shape, default 100) for a longer run, for example PQ_TXS=5000,
and PQ_INPUTS (default 1,2,5,10,48,100; 100 inputs is a payout of 500 ELEK from 5 ELEK coins) for the numbers of inputs per payment. The results are
logged as "PQ-BENCH" lines.
"""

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
from test_framework.script import CScript, OP_2
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal
from test_framework.wallet import MiniWallet

SIGNATURE_BYTES = 7856  # SLH-DSA-SHA2-128s
PUBKEY_BYTES = 32
PROGRAM_BYTES = 40  # 8 byte locator and 32 byte commitment
FANOUT = 100  # PQ outputs per funding transaction
PQ_OUTPUT_VALUE = 4_000_000  # leptons
FEE = 5_000  # leptons per payment, about 2.3 lep/vB
EXPECTED_WEIGHT = 8507  # one input, two PQ outputs, see the research paper
MAX_BLOCK_WEIGHT = 4_000_000
VERIFY_MS = 0.88  # SLH-DSA-SHA2-128s, see contrib/pq-bench/slhdsa_verify_bench.py


def pq_script(seed):
    program = seed.to_bytes(8, "big") + bytes(32)
    return CScript([OP_2, program[:PROGRAM_BYTES]])


class PQSizedTransactionsTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 2
        self.extra_args = [["-acceptnonstdtxn=1", "-testmandatoryprunedepth=100000", "-maxmempool=1000"]] * 2

    def log_bench(self, name, value, unit=""):
        self.log.info(f"PQ-BENCH {name}: {value}{(' ' + unit) if unit else ''}")

    def make_payment(self, outpoints, values, index):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(o, nSequence=0xfffffffe) for o in outpoints]
        out_value = (sum(values) - FEE * len(outpoints)) // 2
        tx.vout = [CTxOut(out_value, pq_script(2 * index + 1)), CTxOut(out_value, pq_script(2 * index + 2))]
        pubkey = bytes(PUBKEY_BYTES)
        tx.wit.vtxinwit = []
        for n in range(len(outpoints)):
            wit = CTxInWitness()
            signature = ((index * 64 + n).to_bytes(8, "big") * (SIGNATURE_BYTES // 8 + 1))[:SIGNATURE_BYTES]
            wit.scriptWitness.stack = [signature, pubkey]
            tx.wit.vtxinwit.append(wit)
        return tx

    def run_shape(self, wallet, n_inputs, total):
        """Mine `total` payments with `n_inputs` PQ inputs each, in blocks as full as possible."""
        node, peer = self.nodes
        outputs_needed = total * n_inputs
        fanouts = -(-outputs_needed // FANOUT)
        self.generate(wallet, 101 + fanouts, sync_fun=self.no_op)
        utxos = wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)[:fanouts]
        assert_equal(len(utxos), fanouts)
        fund_txs = []
        for n, utxo in enumerate(utxos):
            count = min(FANOUT, outputs_needed - n * FANOUT)
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(COutPoint(int(utxo["txid"], 16), utxo["vout"]), nSequence=0xfffffffe)]
            # The subsidy halves every 150 blocks on regtest, so the outputs follow the funds.
            each = min(PQ_OUTPUT_VALUE, (int(utxo["value"] * COIN) - 100_000) // (count + 1))
            tx.vout = [CTxOut(each, pq_script(1_000_000 + n * FANOUT + i)) for i in range(count)]
            tx.vout.append(CTxOut(int(utxo["value"] * COIN) - count * each - 100_000, bytearray(wallet.get_output_script())))
            wallet.sign_tx(tx)
            node.sendrawtransaction(tx.serialize().hex())
            fund_txs.append(tx)
        self.generate(node, 1, sync_fun=lambda: self.sync_all())

        coins = [(COutPoint(int(tx.txid_hex, 16), v), o.nValue) for tx in fund_txs for v, o in enumerate(tx.vout) if o.scriptPubKey[:1] == bytes([OP_2])]
        payments = []
        for i in range(total):
            chunk = coins[i * n_inputs:(i + 1) * n_inputs]
            payments.append(self.make_payment([c[0] for c in chunk], [c[1] for c in chunk], len(payments)))
        weight = payments[0].get_weight()
        per_block = (MAX_BLOCK_WEIGHT - 4_000) // weight
        tag = f"{n_inputs} input(s)"
        self.log_bench(f"[{tag}] weight of one payment", f"{weight} WU, {len(payments[0].serialize())} bytes")
        self.log_bench(f"[{tag}] payments per block", f"{per_block} ({per_block * n_inputs} signatures)")
        self.log_bench(f"[{tag}] payments per second at 60 s blocks", f"{per_block / 60:.2f} ({per_block * n_inputs / 60:.2f} signatures/s)")
        self.log_bench(f"[{tag}] verification of a full block at {VERIFY_MS} ms", f"{per_block * n_inputs * VERIFY_MS / 1000:.2f} s")
        if n_inputs == 1:
            assert_equal(weight, EXPECTED_WEIGHT)
        # The standard policy limit for one transaction is 400,000 WU, the consensus limit is the block.
        self.log_bench(f"[{tag}] fits the standard transaction weight limit", weight <= 400_000)

        address = wallet.get_address()
        blocks = []
        t_mine = time.perf_counter()
        for start in range(0, total, per_block):
            chunk = payments[start:start + per_block]
            t0 = time.perf_counter()
            res = node.generateblock(address, [tx.serialize().hex() for tx in chunk], called_by_framework=True)
            elapsed = time.perf_counter() - t0
            block = node.getblock(res["hash"], 1)
            blocks.append((block, elapsed))
            self.log_bench(f"[{tag}] block {len(blocks)}", f"{len(block['tx']) - 1} payments, weight {block['weight']}, built and connected in {elapsed * 1000:.0f} ms")
            assert block["weight"] <= MAX_BLOCK_WEIGHT
        assert_equal(sum(len(b["tx"]) - 1 for b, _ in blocks), total)
        self.log_bench(f"[{tag}] block building", f"{total / (time.perf_counter() - t_mine):.1f} payments/s")
        if total > per_block:
            try:
                node.generateblock(address, [tx.serialize().hex() for tx in payments[:per_block + 1]], called_by_framework=True)
            except Exception:
                self.log_bench(f"[{tag}] block with one payment too many", "rejected")
            else:
                raise AssertionError("an oversized block was accepted")
        t0 = time.perf_counter()
        self.sync_blocks(timeout=600)
        self.log_bench(f"[{tag}] sync of the blocks", f"{time.perf_counter() - t0:.2f}", "s")
        assert_equal(peer.getbestblockhash(), node.getbestblockhash())

    def run_test(self):
        total = int(os.environ.get("PQ_TXS", "100"))
        shapes = [int(x) for x in os.environ.get("PQ_INPUTS", "1,2,5,10,48,100").split(",")]
        wallet = MiniWallet(self.nodes[0])
        self.generate(wallet, 10, sync_fun=self.no_op)
        for n_inputs in shapes:
            self.log.info(f"Payments with {n_inputs} input(s)")
            self.run_shape(wallet, n_inputs, total)
        stats = self.nodes[0].gettxoutsetinfo()
        self.log_bench("UTXO set after the run", f"{stats['txouts']} outputs")


if __name__ == '__main__':
    PQSizedTransactionsTest(__file__).main()
