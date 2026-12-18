#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""PQ recovery independent of the lookahead window (EIP-2).

PQ outputs at any derivation index are recovered from the UTXO set: the index comes from the locator, the recognition tag
filters, and the wallet claims an output only when the complete program derived for that index matches.
"""
from test_framework.segwit_addr import encode_segwit_address
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal, assert_raises_rpc_error

from wallet_pq_vectors import model_program

ACTIVATION = 110
STANDBY = 400
PQ_ARGS = [f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}"]
SEED = bytes(range(32))
U32 = 2**32 - 1
INDEXES = [3, 25, 1000, 1500, 70000, U32]


class WalletPQRecoveryTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [PQ_ARGS]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def mine(self, n):
        self.generatetoaddress(self.nodes[0], n, self.miner.getnewaddress(), sync_fun=self.no_op)

    def addr(self, program):
        return encode_segwit_address("rbe", 2, program)

    def run_test(self):
        node = self.nodes[0]
        node.createwallet("miner")
        self.miner = node.get_wallet_rpc("miner")
        g = bytes.fromhex(node.getblockhash(0))
        self.mine(ACTIVATION + 10)

        self.log.info("Fund programs far beyond the default and the maximum lookahead, plus outputs that must not be claimed")
        progs = {i: model_program(SEED, g, i) for i in INDEXES}
        for i, p in progs.items():
            self.miner.sendtoaddress(self.addr(p), 1)
        ref = progs[25]
        wrong_tag = ref[:6] + bytes([ref[6] ^ 1]) + ref[7:]           # right index, wrong recognition tag
        wrong_root = ref[:8] + bytes([ref[8] ^ 1]) + ref[9:]          # right locator, wrong commitment
        over = (2**32).to_bytes(6, "big") + progs[3][6:]              # index above 32 bits
        for p in (wrong_tag, wrong_root, over, bytes(40)):
            self.miner.sendtoaddress(self.addr(p), 1)
        self.mine(7)

        self.log.info("Wallet with the seed finds every valid output and nothing else")
        node.createwallet(wallet_name="w", blank=True)
        w = node.get_wallet_rpc("w")
        w.importpqseed(SEED.hex())
        w.rescanutxoset()
        unspent = w.listpqunspent()
        assert_equal(sorted(u["index"] for u in unspent["unspent"]), sorted(INDEXES))
        assert_equal(unspent["balance"], len(INDEXES))

        self.log.info("A second scan credits nothing twice")
        w.rescanutxoset()
        assert_equal(w.listpqunspent()["balance"], len(INDEXES))

        self.log.info("Recovered outputs survive a restart")
        node.unloadwallet("w")
        node.loadwallet("w")
        w = node.get_wallet_rpc("w")
        assert_equal(w.listpqunspent()["balance"], len(INDEXES))

        self.log.info("At the end of the 32-bit index space no change address is derived, nothing wraps around")
        assert_raises_rpc_error(-4, "index space", w.sendpq, self.miner.getnewaddress(), 1, 5)
        assert_equal(w.listpqunspent()["balance"], len(INDEXES))

        self.log.info("A recovered output far beyond the lookahead is spendable")
        seed2 = bytes(range(32, 64))
        far = model_program(seed2, g, 1500)
        self.miner.sendtoaddress(self.addr(far), 2)
        self.mine(7)
        node.createwallet(wallet_name="w2", blank=True)
        w2 = node.get_wallet_rpc("w2")
        w2.importpqseed(seed2.hex())
        w2.rescanutxoset()
        assert_equal([u["index"] for u in w2.listpqunspent()["unspent"]], [1500])
        res = w2.sendpq(self.miner.getnewaddress(), 1, 5)
        self.mine(1)
        assert res["txid"] in node.getblock(node.getbestblockhash())["tx"]
        left = w2.listpqunspent()["unspent"]
        assert_equal(len(left), 1)
        assert left[0]["index"] > 1500


if __name__ == "__main__":
    WalletPQRecoveryTest(__file__).main()
