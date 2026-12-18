#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test vectors for the PQ seed (EIP-2): HMAC-SHA256 over the hardened child m/2h/0h of the BIP32 master key.

The seed does not depend on the account, the chain, the index or the coin type of the classical descriptors.
A wallet without a master key (account-level extended key, single private key) has no derived seed.
"""
import hashlib
import hmac

from test_framework.address import byte_to_base58
from test_framework.descriptors import descsum_create
from test_framework.key import ECKey
from test_framework.test_framework import BitcoinTestFramework
from test_framework.wallet_util import bytes_to_wif
from test_framework.util import assert_equal, assert_raises_rpc_error

ORDER = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
TAG = b"ElektronNet/DOA-PQ/v2/master-key"
HARD = 0x80000000

# (BIP32 seed, PQ seed)
VECTORS = [
    ("000102030405060708090a0b0c0d0e0f", "563e43b5893553fdfc27b9197356ccf7b8d4ce393f2cf8bc85250dab0a6ca494"),
    ("fffcf9f6f3f0edeae7e4e1dedbd8d5d2cfccc9c6c3c0bdbab7b4b1aeaba8a5a29f9c999693908d8a8784817e7b7875726f6c696663605d5a5754514e4b484542",
     "dd82e34a894d6ba30ee53cf5b9f00dfa57587d3f001ac7638e417542afb17016"),
]


def master(seed):
    d = hmac.new(b"Bitcoin seed", seed, hashlib.sha512).digest()
    return int.from_bytes(d[:32], "big"), d[32:]


def hardened(key, chain, index):
    d = hmac.new(chain, b"\x00" + key.to_bytes(32, "big") + index.to_bytes(4, "big"), hashlib.sha512).digest()
    return (int.from_bytes(d[:32], "big") + key) % ORDER, d[32:]


def pq_seed(bip32_seed):
    key, chain = master(bip32_seed)
    key, chain = hardened(key, chain, 2 | HARD)
    key, chain = hardened(key, chain, 0 | HARD)
    return hmac.new(TAG, key.to_bytes(32, "big"), hashlib.sha256).hexdigest()


def tprv(key, chain, depth=0, parent=b"\x00\x00\x00\x00", child=0):
    payload = bytes([0x35, 0x83, 0x94]) + bytes([depth]) + parent + child.to_bytes(4, "big") + chain + b"\x00" + key.to_bytes(32, "big")
    return byte_to_base58(payload, 0x04)


def hkdf_expand(prk, info, n):
    out, t, i = b"", b"", 1
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:n]


def tagged(tag, data):
    t = hashlib.sha256(tag.encode()).digest()
    return hashlib.sha256(t + t + data).digest()


def model_program(seed, g, index):
    """The 40-byte program of the executable reference model of EIP-2 (docs/eip-0002-reference-model) for a PQ seed."""
    from dilithium_py.ml_dsa import ML_DSA_44
    from slhdsa import sha2_128s
    from slhdsa.lowlevel.addresses import Address
    from slhdsa.lowlevel.xmss import XMSS

    prk = hmac.new(b"ElektronNet/DOA-PQ/v2", seed, hashlib.sha256).digest()
    k_tag = hkdf_expand(prk, b"ElektronNet/DOA-PQ/v2/recognition", 32)
    i6 = index.to_bytes(6, "big")
    locator = i6 + hmac.new(k_tag, b"DOA-R64" + i6, hashlib.sha256).digest()[:2]
    pk_m, _ = ML_DSA_44.key_derive(hkdf_expand(prk, b"ElektronNet/DOA-PQ/v2/primary" + g + locator, 32))
    seed_s = hkdf_expand(prk, b"ElektronNet/DOA-PQ/v2/standby" + g + locator, 48)
    sk_seed, pk_seed = seed_s[:16], seed_s[32:]
    root = XMSS(sha2_128s).node(sk_seed, 0, sha2_128s.h_m, pk_seed, Address(sha2_128s.d - 1, 0))
    leaf_m = tagged("ElektronNet/DOA-PQ/v2/leaf/ML-DSA-44", g + locator + pk_m)
    leaf_s = tagged("ElektronNet/DOA-PQ/v2/leaf/SLH-DSA-SHA2-128s", g + locator + pk_seed + root)
    return locator + tagged("ElektronNet/DOA-PQ/v2/branch", leaf_m + leaf_s)


class WalletPQVectorsTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def wallet_with(self, name, desc, active=True):
        node = self.nodes[0]
        node.createwallet(wallet_name=name, blank=True)
        w = node.get_wallet_rpc(name)
        res = w.importdescriptors([{"desc": descsum_create(desc), "timestamp": "now", "active": active}])
        assert res[0]["success"], res
        return w

    def run_test(self):
        for bip32_seed, expected in VECTORS:
            assert_equal(pq_seed(bytes.fromhex(bip32_seed)), expected)
            key, chain = master(bytes.fromhex(bip32_seed))
            xprv = tprv(key, chain)
            self.log.info(f"Master key {bip32_seed[:8]}: the seed is the same for every classical configuration")
            for n, path in enumerate(["84h/1h/0h/0/*", "84h/1370h/0h/0/*", "84h/0h/0h/0/*", "84h/1370h/7h/0/*", "84h/1370h/0h/1/*"]):
                w = self.wallet_with(f"v{bip32_seed[:4]}{n}", f"wpkh({xprv}/{path})")
                w.importpqseed()
                assert_equal(w.dumppqseed(), expected)

        self.log.info("The master key is found whatever the classical descriptors are: other address type, inactive descriptor, several descriptors")
        key, chain = master(bytes.fromhex(VECTORS[0][0]))
        xprv = tprv(key, chain)
        for name, descs in {
            "legacy_active": [(f"pkh({xprv}/44h/0h/0h/0/*)", True)],
            "inactive_only": [(f"wpkh({xprv}/84h/1370h/0h/0/*)", False)],
            "two_types": [(f"wpkh({xprv}/84h/1370h/0h/0/*)", True), (f"pkh({xprv}/44h/0h/0h/0/*)", False), (f"tr({xprv}/86h/1370h/0h/0/*)", False)],
        }.items():
            node = self.nodes[0]
            node.createwallet(wallet_name=name, blank=True)
            w = node.get_wallet_rpc(name)
            res = w.importdescriptors([{"desc": descsum_create(d), "timestamp": "now", "active": a, **({"internal": False} if a else {})} for d, a in descs])
            assert all(r["success"] for r in res), res
            w.importpqseed()
            assert_equal(w.dumppqseed(), VECTORS[0][1])

        self.log.info("Two different master keys are refused as ambiguous")
        key2, chain2 = master(bytes.fromhex(VECTORS[1][0]))
        node.createwallet(wallet_name="two_masters", blank=True)
        w = node.get_wallet_rpc("two_masters")
        res = w.importdescriptors([
            {"desc": descsum_create(f"wpkh({xprv}/84h/1370h/0h/0/*)"), "timestamp": "now", "active": True, "internal": False},
            {"desc": descsum_create(f"wpkh({tprv(key2, chain2)}/84h/1370h/0h/0/*)"), "timestamp": "now"},
        ])
        assert all(r["success"] for r in res), res
        assert_raises_rpc_error(-4, "more than one master key", w.importpqseed)
        w.importpqseed(VECTORS[1][1])
        assert_equal(w.dumppqseed(), VECTORS[1][1])

        self.log.info("Two master keys inside one multisig descriptor are ambiguous as well")
        node.createwallet(wallet_name="multisig", blank=True)
        w = node.get_wallet_rpc("multisig")
        res = w.importdescriptors([{"desc": descsum_create(f"wsh(sortedmulti(1,{xprv}/48h/1h/0h/2h/0/*,{tprv(key2, chain2)}/48h/1h/0h/2h/0/*))"), "timestamp": "now"}])
        assert res[0]["success"], res
        assert_raises_rpc_error(-4, "more than one master key", w.importpqseed)

        self.log.info("The wallet derives the same 40-byte programs as the executable reference model")
        try:
            import dilithium_py.ml_dsa  # noqa: F401
            import slhdsa  # noqa: F401
        except ImportError:
            self.log.info("dilithium-py and slh-dsa are missing, cross-check skipped")
        else:
            g = bytes.fromhex(self.nodes[0].getblockhash(0))
            w = self.nodes[0].get_wallet_rpc(f"v{VECTORS[0][0][:4]}0")
            for index in range(2):
                address = w.getnewpqaddress()
                spk = bytes.fromhex(w.getaddressinfo(address)["scriptPubKey"])
                assert_equal(spk[:2], bytes([0x52, 0x28]))
                assert_equal(spk[2:], model_program(bytes.fromhex(VECTORS[0][1]), g, index))

        self.log.info("Without a master key there is no derived seed and nothing is guessed")
        key, chain = master(bytes.fromhex(VECTORS[0][0]))
        acct_key, acct_chain = key, chain
        for i in (84 | HARD, 1 | HARD, 0 | HARD):
            acct_key, acct_chain = hardened(acct_key, acct_chain, i)
        account = tprv(acct_key, acct_chain, depth=3, child=0 | HARD)
        w = self.wallet_with("account", f"wpkh([00000000/84h/1h/0h]{account}/0/*)")
        assert_raises_rpc_error(-4, "no master key", w.importpqseed)
        assert_raises_rpc_error(-4, "no master key", w.getnewpqaddress)
        k = ECKey()
        k.generate()
        single = self.wallet_with("single", f"wpkh({bytes_to_wif(k.get_bytes(), True)})", active=False)
        assert_raises_rpc_error(-4, "no master key", single.importpqseed)
        self.log.info("An explicit seed imports into a wallet without a master key")
        w.importpqseed(VECTORS[0][1])
        assert_equal(w.dumppqseed(), VECTORS[0][1])


if __name__ == "__main__":
    WalletPQVectorsTest(__file__).main()
