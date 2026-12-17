#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test EIP-2 (DOA-PQ) native PQ outputs: activation, the standby switch and reorgs.

Two nodes run with -testpqactivationheight and -testpqstandbyheight. PQ outputs commit to an
ordered ML-DSA-44 / SLH-DSA-SHA2-128s tree. Spends are built here with independent Python
implementations of both suites, so the node is checked against a second implementation.

Needs the optional packages dilithium-py and slh-dsa, otherwise the test is skipped.
"""
import hashlib
import hmac

from test_framework.blocktools import COINBASE_MATURITY
from test_framework.messages import (
    COIN,
    COutPoint,
    CTransaction,
    CTxIn,
    CTxOut,
    CTxInWitness,
)
from test_framework.script import (
    CScript,
    OP_0,
    OP_2,
    OP_TRUE,
    TaprootSignatureHash,
    SIGHASH_DEFAULT,
)
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, assert_raises_rpc_error

ACTIVATION = 110
STANDBY = 130
FEE = 20000
CONTEXT = b"ElektronNet/DOA-PQ/v2"
ML, SLH = "ml-dsa-44", "slh-sha2-128s"


def tagged_hash(tag, data):
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + data).digest()


def hkdf_expand(prk, info, n):
    out, t, i = b"", b"", 1
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:n]


class PQOutput:
    """One PQ output: both leaves derived from a seed, committed under the genesis hash g."""

    def __init__(self, seed, g):
        from dilithium_py.ml_dsa import ML_DSA_44
        from slhdsa import KeyPair, PublicKey, SecretKey, sha2_128s
        from slhdsa.lowlevel.addresses import Address
        from slhdsa.lowlevel.xmss import XMSS

        self.g = g
        self.locator = hashlib.sha256(b"locator" + seed).digest()[:8]
        prk = hashlib.sha256(b"prk" + seed).digest()
        seed_m = hkdf_expand(prk, b"ElektronNet/DOA-PQ/v2/primary" + g + self.locator, 32)
        seed_s = hkdf_expand(prk, b"ElektronNet/DOA-PQ/v2/standby" + g + self.locator, 48)
        self.pk_m, self.sk_m = ML_DSA_44.key_derive(seed_m)
        self.ml = ML_DSA_44
        sk_seed, sk_prf, pk_seed = seed_s[:16], seed_s[16:32], seed_s[32:]
        root = XMSS(sha2_128s).node(sk_seed, 0, sha2_128s.h_m, pk_seed, Address(sha2_128s.d - 1, 0))
        self.slh = KeyPair(PublicKey((pk_seed, root), sha2_128s), SecretKey((sk_seed, sk_prf, pk_seed, root), sha2_128s))
        self.pk_s = pk_seed + root
        self.leaf_m = tagged_hash("ElektronNet/DOA-PQ/v2/leaf/ML-DSA-44", g + self.locator + self.pk_m)
        self.leaf_s = tagged_hash("ElektronNet/DOA-PQ/v2/leaf/SLH-DSA-SHA2-128s", g + self.locator + self.pk_s)
        self.root = tagged_hash("ElektronNet/DOA-PQ/v2/branch", self.leaf_m + self.leaf_s)
        self.script = CScript([OP_2, self.locator + self.root])

    def witness(self, suite, tx, spent):
        inner = TaprootSignatureHash(tx, spent, SIGHASH_DEFAULT, input_index=0)
        m = tagged_hash(f"ElektronNet/DOA-PQ/v2/{suite}/sighash", self.g + inner)
        if suite == ML:
            return [self.pk_m, self.ml.sign(self.sk_m, m, ctx=CONTEXT, deterministic=True), self.leaf_s]
        return [self.pk_s, self.slh.sign_pure(m, ctx=CONTEXT), self.leaf_m]


class PQTest(BitcoinTestFramework):
    def skip_test_if_missing_module(self):
        try:
            import dilithium_py.ml_dsa  # noqa: F401
            import slhdsa  # noqa: F401
        except ImportError:
            raise SkipTest("dilithium-py and slh-dsa are required")

    def set_test_params(self):
        self.num_nodes = 2
        self.setup_clean_chain = True
        self.extra_args = [[f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}"]] * 2

    def spend(self, out, txid, vout, value, suite):
        tx = CTransaction()
        tx.version = 2
        tx.vin = [CTxIn(COutPoint(int(txid, 16), vout))]
        tx.vout = [CTxOut(value - FEE, CScript([OP_0, bytes(20)]))]
        spent = [CTxOut(value, out.script)]
        tx.wit.vtxinwit = [CTxInWitness()]
        tx.wit.vtxinwit[0].scriptWitness.stack = out.witness(suite, tx, spent)
        return tx

    def mine(self, node, n, txs=()):
        if txs:
            self.generateblock(node, "raw(51)", [t.serialize().hex() for t in txs])
            n -= 1
        if n > 0:
            self.generatetodescriptor(node, n, "raw(51)")

    def run_test(self):
        node, other = self.nodes
        g = bytes.fromhex(node.getblockhash(0))
        outs = [PQOutput(bytes([i]), g) for i in range(5)]

        self.log.info("Mine mature coinbases and fund five PQ outputs (output creation is allowed before activation)")
        self.mine(node, COINBASE_MATURITY + 1)
        block1 = node.getblock(node.getblockhash(1), 2)
        cb = block1["tx"][0]
        value = int(round(cb["vout"][0]["value"] * COIN))
        per = (value - FEE) // len(outs)
        fund = CTransaction()
        fund.version = 2
        fund.vin = [CTxIn(COutPoint(int(cb["txid"], 16), 0))]
        fund.vout = [CTxOut(per, o.script) for o in outs]
        self.mine(node, 1, [fund])
        self.sync_blocks()
        assert_equal(node.getblockcount(), COINBASE_MATURITY + 2)

        self.log.info("Before activation a PQ spend is not standard")
        early = self.spend(outs[0], fund.txid_hex, 0, per, ML)
        assert_raises_rpc_error(-26, "bad-txns-nonstandard-inputs", node.sendrawtransaction, early.serialize().hex())

        self.log.info("Reach the last block before activation, then check mempool rules for the next (PQ) block")
        self.mine(node, ACTIVATION - 1 - node.getblockcount())
        assert_equal(node.getblockcount(), ACTIVATION - 1)
        bad = self.spend(outs[0], fund.txid_hex, 0, per, ML)
        bad.wit.vtxinwit[0].scriptWitness.stack[1] = bytes([bad.wit.vtxinwit[0].scriptWitness.stack[1][0] ^ 1]) + bad.wit.vtxinwit[0].scriptWitness.stack[1][1:]
        assert_raises_rpc_error(-26, "PQ signature check failed", node.sendrawtransaction, bad.serialize().hex())
        standby_early = self.spend(outs[0], fund.txid_hex, 0, per, SLH)
        assert_raises_rpc_error(-26, "PQ witness must have three items", node.sendrawtransaction, standby_early.serialize().hex())
        wrong_sibling = self.spend(outs[0], fund.txid_hex, 0, per, ML)
        wrong_sibling.wit.vtxinwit[0].scriptWitness.stack[2] = bytes(32)
        assert_raises_rpc_error(-26, "do not match the output commitment", node.sendrawtransaction, wrong_sibling.serialize().hex())

        primary = self.spend(outs[0], fund.txid_hex, 0, per, ML)
        node.sendrawtransaction(primary.serialize().hex())
        self.sync_mempools()
        assert primary.txid_hex in other.getrawmempool()
        tx_info = node.getmempoolentry(primary.txid_hex)
        self.log.info(f"Primary spend: vsize {tx_info['vsize']}, weight {tx_info['weight']}")
        assert_equal(tx_info["weight"], 3 * len(primary.serialize_without_witness()) + len(primary.serialize()))

        self.log.info("A block with a bad PQ spend is rejected at consensus")
        assert_raises_rpc_error(-25, "block-script-verify-flag-failed", node.generateblock, "raw(51)", [bad.serialize().hex()], called_by_framework=True)

        self.mine(node, 1)
        self.sync_blocks()
        assert_equal(node.getrawmempool(), [])
        assert_equal(node.getblockcount(), ACTIVATION)

        self.log.info("Just before the standby height a primary spend sits in the mempool and is dropped at the boundary")
        self.mine(node, STANDBY - 2 - node.getblockcount())
        assert_equal(node.getblockcount(), STANDBY - 2)
        queued = self.spend(outs[1], fund.txid_hex, 1, per, ML)
        node.sendrawtransaction(queued.serialize().hex())
        self.sync_mempools()
        self.generateblock(node, "raw(51)", [])  # block STANDBY-1 without the queued spend; next block is the first standby block
        self.sync_blocks()
        assert_equal(node.getblockcount(), STANDBY - 1)
        assert_equal(node.getrawmempool(), [])
        assert_equal(other.getrawmempool(), [])
        assert_raises_rpc_error(-26, "PQ witness must have three items", node.sendrawtransaction, queued.serialize().hex())

        self.log.info("From the standby height the standby suite is authorized, the primary is refused in blocks")
        standby = self.spend(outs[1], fund.txid_hex, 1, per, SLH)
        node.sendrawtransaction(standby.serialize().hex())
        self.sync_mempools()
        assert standby.txid_hex in other.getrawmempool()
        assert_raises_rpc_error(-25, "block-script-verify-flag-failed", node.generateblock, "raw(51)", [queued.serialize().hex()], called_by_framework=True)
        self.mine(node, 1)
        self.sync_blocks()
        assert_equal(node.getblockcount(), STANDBY)
        assert_equal(node.getrawmempool(), [])
        mined = node.getblock(node.getbestblockhash(), 2)["tx"][1]
        assert_equal(mined["weight"], standby.get_weight())
        self.log.info(f"Standby spend weight {mined['weight']}")

        self.log.info("Reorg across the standby height: the standby spend returns to the mempool and is mined again")
        node.invalidateblock(node.getblockhash(STANDBY))
        assert_equal(node.getblockcount(), STANDBY - 1)
        assert standby.txid_hex in node.getrawmempool()
        node.generateblock("raw(5151)", [standby.txid_hex], called_by_framework=True)  # another coinbase script gives a new block hash
        node.generateblock("raw(5152)", [], called_by_framework=True)  # more work than the old branch, so the peer follows
        self.sync_blocks()
        assert_equal(node.getblockcount(), STANDBY + 1)
        assert_equal(node.getrawmempool(), [])

        self.log.info("Restart and reindex: all blocks are revalidated with the height-selected rules")
        tip = node.getbestblockhash()
        self.restart_node(0, extra_args=self.extra_args[0] + ["-reindex"])
        assert_equal(node.getbestblockhash(), tip)


if __name__ == "__main__":
    PQTest(__file__).main()
