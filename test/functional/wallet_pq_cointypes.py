#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test that PQ coins are found for wallets with coin type 1370 and for early wallets with coin type 0.

The PQ seed follows from the key at index 0 of the receive chain, so a wallet whose active chain is coin type 1370 and
an early wallet whose chain was coin type 0 lead to different seeds. listpqseeds names both, the active chain first.
"""
import re
from decimal import Decimal

from test_framework.descriptors import descsum_create
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

PQ_ARGS = ["-testpqactivationheight=110", "-testpqstandbyheight=2000"]


class WalletPQCoinTypesTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.wallet_names = []
        self.setup_clean_chain = True
        self.extra_args = [PQ_ARGS]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def descriptors(self, master, coin_type, active):
        out = []
        for chain in (0, 1):
            out.append({"desc": descsum_create(f"wpkh({master}/84h/{coin_type}h/0h/{chain}/*)"), "timestamp": "now",
                        "active": active, "internal": chain == 1, "range": [0, 20]})
        return out

    def blank(self, name):
        self.nodes[0].createwallet(wallet_name=name, blank=True)
        return self.nodes[0].get_wallet_rpc(name)

    def run_test(self):
        node = self.nodes[0]
        node.createwallet("miner")
        miner = node.get_wallet_rpc("miner")
        addr = miner.getnewaddress()
        self.generatetoaddress(node, 125, addr, sync_fun=self.no_op)
        node.createwallet("keysource")
        master = re.search(r"(tprv[1-9A-HJ-NP-Za-km-z]+)", node.get_wallet_rpc("keysource").listdescriptors(True)["descriptors"][0]["desc"]).group(1)

        self.log.info("An early wallet whose receive chain is coin type 0 holds PQ coins")
        old = self.blank("old")
        assert all(r["success"] for r in old.importdescriptors(self.descriptors(master, 0, True)))
        old.importpqseed()
        old_seed = old.dumppqseed()
        for p in (old.getnewpqaddress(), old.getnewpqaddress()):
            miner.sendtoaddress(p, 3)
        self.generatetoaddress(node, 1, addr, sync_fun=self.no_op)
        node.syncwithvalidationinterfacequeue()
        assert_equal(old.listpqunspent()["balance"], Decimal(6))

        self.log.info("The same keys restored with coin type 1370 active and coin type 0 kept")
        new = self.blank("new")
        res = new.importdescriptors(self.descriptors(master, 1370, True) + self.descriptors(master, 0, False))
        assert all(r["success"] for r in res), res
        seeds = new.listpqseeds()
        assert_equal(len(seeds), 2)
        assert_equal([s["active"] for s in seeds], [True, False])
        assert seeds[0]["path"].startswith("84h/1370h"), seeds
        assert seeds[1]["path"].startswith("84h/0h"), seeds
        assert_equal(seeds[1]["seed"], old_seed)
        assert seeds[0]["seed"] != old_seed

        self.log.info("The default seed (coin type 1370) finds nothing, the coin type 0 seed finds the early coins")
        plain = self.blank("plain")
        plain.importdescriptors(self.descriptors(master, 1370, True) + self.descriptors(master, 0, False))
        plain.importpqseed()
        assert_equal(plain.dumppqseed(), seeds[0]["seed"])
        plain.rescanblockchain()
        assert_equal(plain.listpqunspent()["balance"], Decimal(0))

        new.importpqseed(seeds[1]["seed"])
        new.rescanblockchain()
        assert_equal(new.listpqunspent()["balance"], Decimal(6))
        res = new.sendpq(miner.getnewaddress(), 1)
        self.generatetoaddress(node, 1, addr, sync_fun=self.no_op)
        assert new.listpqunspent()["balance"] < Decimal(6)

        self.log.info("A wallet without private keys lists no seeds and an encrypted one needs the passphrase")
        node.createwallet(wallet_name="enc", passphrase="pw")
        enc = node.get_wallet_rpc("enc")
        assert_equal(enc.walletpassphrase("pw", 100), None)
        assert_equal(len(enc.listpqseeds()), 1)
        enc.walletlock()
        try:
            enc.listpqseeds()
            raise AssertionError("locked wallet must refuse")
        except Exception as e:
            assert "walletpassphrase" in str(e)


if __name__ == '__main__':
    WalletPQCoinTypesTest(__file__).main()
