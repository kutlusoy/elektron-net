#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test receiving and sending native PQ outputs (EIP-2) with the Core wallet.

The wallet derives PQ addresses from its own seed, recognizes payments to them, signs spends with the
suite that is authorized at the height of the next block and survives encryption, restarts and a
restore from the seed.
"""
from decimal import Decimal

from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_raises_rpc_error

ACTIVATION = 110
STANDBY = 150


class WalletPQSendTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.setup_clean_chain = True
        self.extra_args = [[f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}"]] * 2

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def run_test(self):
        a, b = self.nodes
        a.createwallet("a")
        b.createwallet("b")
        wa, wb = a.get_wallet_rpc("a"), b.get_wallet_rpc("b")
        mine = wa.getnewaddress()
        self.generatetoaddress(a, 120, mine)
        self.sync_all()

        self.log.info("Fund a PQ address of node a from the normal balance")
        pq1 = wa.getnewpqaddress("first")
        assert pq1.startswith("rbe1z")
        assert wa.validateaddress(pq1)["ispq"]
        wa.sendtoaddress(pq1, 5)
        self.generatetoaddress(a, 1, mine)
        unspent = wa.listpqunspent()
        assert_equal(unspent["balance"], Decimal(5))
        assert_equal(len(unspent["unspent"]), 1)
        assert_equal(unspent["standby"], False)

        self.log.info("A normal send still works with PQ coins in the wallet")
        wa.sendtoaddress(wb.getnewaddress(), 1)
        self.generatetoaddress(a, 1, mine)
        assert_equal(wa.listpqunspent()["balance"], Decimal(5))

        self.log.info("Send from PQ outputs to another wallet's PQ address (ML-DSA-44 leaf)")
        pqb = wb.getnewpqaddress("from a")
        res = wa.sendpq(pqb, 2, 2)
        assert_equal(res["suite"], "ML-DSA-44")
        assert a.getmempoolentry(res["txid"])
        self.sync_all()
        self.generatetoaddress(a, 1, mine)
        self.sync_all()
        assert_equal(wb.listpqunspent()["balance"], Decimal(2))
        change = wa.listpqunspent()["unspent"]
        assert_equal(len(change), 1)
        assert change[0]["address"] != pq1
        assert abs(change[0]["amount"] - (Decimal(3) - Decimal(res["fee"]))) < Decimal("0.00000001")

        self.log.info("Send from PQ outputs to a normal address, subtracting the fee")
        out = wa.sendpq(wb.getnewaddress(), 1, None, True)
        self.generatetoaddress(a, 1, mine)
        self.sync_all()

        self.log.info("Insufficient PQ funds are refused")
        assert_raises_rpc_error(-4, "Insufficient PQ funds", wb.sendpq, mine, 50)

        self.log.info("Encrypted wallet: seed is stored encrypted, receiving works while locked")
        b.createwallet(wallet_name="enc", passphrase="pw")
        we = b.get_wallet_rpc("enc")
        assert_raises_rpc_error(-13, "walletpassphrase", we.getnewpqaddress)
        we.walletpassphrase("pw", 600)
        pqe = we.getnewpqaddress()
        we.walletlock()
        wa.sendpq(pqe, 1)
        self.generatetoaddress(a, 1, mine)
        self.sync_all()
        assert_equal(we.listpqunspent()["balance"], Decimal(1))
        assert_raises_rpc_error(-13, "walletpassphrase", we.sendpq, mine, Decimal("0.1"))
        assert_raises_rpc_error(-13, "walletpassphrase", we.dumppqseed)
        we.walletpassphrase("pw", 600)
        seed_e = we.dumppqseed()
        assert_equal(len(seed_e), 64)
        we.sendpq(mine, Decimal("0.5"))
        self.generatetoaddress(a, 1, mine)
        self.sync_all()

        self.log.info("Restart keeps PQ state")
        before = wa.listpqunspent()["balance"]
        self.restart_node(0, self.extra_args[0])
        self.connect_nodes(0, 1)
        a.loadwallet("a")
        wa = a.get_wallet_rpc("a")
        assert_equal(wa.listpqunspent()["balance"], before)
        seed_a = wa.dumppqseed()

        self.log.info("Restore from the seed in a blank wallet and rescan")
        a.createwallet(wallet_name="restored", blank=True)
        wr = a.get_wallet_rpc("restored")
        wr.importpqseed(seed_a)
        wr.rescanblockchain()
        assert_equal(wr.listpqunspent()["balance"], before)
        assert_raises_rpc_error(-4, "already has a PQ seed", wr.importpqseed, seed_a)
        assert_equal(wr.getnewpqaddress("x") != pq1, True)

        self.log.info("Restore from the master key alone: descriptors imported, PQ seed follows from them")
        a.createwallet(wallet_name="fromkey", blank=True)
        wk = a.get_wallet_rpc("fromkey")
        descs = [d for d in wa.listdescriptors(True)["descriptors"] if d["active"]]
        wk.importdescriptors([{"desc": d["desc"], "timestamp": 0, "active": True, "internal": d["internal"], "range": d.get("range", [0, 0])} if "range" in d else {"desc": d["desc"], "timestamp": 0, "active": True, "internal": d["internal"]} for d in descs])
        wk.importpqseed()
        wk.rescanblockchain()
        assert_equal(wk.dumppqseed(), seed_a)
        assert_equal(wk.listpqunspent()["balance"], before)

        self.log.info("Standby switch: the wallet signs with SLH-DSA-SHA2-128s from the standby height")
        tip = a.getblockcount()
        self.generatetoaddress(a, STANDBY - 1 - tip, mine)
        assert_equal(a.getblockcount(), STANDBY - 1)
        assert_equal(wa.listpqunspent()["standby"], True)
        res = wa.sendpq(mine, Decimal("0.2"))
        assert_equal(res["suite"], "SLH-DSA-SHA2-128s")
        self.generatetoaddress(a, 1, mine)
        tx = a.getrawtransaction(res["txid"], True, a.getbestblockhash())
        assert len(tx["vin"][0]["txinwitness"][1]) // 2 == 7856



if __name__ == '__main__':
    WalletPQSendTest(__file__).main()
