#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test Iron Gate of EIP-2: both authorization paths are committed in the address from day one.

The 40-byte program commits to the primary and the standby leaf. A spend needs the commitment
AND the signature of the suite the height selects. An output funded before activation is
spent with the standby suite after the switch at the same address, without migration.

Every spend that fails one half is refused by the mempool and by block validation, whatever
the other half says. The control spend that satisfies both is accepted in a block.
Needs the optional packages dilithium-py and slh-dsa, otherwise the test is skipped.
"""
from feature_pq_doapq import ACTIVATION, FEE, ML, SLH, STANDBY, PQOutput, PQTest
from test_framework.blocktools import COINBASE_MATURITY
from test_framework.messages import COIN, COutPoint, CTransaction, CTxIn, CTxOut
from test_framework.script import CScript, OP_0
from test_framework.util import assert_equal, assert_raises_rpc_error


class IronGateTest(PQTest):
    def set_test_params(self):
        super().set_test_params()
        self.num_nodes = 1
        self.extra_args = [self.extra_args[0]]

    def rejected(self, tx, what):
        self.log.info(f"Refused: {what}")
        tip = self.nodes[0].getbestblockhash()
        hexed = tx.serialize().hex()
        assert_raises_rpc_error(-26, None, self.nodes[0].sendrawtransaction, hexed)
        assert_raises_rpc_error(-25, None, self.nodes[0].generateblock, "raw(51)", [hexed], called_by_framework=True)
        assert_equal(self.nodes[0].getbestblockhash(), tip)
        assert_equal(self.nodes[0].getrawmempool(), [])

    def run_test(self):
        node = self.nodes[0]
        g = bytes.fromhex(node.getblockhash(0))
        outs = [PQOutput(bytes([i]), g) for i in range(10)]
        attacker = PQOutput(b"attacker", g)

        self.mine(node, COINBASE_MATURITY + 1)
        cb = node.getblock(node.getblockhash(1), 2)["tx"][0]
        value = int(round(cb["vout"][0]["value"] * COIN))
        per = (value - FEE) // len(outs)
        fund = CTransaction()
        fund.version = 2
        fund.vin = [CTxIn(COutPoint(int(cb["txid"], 16), 0))]
        fund.vout = [CTxOut(per, o.script) for o in outs]
        self.mine(node, 1, [fund])
        self.mine(node, ACTIVATION - node.getblockcount())
        assert_equal(node.getblockcount(), ACTIVATION)
        assert node.getblockcount() < STANDBY

        def spend(i, suite=ML):
            return self.spend(outs[i], fund.txid_hex, i, per, suite)

        def stack(tx):
            return tx.wit.vtxinwit[0].scriptWitness.stack

        def flip(b, pos=0):
            return b[:pos] + bytes([b[pos] ^ 1]) + b[pos + 1:]

        self.log.info("Half 1 holds, half 2 fails: the commitment matches, the signature does not")
        t = spend(0)
        stack(t)[1] = flip(stack(t)[1], 10)
        self.rejected(t, "bit flip in the signature")
        t = spend(0)
        stack(t)[1] = attacker.witness(ML, t, [CTxOut(per, outs[0].script)])[1]
        self.rejected(t, "valid signature of another key under the right public key")
        t = spend(0)
        t.vout[0].nValue -= 1
        self.rejected(t, "output value changed after signing")
        t = spend(0)
        t.vout[0].scriptPubKey = CScript([OP_0, bytes(range(20))])
        self.rejected(t, "destination changed after signing")
        t = spend(0)
        stack(t)[1] = self.spend(outs[0], fund.txid_hex, 0, per + 1, ML).wit.vtxinwit[0].scriptWitness.stack[1]
        self.rejected(t, "signature made over another prevout amount")
        t = spend(0)
        t.vin[0].nSequence = 0xfffffffd
        self.rejected(t, "sequence changed after signing")
        t = spend(0)
        t.nLockTime = 7
        self.rejected(t, "locktime changed after signing")

        self.log.info("Half 2 holds, half 1 fails: the signature is valid, the commitment is not")
        t = spend(0)
        t.wit.vtxinwit[0].scriptWitness.stack = attacker.witness(ML, t, [CTxOut(per, outs[0].script)])
        self.rejected(t, "attacker key with a valid signature over the right digest")
        t = spend(0)
        stack(t)[2] = flip(stack(t)[2])
        self.rejected(t, "bit flip in the sibling hash")
        t = spend(0)
        stack(t)[2] = outs[0].leaf_m
        self.rejected(t, "sibling hash is the own leaf")
        t = spend(0)
        stack(t)[0] = flip(stack(t)[0], 5)
        self.rejected(t, "bit flip in the public key")
        t = spend(1)
        stack(t)[:] = stack(spend(2))
        self.rejected(t, "witness of another output of the same wallet")

        self.log.info("Suite confusion")
        t = spend(0, SLH)
        self.rejected(t, "standby suite before the standby height")
        t = spend(0)
        stack(t)[0] = outs[0].pk_s
        self.rejected(t, "standby public key with the primary signature")

        self.log.info("Malformed witnesses")
        t = spend(0)
        stack(t).pop()
        self.rejected(t, "two witness items")
        t = spend(0)
        stack(t).append(b"\x00")
        self.rejected(t, "four witness items")
        t = spend(0)
        stack(t)[:] = []
        self.rejected(t, "empty witness")
        t = spend(0)
        stack(t)[0] = stack(t)[0][:-1]
        self.rejected(t, "short public key")
        t = spend(0)
        stack(t)[1] = stack(t)[1][:-1]
        self.rejected(t, "short signature")
        t = spend(0)
        stack(t)[1] = stack(t)[1] + b"\x00"
        self.rejected(t, "signature with a trailing byte")
        t = spend(0)
        stack(t)[2] = stack(t)[2][:-1]
        self.rejected(t, "short sibling hash")

        self.log.info("Control: both halves hold, the spend is accepted in a block")
        ok = spend(0)
        self.mine(node, 1, [ok])
        assert_equal(node.getblockcount(), ACTIVATION + 1)
        assert ok.txid_hex in node.getblock(node.getbestblockhash())["tx"]

        self.log.info("The spent output cannot be spent again, and another output is unaffected")
        assert_raises_rpc_error(-27, "already in utxo set", node.sendrawtransaction, spend(0).serialize().hex())
        node.sendrawtransaction(spend(1).serialize().hex())
        self.mine(node, 1)
        assert_equal(node.getrawmempool(), [])

        self.log.info("Both paths are in the address from the start: 40-byte program, no migration")
        for o in outs:
            assert_equal(len(o.script), 42)
        late = PQOutput(b"funded after the switch", g)
        cb2 = node.getblock(node.getblockhash(2), 2)["tx"][0]
        value2 = int(round(cb2["vout"][0]["value"] * COIN))
        fund2 = CTransaction()
        fund2.version = 2
        fund2.vin = [CTxIn(COutPoint(int(cb2["txid"], 16), 0))]
        fund2.vout = [CTxOut(value2 - FEE, late.script)]

        self.mine(node, STANDBY - 2 - node.getblockcount())
        assert_equal(node.getblockcount(), STANDBY - 2)
        self.log.info("Last block with the primary suite: the primary spend of an old output is valid")
        self.mine(node, 1, [spend(2)])
        assert_equal(node.getblockcount(), STANDBY - 1)

        self.log.info("From the standby height the primary signature is refused for the same address")
        t = spend(3)
        self.rejected(t, "primary spend of the same output at the standby height")
        std = spend(3, SLH)
        assert_equal(std.vout[0].scriptPubKey, spend(3).vout[0].scriptPubKey)
        self.mine(node, 1, [std])
        assert_equal(node.getblockcount(), STANDBY)
        assert std.txid_hex in node.getblock(node.getbestblockhash())["tx"]

        self.log.info("An output funded after the switch is authorized by the standby suite as well")
        self.mine(node, 1, [fund2])
        t = self.spend(late, fund2.txid_hex, 0, value2 - FEE, ML)
        self.rejected(t, "primary spend of an output created after the switch")
        node.sendrawtransaction(self.spend(late, fund2.txid_hex, 0, value2 - FEE, SLH).serialize().hex())
        self.mine(node, 1)
        assert_equal(node.getrawmempool(), [])

        self.log.info("Standby signature checks are Iron Gate checks too")
        t = self.spend(outs[4], fund.txid_hex, 4, per, SLH)
        t.wit.vtxinwit[0].scriptWitness.stack[2] = outs[5].leaf_m
        self.rejected(t, "standby spend with the primary leaf of another output")
        t = self.spend(outs[4], fund.txid_hex, 4, per, SLH)
        t.wit.vtxinwit[0].scriptWitness.stack[1] = flip(t.wit.vtxinwit[0].scriptWitness.stack[1], 3)
        self.rejected(t, "bit flip in the standby signature")
        self.mine(node, 1, [self.spend(outs[4], fund.txid_hex, 4, per, SLH)])

        self.log.info("Reorg across the standby height: the rule follows the height of the new branch")
        old_height = node.getblockcount()
        old_tip = node.getbestblockhash()
        primary2 = spend(2)
        node.invalidateblock(node.getblockhash(STANDBY - 1))
        assert_equal(node.getblockcount(), STANDBY - 2)
        assert primary2.txid_hex in node.getrawmempool()
        assert std.txid_hex not in node.getrawmempool()
        assert node.gettxout(fund.txid_hex, 2, False) is not None
        node.generateblock("raw(5151)", [], called_by_framework=True)
        assert_equal(node.getblockcount(), STANDBY - 1)
        assert_equal(node.getrawmempool(), [])
        self.rejected(primary2, "primary spend returned by the reorg, next block is the standby height")
        self.rejected(spend(5), "primary spend of another output on the new branch")
        node.generateblock("raw(5152)", [std.serialize().hex()], called_by_framework=True)
        assert_equal(node.getblockcount(), STANDBY)
        while node.getblockcount() <= old_height:
            node.generateblock("raw(5153)", [], called_by_framework=True)
        assert node.getbestblockhash() != old_tip
        assert node.gettxout(fund.txid_hex, 2, False) is not None
        assert node.gettxout(fund.txid_hex, 3, False) is None

        self.log.info("The output that the old branch spent with the primary suite is spendable with the standby suite")
        self.mine(node, 1, [spend(2, SLH)])
        assert node.gettxout(fund.txid_hex, 2, False) is None

        self.log.info("Restart and reindex revalidate the blocks with the height-selected rules")
        tip = node.getbestblockhash()
        self.restart_node(0, extra_args=self.extra_args[0] + ["-reindex"])
        assert_equal(node.getbestblockhash(), tip)


if __name__ == "__main__":
    IronGateTest(__file__).main()
