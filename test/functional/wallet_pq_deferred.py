#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""PQ recovery that cannot run at import time (EIP-2).

A seed imported during the initial block download is stored as a pending recovery. It survives restarts and interrupted
UTXO scans and completes once the node has a synced UTXO set.
"""
from test_framework.segwit_addr import encode_segwit_address
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_raises_rpc_error

from wallet_pq_vectors import model_program

ACTIVATION = 110
PQ_ARGS = [f"-testpqactivationheight={ACTIVATION}"]
SEED = bytes(range(64, 96))
INDEXES = [30, 1500, 70000]


class WalletPQDeferredTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.wallet_names = []
        self.setup_clean_chain = True
        self.extra_args = [PQ_ARGS, PQ_ARGS]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def setup_network(self):
        self.setup_nodes()

    def mine(self, n):
        self.generatetoaddress(self.nodes[0], n, self.miner.getnewaddress(), sync_fun=self.no_op)
        self.nodes[0].syncwithvalidationinterfacequeue()

    def run_test(self):
        a, b = self.nodes
        a.createwallet("miner")
        self.miner = a.get_wallet_rpc("miner")
        g = bytes.fromhex(a.getblockhash(0))
        self.mine(210)
        for i in INDEXES:
            self.miner.sendtoaddress(encode_segwit_address("rbe", 2, model_program(SEED, g, i)), 1)
        self.mine(10)

        self.log.info("Import the seed on a node that has no chain yet: the recovery is pending")
        b.createwallet(wallet_name="w", blank=True)
        b.get_wallet_rpc("w").importpqseed(SEED.hex())
        self.log.info("Importing again resumes the pending recovery, a different seed is refused")
        b.get_wallet_rpc("w").importpqseed(SEED.hex())
        assert_raises_rpc_error(-4, "different PQ seed", b.get_wallet_rpc("w").importpqseed, "11" * 32)

        self.log.info("Restart before the recovery can run, with scans that always stop early")
        self.restart_node(1, PQ_ARGS + ["-testutxoscanlimit=1"])
        self.connect_nodes(1, 0)
        self.wait_until(lambda: b.getblockcount() == a.getblockcount(), timeout=240)
        b.loadwallet("w")
        w = b.get_wallet_rpc("w")
        assert_equal(w.listpqunspent()["balance"], 0)

        self.log.info("Restart without the limit: the pending recovery completes")
        self.restart_node(1, PQ_ARGS)
        self.connect_nodes(1, 0)
        b.loadwallet("w")
        w = b.get_wallet_rpc("w")
        self.wait_until(lambda: w.listpqunspent()["balance"] == len(INDEXES))
        assert_equal(sorted(u["index"] for u in w.listpqunspent()["unspent"]), INDEXES)

        self.log.info("Completed recovery stays completed after another restart")
        self.restart_node(1, PQ_ARGS)
        b.loadwallet("w")
        assert_equal(b.get_wallet_rpc("w").listpqunspent()["balance"], len(INDEXES))


if __name__ == "__main__":
    WalletPQDeferredTest(__file__).main()
