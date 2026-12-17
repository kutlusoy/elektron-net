#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test EIP-2 PQ wallets on a mixed network and under load.

Five regtest nodes with the profiles of the full node and of the mobile node run together:
a full node with wallet, a mobile foreground node (blocks only), a pruned mobile node, a node
without wallet and a node that does not know EIP-2 (old rules). PQ outputs are funded and spent in
bulk across the activation and the standby switch, with reorgs in between. All nodes that enforce
the rules must agree on the chain and on the UTXO set, the old node must follow the same chain.
"""
from decimal import Decimal

from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

ACTIVATION = 110
STANDBY = 200
PQ_ARGS = [f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}"]


class WalletPQNetworkTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 5
        self.wallet_names = []
        self.setup_clean_chain = True
        self.extra_args = [
            PQ_ARGS + ["-dbcache=128", "-maxmempool=50"],                       # full node, balanced profile
            PQ_ARGS + ["-dbcache=64", "-maxmempool=30", "-blocksonly=1"],       # mobile foreground profile
            PQ_ARGS + ["-dbcache=64", "-prune=550", "-fastprune"],              # pruned mobile node
            PQ_ARGS + ["-disablewallet"],                                       # validator without wallet
            ["-dbcache=64"],                                                    # old rules, no EIP-2
        ]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def setup_network(self):
        self.setup_nodes()
        for i in range(self.num_nodes):
            for j in range(i + 1, self.num_nodes):
                self.connect_nodes(i, j)

    def sync(self):
        self.sync_blocks()

    def agree(self):
        tips = {n.getbestblockhash() for n in self.nodes}
        assert_equal(len(tips), 1)
        # nodes that enforce the rules and keep all blocks must have the same UTXO set
        h = {self.nodes[i].gettxoutsetinfo()["hash_serialized_3"] for i in (0, 1, 3, 4)}
        assert_equal(len(h), 1)

    def run_test(self):
        full, mob, pruned, plain, old = self.nodes
        full.createwallet("f")
        mob.createwallet("m")
        pruned.createwallet("p")
        wf, wm, wp = (n.get_wallet_rpc(w) for n, w in ((full, "f"), (mob, "m"), (pruned, "p")))
        mine = wf.getnewaddress()
        self.generatetoaddress(full, 130, mine, sync_fun=self.sync)
        self.sync()
        self.agree()

        self.log.info("Fund PQ addresses of three different wallets in bulk (one transaction each)")
        addrs = {w: [w.getnewpqaddress() for _ in range(15)] for w in (wf, wm, wp)}
        for w, lst in addrs.items():
            wf.sendmany("", {a: 1 for a in lst})
        self.generatetoaddress(full, 1, mine, sync_fun=self.sync)
        self.sync()
        for w in (wf, wm, wp):
            assert_equal(len(w.listpqunspent()["unspent"]), 15)
            assert_equal(w.listpqunspent()["balance"], Decimal(15))
        self.agree()

        self.log.info("Load: 40 PQ spends from the full node wallet, chained and in batches")
        for batch in range(4):
            for _ in range(10):
                wf.sendpq(wm.getnewpqaddress(), Decimal("0.3"), 2)
            self.generatetoaddress(full, 1, mine, sync_fun=self.sync)
            self.sync()
        self.agree()
        assert wm.listpqunspent()["balance"] >= Decimal(15) + Decimal("11.9")

        self.log.info("Mobile blocks-only node sends, mines its own transactions, everyone follows")
        for _ in range(8):
            r = wm.sendpq(wp.getnewpqaddress(), Decimal("0.2"), 2)
            # a blocks-only node does not broadcast wallet transactions, the mobile app submits them itself
            mob.sendrawtransaction(wm.gettransaction(r["txid"])["hex"])
        self.generatetoaddress(mob, 1, wm.getnewaddress(), sync_fun=self.no_op)
        self.sync()
        self.agree()
        assert wp.listpqunspent()["balance"] >= Decimal(15) + Decimal("1.6")

        self.log.info("Pruned node spends as well")
        for _ in range(5):
            wp.sendpq(wf.getnewpqaddress(), Decimal("0.2"), 2)
        self.generatetoaddress(pruned, 1, wp.getnewaddress(), sync_fun=self.no_op)
        self.sync()
        self.agree()

        self.log.info("Reorg before the standby height: wallets stay consistent")
        tip = full.getblockcount()
        wf.sendpq(wm.getnewpqaddress(), 1, 2)
        self.generatetoaddress(full, 1, mine, sync_fun=self.sync)
        self.sync()
        before = wm.listpqunspent()["balance"]
        full.invalidateblock(full.getbestblockhash())
        mob.invalidateblock(mob.getbestblockhash())
        self.generatetoaddress(full, 2, wf.getnewaddress(), sync_fun=self.no_op)
        self.sync()
        self.agree()
        self.log.info(f"  m balance {before} -> {wm.listpqunspent()['balance']} after reorg")

        self.log.info("Switch to the standby suite: all wallets sign with SLH-DSA-SHA2-128s")
        self.generatetoaddress(full, STANDBY - 1 - full.getblockcount(), mine, sync_fun=self.sync)
        self.sync()
        for w in (wf, wm, wp):
            assert_equal(w.listpqunspent()["standby"], True)
        for _ in range(6):
            r = wf.sendpq(wm.getnewpqaddress(), Decimal("0.2"), 2)
            assert_equal(r["suite"], "SLH-DSA-SHA2-128s")
        r = wm.sendpq(wp.getnewpqaddress(), Decimal("0.2"), 2)
        assert_equal(r["suite"], "SLH-DSA-SHA2-128s")
        mob.sendrawtransaction(wm.gettransaction(r["txid"])["hex"])
        self.generatetoaddress(mob, 1, wm.getnewaddress(), sync_fun=self.no_op)
        self.sync()
        self.agree()

        self.log.info("Reorg across the standby height and more load afterwards")
        full.invalidateblock(full.getblockhash(STANDBY - 1))
        mob.invalidateblock(mob.getblockhash(STANDBY - 1))
        assert_equal(wf.listpqunspent()["standby"], False)
        self.generatetoaddress(full, 3, wf.getnewaddress(), sync_fun=self.no_op)
        self.sync()
        self.generatetoaddress(full, 5, mine, sync_fun=self.sync)
        self.sync()
        for _ in range(6):
            wf.sendpq(wp.getnewpqaddress(), Decimal("0.1"), 2)
        self.generatetoaddress(full, 1, mine, sync_fun=self.sync)
        self.sync()
        self.agree()

        self.log.info("The old node followed the same chain without enforcing EIP-2")
        assert_equal(old.getblockcount(), full.getblockcount())
        for n in self.nodes:
            assert_equal(n.getblockcount(), full.getblockcount())

        self.log.info("Restart all nodes: wallets and chain state survive")
        confirmed = lambda w: sum((u["amount"] for u in w.listpqunspent()["unspent"] if u["confirmations"] > 0), Decimal(0))
        bal = {w: confirmed(w) for w in (wf, wm, wp)}
        for i, name in ((0, "f"), (1, "m"), (2, "p")):
            self.restart_node(i, self.extra_args[i])
            self.nodes[i].loadwallet(name)
        wf, wm, wp = (self.nodes[i].get_wallet_rpc(n) for i, n in ((0, "f"), (1, "m"), (2, "p")))
        assert_equal([confirmed(wf), confirmed(wm), confirmed(wp)], list(bal.values()))


if __name__ == '__main__':
    WalletPQNetworkTest(__file__).main()
