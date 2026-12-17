#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test backup and restore of wallets that hold PQ outputs (EIP-2).

Restores happen on a freshly installed node that synced through the UTXO snapshot path, and on a node
whose wallet files were deleted. Paths covered: wallet file backup, descriptors with private keys,
explicit PQ seed backup, PQ seed derived from the master key, encrypted wallets, a single private key
and the failure of a restore without the key material.
"""
import hashlib
import hmac
import re
import shutil
from decimal import Decimal

from test_framework.descriptors import descsum_create
from test_framework.key import ECKey
from test_framework.address import base58_to_byte
from test_framework.authproxy import JSONRPCException
from test_framework.test_framework import BitcoinTestFramework
from test_framework.wallet_util import bytes_to_wif
from test_framework.util import assert_equal, assert_raises_rpc_error

ACTIVATION = 110
STANDBY = 400
PQ_ARGS = [f"-testpqactivationheight={ACTIVATION}", f"-testpqstandbyheight={STANDBY}"]


def child_key(xprv_b58, path):
    """Private key at a non-hardened path below an extended private key."""
    raw, _ = base58_to_byte(xprv_b58)
    assert len(raw) == 77
    chain, key = raw[-65:-33], int.from_bytes(raw[-32:], "big")
    order = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
    for index in path:
        k = ECKey()
        k.set(key.to_bytes(32, "big"), True)
        data = (b"\x00" + key.to_bytes(32, "big") if index >= 0x80000000 else k.get_pubkey().get_bytes()) + index.to_bytes(4, "big")
        digest = hmac.new(chain, data, hashlib.sha512).digest()
        key = (int.from_bytes(digest[:32], "big") + key) % order
        chain = digest[32:]
    return key.to_bytes(32, "big")


def seed_from_key(private_key):
    return hmac.new(b"ElektronNet/DOA-PQ/v2/master-key", private_key, hashlib.sha256).hexdigest()


class WalletPQRestoreTest(BitcoinTestFramework):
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

    def state(self, w):
        pq = w.listpqunspent()
        return pq["balance"], sorted(u["address"] for u in pq["unspent"]), w.getbalance()

    def recover(self, node, name):
        # A snapshot-synced node is pruned: the wallet recovers from the UTXO set when it is loaded
        node.unloadwallet(name)
        node.loadwallet(name)
        return node.get_wallet_rpc(name)

    def restore_into(self, node, name, descs, seed=None, rescan_from="now"):
        node.createwallet(wallet_name=name, blank=True)
        w = node.get_wallet_rpc(name)
        reqs = []
        for d in descs:
            r = {"desc": d["desc"], "timestamp": rescan_from, "active": d["active"], "internal": d["internal"]}
            if "range" in d:
                r["range"] = [0, max(d["range"]) if isinstance(d["range"], list) else d["range"]]
            reqs.append(r)
        res = w.importdescriptors(reqs)
        # a pruned node cannot rescan and says so; the wallet then recovers from the UTXO set when reloaded
        assert all(x["success"] or "Reload the wallet after sync" in x["error"]["message"] for x in res), res
        if seed is None:
            w.importpqseed()
        else:
            w.importpqseed(seed)
        try:
            w.rescanblockchain(0)
        except JSONRPCException:
            pass
        return self.recover(node, name)

    def run_test(self):
        a, b = self.nodes
        a.createwallet("miner")
        self.miner = a.get_wallet_rpc("miner")
        a.createwallet("user")
        user = a.get_wallet_rpc("user")

        self.log.info("Mine past the snapshot checkpoint, then fund the user wallet normally and with PQ")
        self.mine(210)
        self.miner.sendtoaddress(user.getnewaddress(), 40)
        self.mine(30)
        pq = [user.getnewpqaddress(f"p{i}") for i in range(3)]
        for p in pq:
            self.miner.sendtoaddress(p, 3)
        self.mine(1)
        user.sendpq(self.miner.getnewaddress(), 1, 2)
        self.mine(1)
        self.mine(2)
        ref = self.state(user)
        assert_equal(ref[0] > 0, True)
        assert_equal(ref[2] > 0, True)
        seed = user.dumppqseed()
        descs = [d for d in user.listdescriptors(True)["descriptors"]]
        active = [d for d in descs if d["active"]]
        assert len(active) > 0
        # the PQ seed follows from the master key: a hardened child at m/2h/0h, so no key on the chain leads to it
        recv = [d for d in active if not d["internal"] and d["desc"].startswith("wpkh(")][0]
        xprv = re.search(r"\]?([tx]prv[1-9A-HJ-NP-Za-km-z]+)", recv["desc"]).group(1)
        assert_equal(seed_from_key(child_key(xprv, [0x80000002, 0x80000000])), seed)
        chain_key = child_key(xprv, [0x80000000 + 84, 0x80000000 + 1, 0x80000000, 0, 0])
        assert seed_from_key(chain_key) != seed
        backup = self.options.tmpdir + "/user.bak"
        user.backupwallet(backup)

        self.log.info("Fresh installation: a second node syncs through the snapshot path")
        self.connect_nodes(1, 0)
        self.wait_until(lambda: b.getblockcount() == a.getblockcount(), timeout=240)
        assert_equal(b.gettxoutsetinfo("hash_serialized_3")["hash_serialized_3"], a.gettxoutsetinfo("hash_serialized_3")["hash_serialized_3"])

        self.log.info("Restore from the wallet file backup on the fresh node")
        b.restorewallet("fromfile", backup)
        wf = b.get_wallet_rpc("fromfile")
        wf = self.recover(b, "fromfile")
        assert_equal(self.state(wf), ref)
        assert_equal(wf.dumppqseed(), seed)

        self.log.info("Restore from descriptors with private keys, PQ seed derived from the master key")
        wd = self.restore_into(b, "fromkey", active)
        assert_equal(wd.dumppqseed(), seed)
        assert_equal(self.state(wd), ref)

        self.log.info("Restore from descriptors and the explicit PQ seed backup")
        we = self.restore_into(b, "fromseed", active, seed)
        assert_equal(self.state(we), ref)

        self.log.info("A wrong seed finds no PQ coins, descriptors alone find the normal coins")
        wx = self.restore_into(b, "wrongseed", active, "11" * 32)
        assert_equal(wx.listpqunspent()["balance"], 0)
        assert_equal(wx.getbalance(), ref[2] - ref[0])

        self.log.info("Without the private keys the PQ seed cannot be derived")
        b.createwallet(wallet_name="watch", blank=True, disable_private_keys=True)
        ww = b.get_wallet_rpc("watch")
        assert_raises_rpc_error(-4, "", ww.importpqseed)

        self.log.info("Restored wallets spend their PQ coins, the original sees the change")
        dest = self.miner.getnewaddress()
        res = wd.sendpq(dest, 2, 2)
        self.wait_until(lambda: res["txid"] in a.getrawmempool())
        self.mine(1)
        self.wait_until(lambda: b.getblockcount() == a.getblockcount())
        assert_equal(user.listpqunspent()["balance"], wd.listpqunspent()["balance"])
        ref = self.state(user)

        self.log.info("Encrypted wallet: backup keeps the seed encrypted, restore needs the passphrase")
        a.createwallet(wallet_name="enc", passphrase="pw")
        wenc = a.get_wallet_rpc("enc")
        wenc.walletpassphrase("pw", 600)
        pe = wenc.getnewpqaddress()
        self.miner.sendtoaddress(pe, 4)
        self.miner.sendtoaddress(wenc.getnewaddress(), 4)
        self.mine(3)
        enc_ref = self.state(wenc)
        seed_enc = wenc.dumppqseed()
        wenc.walletlock()
        ebackup = self.options.tmpdir + "/enc.bak"
        wenc.backupwallet(ebackup)
        self.wait_until(lambda: b.getblockcount() == a.getblockcount())
        b.restorewallet("encrestored", ebackup)
        wer = b.get_wallet_rpc("encrestored")
        wer = self.recover(b, "encrestored")
        assert_equal(self.state(wer), enc_ref)
        assert_raises_rpc_error(-13, "walletpassphrase", wer.dumppqseed)
        wer.walletpassphrase("pw", 600)
        assert_equal(wer.dumppqseed(), seed_enc)
        assert_raises_rpc_error(-14, "", wer.walletpassphrase, "wrong", 10)

        self.log.info("Reinstall on the original node: wallet files deleted, restore from backup and from keys")
        self.stop_node(0)
        shutil.rmtree(a.chain_path / "wallets")
        self.start_node(0, PQ_ARGS)
        assert_equal(a.listwalletdir()["wallets"], [])
        self.connect_nodes(1, 0)
        a.restorewallet("again", backup)
        wa = a.get_wallet_rpc("again")
        assert_equal(wa.dumppqseed(), seed)
        assert wa.listpqunspent()["balance"] >= 0
        wk = self.restore_into(a, "again2", active, rescan_from=0)
        keyset = lambda w: (w.listpqunspent()["balance"], sorted((u["txid"], u["vout"]) for u in w.listpqunspent()["unspent"]))
        assert_equal(keyset(wk), keyset(wa))

        self.log.info("A single private key has no master key: it restores its normal coins and the PQ seed comes from an explicit backup")
        key = ECKey()
        key.generate()
        wif = bytes_to_wif(key.get_bytes(), True)
        info = a.getdescriptorinfo(f"wpkh({wif})")
        addr = a.deriveaddresses(info["descriptor"])[0]
        wk.sendtoaddress(addr, 1)
        self.generatetoaddress(a, 1, wk.getnewaddress(), sync_fun=self.no_op)
        wsk = None
        a.createwallet(wallet_name="single", blank=True)
        wsk = a.get_wallet_rpc("single")
        res = wsk.importdescriptors([{"desc": descsum_create(f"wpkh({wif})"), "timestamp": 0}])
        assert res[0]["success"], res
        assert_equal(wsk.getbalance(), Decimal(1))
        a.createwallet(wallet_name="single2", blank=True)
        wsk2 = a.get_wallet_rpc("single2")
        wsk2.importdescriptors([{"desc": descsum_create(f"wpkh({wif})"), "timestamp": 0}])
        assert_raises_rpc_error(-4, "no master key", wsk2.importpqseed)
        wsk.importpqseed(seed)
        wsk.rescanblockchain(0)
        assert_equal(wsk.dumppqseed(), seed)
        assert_equal(wsk.listpqunspent()["balance"], wa.listpqunspent()["balance"])

        self.log.info("Restored PQ coins sign with the standby suite once it is active")
        self.wait_until(lambda: b.getblockcount() == a.getblockcount(), timeout=120)
        tip = a.getblockcount()
        self.generatetoaddress(a, STANDBY - 1 - tip, wk.getnewaddress(), sync_fun=self.no_op)
        self.wait_until(lambda: b.getblockcount() == a.getblockcount(), timeout=120)
        assert_equal(wd.listpqunspent()["standby"], True)
        res = wd.sendpq(wd.getnewaddress(), Decimal("0.1"))
        assert_equal(res["suite"], "SLH-DSA-SHA2-128s")


if __name__ == '__main__':
    WalletPQRestoreTest(__file__).main()
