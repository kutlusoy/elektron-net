#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Reindex after a lost block index while an automatic snapshot file exists.

The node writes a UTXO snapshot at every checkpoint height. On start it also looks for such a file
and activates it while the chain is behind. That activation used to run at the same time as the
block import of a reindex and, depending on timing, discarded the chainstate that the import was
still using: the node aborted with an assertion in FlushStateToDisk. The activation now waits until
the block files are indexed.

The cycle (remove the block index, restart with reindex) is repeated, because the failure depended
on timing.
"""

import os
import shutil
import time

from test_framework.test_framework import BitcoinTestFramework

CYCLES = 6


class ReindexSnapshotTest(BitcoinTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.setup_clean_chain = True
        self.extra_args = [["-fastprune"]]

    def run_test(self):
        node = self.nodes[0]
        self.generatetoaddress(node, 200, node.get_deterministic_priv_key().address)
        snapshots = node.chain_path / "snapshots"
        files = [f for f in os.listdir(snapshots) if f.endswith(".dat")] if snapshots.exists() else []
        assert files, "the node wrote no automatic snapshot at a checkpoint height"
        self.log.info(f"Snapshot files: {files}")
        self.stop_nodes()
        # Every cycle starts from the same copy of the data directory: after a reindex of a pruned chain
        # only the genesis block is left, and removing its index again is a different case (see the guideline).
        backup = node.chain_path.parent / "chain_backup"
        shutil.copytree(node.chain_path, backup)

        for cycle in range(CYCLES):
            self.log.info(f"Cycle {cycle + 1}: remove the block index, start with reindex")
            shutil.rmtree(node.chain_path)
            shutil.copytree(backup, node.chain_path)
            self.cleanup_folder(node.blocks_path / "index")
            self.start_node(0, extra_args=["-fastprune", "-test=reindex_after_failure_noninteractive_yes"])
            # The blocks below the prune depth are gone, so the reindex finds only what is left of the chain and the
            # headers have to come from peers; what matters here is that the node stays up and answers.
            self.wait_until(lambda: node.getblockcount() >= 0)
            time.sleep(3)
            assert node.process.poll() is None, "the node stopped after the reindex"
            node.getblockchaininfo()
            self.stop_nodes()


if __name__ == "__main__":
    ReindexSnapshotTest(__file__).main()
