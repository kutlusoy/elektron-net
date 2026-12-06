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

Set PQ_TXS (default 100) for a longer run, for example PQ_TXS=5000. The results are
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

    def make_payment(self, outpoint, value, index):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(outpoint, nSequence=0xfffffffe)]
        out_value = (value - FEE) // 2
        tx.vout = [CTxOut(out_value, pq_script(2 * index + 1)), CTxOut(out_value, pq_script(2 * index + 2))]
        signature = (index.to_bytes(8, "big") * (SIGNATURE_BYTES // 8 + 1))[:SIGNATURE_BYTES]
        pubkey = bytes(PUBKEY_BYTES)
        tx.wit.vtxinwit = [CTxInWitness()]
        tx.wit.vtxinwit[0].scriptWitness.stack = [signature, pubkey]
        return tx

    def run_test(self):
        total = int(os.environ.get("PQ_TXS", "100"))
        node, peer = self.nodes
        wallet = MiniWallet(node)
        fanouts = -(-total // FANOUT)

        self.log.info(f"Mine funds for {fanouts} funding transactions")
        self.generate(wallet, 110 + fanouts, sync_fun=self.no_op)
        utxos = wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)[:fanouts]
        assert_equal(len(utxos), fanouts)

        self.log.info("Create the PQ outputs")
        fund_txs = []
        for n, utxo in enumerate(utxos):
            count = min(FANOUT, total - n * FANOUT)
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(COutPoint(int(utxo["txid"], 16), utxo["vout"]), nSequence=0xfffffffe)]
            tx.vout = [CTxOut(PQ_OUTPUT_VALUE, pq_script(1_000_000 + n * FANOUT + i)) for i in range(count)]
            tx.vout.append(CTxOut(int(utxo["value"] * COIN) - count * PQ_OUTPUT_VALUE - 100_000, bytearray(wallet.get_output_script())))
            wallet.sign_tx(tx)
            node.sendrawtransaction(tx.serialize().hex())
            fund_txs.append(tx)
        self.generate(node, 1, sync_fun=lambda: self.sync_all())

        self.log.info(f"Build {total} payments of the size of a PQ payment")
        payments = []
        t0 = time.perf_counter()
        index = 0
        for tx in fund_txs:
            for vout, out in enumerate(tx.vout):
                if len(payments) >= total:
                    break
                if out.nValue != PQ_OUTPUT_VALUE:
                    continue
                payments.append(self.make_payment(COutPoint(int(tx.txid_hex, 16), vout), out.nValue, index))
                index += 1
        build_s = time.perf_counter() - t0
        assert_equal(len(payments), total)
        self.log_bench("payments built", total)
        self.log_bench("build time", f"{build_s:.2f}", "s")

        weight = payments[0].get_weight()
        self.log_bench("weight of one payment", weight, "WU")
        self.log_bench("serialized size of one payment", len(payments[0].serialize()), "bytes")
        assert_equal(weight, EXPECTED_WEIGHT)
        per_block_ceiling = (MAX_BLOCK_WEIGHT - 4_000) // EXPECTED_WEIGHT
        self.log_bench("arithmetic ceiling per block", per_block_ceiling, "payments")

        # The mempool always checks with the standard script flags, which reject witness
        # version 2 before activation. The payments therefore go into blocks directly.
        self.log.info("Mine the payments in blocks of the maximum size")
        address = wallet.get_address()
        blocks = []
        t_mine = time.perf_counter()
        for start in range(0, total, per_block_ceiling):
            chunk = payments[start:start + per_block_ceiling]
            t0 = time.perf_counter()
            res = node.generateblock(address, [tx.serialize().hex() for tx in chunk], called_by_framework=True)
            elapsed = time.perf_counter() - t0
            block = node.getblock(res["hash"], 1)
            blocks.append((block, elapsed))
            self.log_bench(f"block {len(blocks)}", f"{len(block['tx']) - 1} payments, weight {block['weight']}, size {block['size']}, built and connected in {elapsed * 1000:.0f} ms")
            assert block["weight"] <= MAX_BLOCK_WEIGHT
        mined = sum(len(b["tx"]) - 1 for b, _ in blocks)
        assert_equal(mined, total)
        self.log_bench("blocks needed", len(blocks))
        self.log_bench("mining time", f"{time.perf_counter() - t_mine:.2f}", "s")
        self.log_bench("payments per second of block building", f"{total / (time.perf_counter() - t_mine):.1f}")

        self.log.info("One more payment does not fit into a block")
        if total > per_block_ceiling:
            over = payments[:per_block_ceiling + 1]
            try:
                node.generateblock(address, [tx.serialize().hex() for tx in over], called_by_framework=True)
            except Exception as e:
                self.log_bench("block with one payment too many", "rejected")
            else:
                raise AssertionError("an oversized block was accepted")

        self.log.info("The second node follows the chain")
        t0 = time.perf_counter()
        self.sync_blocks(timeout=600)
        self.log_bench("sync of the blocks", f"{time.perf_counter() - t0:.2f}", "s")
        assert_equal(peer.getbestblockhash(), node.getbestblockhash())

        stats = node.gettxoutsetinfo()
        self.log_bench("UTXO set after the run", f"{stats['txouts']} outputs, {stats['disk_size']} bytes")
        self.log_bench("transactions per second at 60 s blocks (arithmetic)", f"{per_block_ceiling / 60:.2f}")


if __name__ == '__main__':
    PQSizedTransactionsTest(__file__).main()
