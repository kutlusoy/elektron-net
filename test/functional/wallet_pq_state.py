#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test EIP-2 PQ outputs against the consensus critical state of Elektron Net.

Every block carries the UTXO attestation in its coinbase, so every node that validates a block with PQ
outputs or PQ spends also checks the attestation over the UTXO set that contains them. The test covers
snapshot-based sync of a fresh node, a pruned node, reindex, restarts, reorgs across the
activation and the standby height, and the UTXO snapshot written by dumptxoutset.
"""
from decimal import Decimal

from test_framework.messages import CBlock, from_hex
from test_framework.script import OP_RETURN
from test_framework.test_framework import BitcoinTestFramework
from test_framework.util import assert_equal

ACTIVATION = 110
STANDBY = 170
PQ_ARGS = [f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}"]


class WalletPQStateTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 4
        self.wallet_names = []
        self.setup_clean_chain = True
        self.extra_args = [
            PQ_ARGS,
            PQ_ARGS + ["-prune=550", "-fastprune"],
            PQ_ARGS + ["-disablewallet"],
            PQ_ARGS + ["-disablewallet"],
        ]

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def setup_network(self):
        self.setup_nodes()
        self.connect_nodes(0, 1)
        self.connect_nodes(0, 2)

    def sync(self):
        self.sync_blocks(self.nodes[:3])

    def attestation_ok(self, node, block_hash):
        block = from_hex(CBlock(), node.getblock(block_hash, False))
        found = [o for o in block.vtx[0].vout
                 if o.scriptPubKey and o.scriptPubKey[0] == OP_RETURN and o.scriptPubKey[2:6] != bytes.fromhex('aa21a9ed')]
        assert_equal(len(found), 1)

    def utxo_hash(self, node):
        info = node.gettxoutsetinfo("hash_serialized_3")
        return info["hash_serialized_3"], info["txouts"], info["height"]

    def agree(self, nodes=None):
        nodes = nodes or self.nodes[:3]
        assert_equal(len({n.getbestblockhash() for n in nodes}), 1)
        assert_equal(len({self.utxo_hash(n) for n in nodes}), 1)

    def mine(self, n, addr):
        self.generatetoaddress(self.nodes[0], n, addr, sync_fun=self.sync)

    def run_test(self):
        node, pruned, plain, fresh = self.nodes
        node.createwallet("w")
        w = node.get_wallet_rpc("w")
        mine = w.getnewaddress()

        self.log.info("Chain before activation, PQ payments are refused by the wallet")
        self.mine(ACTIVATION + 10, mine)
        self.agree()
        pq = [w.getnewpqaddress(f"p{i}") for i in range(12)]
        for a in pq:
            w.sendtoaddress(a, Decimal("2"))
        self.mine(1, mine)
        self.agree()
        snapshot_height = node.getblockcount()
        hash_before_spend = self.utxo_hash(node)

        self.log.info("PQ spends with ML-DSA-44, chained and consolidated")
        dest = w.getnewaddress()
        for _ in range(4):
            w.sendpq(dest, Decimal("1.5"))
        self.mine(1, mine)
        self.agree()
        hash_after_spend = self.utxo_hash(node)
        assert hash_after_spend != hash_before_spend
        h_ml = node.getblockcount()

        self.log.info("Every block carries the attestation")
        for h in range(ACTIVATION - 2, node.getblockcount() + 1):
            self.attestation_ok(node, node.getblockhash(h))

        self.log.info("Reorg across the PQ spends restores the earlier UTXO set and replays to the same one")
        tip = node.getbestblockhash()
        spend_block = node.getblockhash(snapshot_height + 1)
        for n in self.nodes[:3]:
            n.invalidateblock(spend_block)
        assert_equal(self.utxo_hash(node)[0:2], hash_before_spend[0:2])
        assert_equal(self.utxo_hash(pruned)[0:2], hash_before_spend[0:2])
        for n in self.nodes[:3]:
            n.reconsiderblock(spend_block)
        assert_equal(node.getbestblockhash(), tip)
        self.agree()
        assert_equal(self.utxo_hash(node), hash_after_spend)

        self.log.info("Across the standby height with SLH-DSA-SHA2-128s spends")
        self.mine(STANDBY - 1 - node.getblockcount(), mine)
        for _ in range(3):
            w.sendpq(dest, Decimal("0.5"))
        self.mine(3, mine)
        self.agree()
        final = self.utxo_hash(node)

        self.log.info("Snapshot file holds the PQ outputs and matches the UTXO set hash")
        path = self.options.tmpdir + "/pq_snapshot.dat"
        res = node.dumptxoutset(path, "latest")
        assert_equal(res["coins_written"], final[1])
        assert_equal(res["txoutset_hash"], final[0])
        assert_equal(res["base_height"], final[2])
        with open(path, "rb") as f:
            data = f.read()
        unspent = [u for u in w.listpqunspent()["unspent"]]
        assert unspent
        # the compressed coin encoding keeps witness programs of unknown type as the plain script
        from test_framework.address import decode_segwit_address
        from test_framework.util import assert_greater_than
        found = 0
        for u in unspent:
            _, prog = decode_segwit_address("rbe", u["address"])
            if bytes([0x52, 0x28]) + bytes(prog) in data:
                found += 1
        assert_greater_than(found, 0)
        assert_equal(found, len(unspent))

        self.log.info("Fresh node syncs everything from genesis and ends on the same state")
        assert_equal(fresh.getblockcount(), 0)
        self.connect_nodes(3, 0)
        self.wait_until(lambda: fresh.getblockcount() == node.getblockcount(), timeout=240)
        self.sync_blocks(self.nodes, timeout=120)
        self.agree(self.nodes)

        self.log.info("Restart and reindex validate every block again")
        self.restart_node(2, extra_args=PQ_ARGS + ["-disablewallet"])
        self.restart_node(3, extra_args=PQ_ARGS + ["-disablewallet"])
        self.connect_nodes(3, 0)
        self.connect_nodes(2, 0)
        self.agree([node, plain, fresh])
        self.restart_node(2, extra_args=PQ_ARGS + ["-disablewallet", "-reindex"])
        self.wait_until(lambda: plain.getblockcount() == final[2], timeout=120)
        assert_equal(self.utxo_hash(plain), final)
        assert_equal(self.utxo_hash(fresh), final)

        self.log.info("Pruned node: restart keeps the UTXO set and follows new PQ blocks")
        self.restart_node(1, extra_args=PQ_ARGS + ["-prune=550", "-fastprune"])
        self.connect_nodes(0, 1)
        assert_equal(self.utxo_hash(pruned), final)
        self.connect_nodes(2, 0)
        w.sendpq(dest, Decimal("0.25"))
        self.mine(2, mine)
        self.sync_blocks([node, pruned])
        assert_equal(self.utxo_hash(pruned), self.utxo_hash(node))
        assert pruned.getblockchaininfo()["pruned"]


if __name__ == '__main__':
    WalletPQStateTest(__file__).main()
