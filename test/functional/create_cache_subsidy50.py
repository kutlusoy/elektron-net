#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Create the blockchain cache of the tests written for a block subsidy of 50.

These tests set start_subsidy = 50 (see -teststartsubsidy) and use their own cache.
test_runner runs this helper before them, like create_cache.py for the other tests.
"""

from test_framework.test_framework import BitcoinTestFramework

class CreateCacheSubsidy50(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 0
        self.uses_wallet = True
        self.start_subsidy = 50

    def setup_network(self):
        pass

    def run_test(self):
        pass

if __name__ == '__main__':
    CreateCacheSubsidy50(__file__).main()
