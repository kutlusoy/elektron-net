#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Stress the PQ wallet (EIP-2): many outputs, maximal inputs, weight limits, rapid spends, invalid spends.

Two nodes, a wallet node and a validator. Transactions with dozens of PQ inputs come close to the
standard weight limit with ML-DSA-44 and exceed it much sooner with SLH-DSA-SHA2-128s.
"""
from decimal import Decimal

from test_framework.messages import CTransaction, from_hex
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_greater_than, assert_raises_rpc_error

ACTIVATION = 110
STANDBY = 260


class WalletPQStressTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.wallet_names = []
        self.setup_clean_chain = True
        self.extra_args = [[f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}", "-maxmempool=100"]] * 2

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def weight(self, node, txid):
        return node.getmempoolentry(txid)["weight"] if txid in node.getrawmempool() else node.getrawtransaction(txid, True, node.getbestblockhash())["weight"]

    def run_test(self):
        a, b = self.nodes
        a.createwallet("w")
        w = a.get_wallet_rpc("w")
        mine = w.getnewaddress()
        self.generatetoaddress(a, 130, mine)

        self.log.info("Fund 120 PQ outputs in four transactions")
        for _ in range(4):
            w.sendmany("", {w.getnewpqaddress(): Decimal("0.5") for _ in range(30)})
        self.generatetoaddress(a, 1, mine)
        assert_equal(len(w.listpqunspent()["unspent"]), 120)

        self.log.info("Consolidate many ML-DSA-44 inputs in one transaction")
        r = w.sendpq(w.getnewpqaddress(), Decimal("27"), 2)
        weight = self.weight(a, r["txid"])
        self.log.info(f"  weight {weight} of 400000")
        assert_greater_than(400000, weight)
        assert_greater_than(weight, 150000)
        self.generatetoaddress(a, 1, mine)
        assert_equal(b.getblockcount(), a.getblockcount())

        self.log.info("Rapid fire: a chain of unconfirmed PQ spends")
        for _ in range(20):
            w.sendpq(w.getnewpqaddress(), Decimal("0.25"), 2)
        assert_equal(len(a.getrawmempool()), 20)
        self.generatetoaddress(a, 1, mine)
        assert_equal(len(a.getrawmempool()), 0)

        self.log.info("A spend with a damaged signature is refused in a block")
        r = w.sendpq(mine, Decimal("0.1"), 2)
        raw = w.gettransaction(r["txid"])["hex"]
        bad = from_hex(CTransaction(), raw)
        sig = bytearray(bad.wit.vtxinwit[0].scriptWitness.stack[1])
        sig[100] ^= 1
        bad.wit.vtxinwit[0].scriptWitness.stack[1] = bytes(sig)
        assert_raises_rpc_error(-25, "TestBlockValidity failed", self.generateblock, a, mine, [bad.serialize().hex()], sync_fun=self.no_op)
        self.generatetoaddress(a, 1, mine)

        self.log.info("Fund again before the standby height, then cross it with many coins")
        w.sendmany("", {w.getnewpqaddress(): Decimal("0.5") for _ in range(30)})
        self.generatetoaddress(a, STANDBY - 1 - a.getblockcount(), mine)
        assert_equal(w.listpqunspent()["standby"], True)
        coins = len(w.listpqunspent()["unspent"])
        balance = w.listpqunspent()["balance"]
        self.log.info(f"  {coins} PQ coins, balance {balance}")

        self.log.info("SLH-DSA-SHA2-128s inputs are bound by the standard weight, the wallet says so")
        assert_raises_rpc_error(-4, "Too many PQ inputs", w.sendpq, mine, balance - Decimal("1"), 2)
        r = w.sendpq(w.getnewpqaddress(), Decimal("15"), 2)
        assert_equal(r["suite"], "SLH-DSA-SHA2-128s")
        weight = self.weight(a, r["txid"])
        self.log.info(f"  weight {weight} of 400000")
        assert_greater_than(400000, weight)
        self.generatetoaddress(a, 1, mine)
        for _ in range(10):
            w.sendpq(w.getnewpqaddress(), Decimal("0.2"), 2)
        self.generatetoaddress(a, 1, mine)
        assert_equal(a.getbestblockhash(), b.getbestblockhash())
        assert_equal(a.gettxoutsetinfo()["hash_serialized_3"], b.gettxoutsetinfo()["hash_serialized_3"])


if __name__ == '__main__':
    WalletPQStressTest(__file__).main()
