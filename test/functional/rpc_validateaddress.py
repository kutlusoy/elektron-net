#!/usr/bin/env python3
# Copyright (c) 2023-present The Bitcoin Core developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Test validateaddress for main chain"""

from test_framework.test_framework import BitcoinTestFramework

from test_framework.util import assert_equal

INVALID_DATA = [
    # BIP 173
    (
        "tc1qw508d6qejxtdg4y5r3zarvary0c5xw7kg3g4ty",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # Invalid hrp
        [],
    ),
    ("be1qw508d6qejxtdg4y5r3zarvary0c5xw7kpu8cr5", "Invalid Bech32 checksum", [41]),
    (
        "BE13W508D6QEJXTDG4Y5R3ZARVARY0C5XW7K7WP8PX",
        "Version 1+ witness address must use Bech32m checksum",
        [],
    ),
    (
        "be1rw5p3wk0s",
        "Version 1+ witness address must use Bech32m checksum",  # Invalid program length
        [],
    ),
    (
        "be10w508d6qejxtdg4y5r3zarvary0c5xw7kw508d6qejxtdg4y5r3zarvary0c5xw7kw5qlnt0m",
        "Version 1+ witness address must use Bech32m checksum",  # Invalid program length
        [],
    ),
    (
        "BE1QR508D6QEJXTDG4Y5R3ZARVARYV6DNU5Y",
        "Invalid Bech32 v0 address program size (16 bytes), per BIP141",
        [],
    ),
    (
        "tbe1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qlmdC7d",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # tbe1, Mixed case
        [],
    ),
    (
        "BE1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KPU8CrE",
        "Invalid character or mixed case",  # bc1, Mixed case, not in BIP 173 test vectors
        [40],
    ),
    (
        "be1zw508d6qejxtdg4y5r3zarvaryvqy4uyzh",
        "Version 1+ witness address must use Bech32m checksum",  # Wrong padding
        [],
    ),
    (
        "tbe1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3pzdedrl",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # tbe1, Non-zero padding in 8-to-5 conversion
        [],
    ),
    ("be1554qct", "Empty Bech32 data section", []),
    # BIP 350
    (
        "tc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vq5zuyut",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # Invalid human-readable part
        [],
    ),
    (
        "be1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vq3sj657",
        "Version 1+ witness address must use Bech32m checksum",  # Invalid checksum (Bech32 instead of Bech32m)
        [],
    ),
    (
        "tbe1z0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqc5ejt6",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # tbe1, Invalid checksum (Bech32 instead of Bech32m)
        [],
    ),
    (
        "BE1S0XLXVLHEMJA6C4DQV22UAPCTQUPFHLXM9H8Z3K2E72Q4K9HCZ7VQJ0CAUV",
        "Version 1+ witness address must use Bech32m checksum",  # Invalid checksum (Bech32 instead of Bech32m)
        [],
    ),
    (
        "be1qw508d6qejxtdg4y5r3zarvary0c5xw7k5qh5xm",
        "Version 0 witness address must use Bech32 checksum",  # Invalid checksum (Bech32m instead of Bech32)
        [],
    ),
    (
        "tbe1q0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vq67q5ad",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # tbe1, Invalid checksum (Bech32m instead of Bech32)
        [],
    ),
    (
        "be1p38j9r5y49hruaue7wxjce0updqjuyyx0kh56v8s25huc6995vvpql3jow4",
        "Invalid Base 32 character",  # Invalid character in checksum
        [59],
    ),
    (
        "BE130XLXVLHEMJA6C4DQV22UAPCTQUPFHLXM9H8Z3K2E72Q4K9HCZ7VQCCC5YS",
        "Invalid Bech32 address witness version",
        [],
    ),
    ("be1pw5sfva3t", "Invalid Bech32 address program size (1 byte)", []),
    (
        "be1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7v8n0nx0muaewav25jzfzhc",
        "Invalid Bech32 address program size (41 bytes)",
        [],
    ),
    (
        "BE1QR508D6QEJXTDG4Y5R3ZARVARYV6DNU5Y",
        "Invalid Bech32 v0 address program size (16 bytes), per BIP141",
        [],
    ),
    (
        "tbe1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vq94S3qn",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # tbe1, Mixed case
        [],
    ),
    (
        "be1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7v07qtx8jg7",
        "Invalid padding in Bech32 data section",  # zero padding of more than 4 bits
        [],
    ),
    (
        "tbe1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vpcryyap",
        "Invalid or unsupported Segwit (Bech32) or Base58 encoding.",  # tbe1, Non-zero padding in 8-to-5 conversion
        [],
    ),
    ("be1554qct", "Empty Bech32 data section", []),
]
VALID_DATA = [
    # BIP 350
    (
        "BE1QW508D6QEJXTDG4Y5R3ZARVARY0C5XW7KPU8CRE",
        "0014751e76e8199196d454941c45d1b3a323f1433bd6",
    ),
    # (
    #   "tbe1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qlmdc7d",
    #   "00201863143c14c5166804bd19203356da136c985678cd4d27a1b8c6329604903262",
    # ),
    (
        "be1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3q7zll0z",
        "00201863143c14c5166804bd19203356da136c985678cd4d27a1b8c6329604903262",
    ),
    (
        "be1pw508d6qejxtdg4y5r3zarvary0c5xw7kw508d6qejxtdg4y5r3zarvary0c5xw7knrp7px",
        "5128751e76e8199196d454941c45d1b3a323f1433bd6751e76e8199196d454941c45d1b3a323f1433bd6",
    ),
    ("BE1SW50Q9V6QEU", "6002751e"),
    ("be1zw508d6qejxtdg4y5r3zarvaryvzva0f4", "5210751e76e8199196d454941c45d1b3a323"),
    # (
    #   "tbe1qqqqqp399et2xygdj5xreqhjjvcmzhxw4aywxecjdzew6hylgvsesnd9klh",
    #   "0020000000c4a5cad46221b2a187905e5266362b99d5e91c6ce24d165dab93e86433",
    # ),
    (
        "be1qqqqqp399et2xygdj5xreqhjjvcmzhxw4aywxecjdzew6hylgvsesj5h3wc",
        "0020000000c4a5cad46221b2a187905e5266362b99d5e91c6ce24d165dab93e86433",
    ),
    # (
    #   "tbe1pqqqqp399et2xygdj5xreqhjjvcmzhxw4aywxecjdzew6hylgvsese69l8t",
    #   "5120000000c4a5cad46221b2a187905e5266362b99d5e91c6ce24d165dab93e86433",
    # ),
    (
        "be1pqqqqp399et2xygdj5xreqhjjvcmzhxw4aywxecjdzew6hylgvsescrhcky",
        "5120000000c4a5cad46221b2a187905e5266362b99d5e91c6ce24d165dab93e86433",
    ),
    (
        "be1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqyvzk3u",
        "512079be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798",
    ),
    # PayToAnchor(P2A)
    (
        "be1pfeesaz9y98",
        "51024e73",
    ),
]


class ValidateAddressMainTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.chain = ""  # main
        self.num_nodes = 1
        self.extra_args = [["-prune=899"]] * self.num_nodes

    def check_valid(self, addr, spk):
        info = self.nodes[0].validateaddress(addr)
        assert_equal(info["isvalid"], True)
        assert_equal(info["scriptPubKey"], spk)
        assert "error" not in info
        assert "error_locations" not in info

    def check_invalid(self, addr, error_str, error_locations):
        res = self.nodes[0].validateaddress(addr)
        assert_equal(res["isvalid"], False)
        assert_equal(res["error"], error_str)
        assert_equal(res["error_locations"], error_locations)

    def test_validateaddress(self):
        for (addr, error, locs) in INVALID_DATA:
            self.check_invalid(addr, error, locs)
        for (addr, spk) in VALID_DATA:
            self.check_valid(addr, spk)

    def run_test(self):
        self.test_validateaddress()


if __name__ == "__main__":
    ValidateAddressMainTest(__file__).main()
