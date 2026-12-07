#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""A payout that needs more coins than fit into one transaction (EIP-0002, post-quantum signatures).

The wallet refuses a transaction above the standard weight of 400,000 WU. With normal signatures that is
about 1,470 inputs; with post-quantum signatures (about 8 KB per input) 48. The pool wallet here holds 3,360
small coins and owes 40 miners 24 coins in total, which needs about 2,400 inputs: more than one
transaction can take. The pool must split the payout over several transactions (every one standard), pay
every miner exactly once, and merge the many small coins afterwards.

POOL=ppool (default) needs elektron-net-ppool built (PPOOL_DIR=/path/to/elektron-net-ppool with dist/ and
node_modules); POOL=photonpool needs a release build of elektron-net-photonpool (PHOTON_DIR=/path/to/elektron-net-photonpool).
Without these the test is skipped. The results are logged as "PQ-BENCH" lines.
"""

import os
import re
import sqlite3
import subprocess
import time
from pathlib import Path

from test_framework.messages import COIN, COutPoint, CTransaction, CTxIn, CTxOut
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, p2p_port, rpc_port
from test_framework.wallet import MiniWallet

MINERS = 40
CREDIT = 60_000_000  # 0.6 coins per miner
COIN_VALUE = 1_000_000  # 0.01 coin per wallet coin
FUNDING_TXS = 7
COINS_PER_TX = 480


class PoolPayoutWeightTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 1
        self.extra_args = [["-testmandatoryprunedepth=100000", "-rpcworkqueue=256", "-rpcthreads=16"]]
        self.rpc_timeout = 600

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def log_bench(self, name, value):
        line = f"{name}: {value}"
        self.log.info(f"PQ-BENCH {line}")
        results = os.environ.get("PQ_RESULTS_FILE")
        if results:
            with open(results, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def start_pool(self, workdir, extra_env):
        env = dict(os.environ)
        cookie = str(self.nodes[0].chain_path / ".cookie")
        env.update({
            "ELEKTRON_RPC_URL": "http://127.0.0.1", "ELEKTRON_RPC_PORT": str(rpc_port(0)), "ELEKTRON_RPC_COOKIEFILE": cookie,
            "WALLET_RPC_COOKIEFILE": cookie, "WALLET_RPC_WALLET_NAME": "pool", "WALLET_RPC_TIMEOUT": "120000", "ELEKTRON_RPC_TIMEOUT": "60000",
            "API_PORT": str(p2p_port(9)), "STRATUM_PORT": str(p2p_port(8)), "NETWORK": "regtest", "POOL_WALLET_ADDRESS": self.pool_address,
            "POOL_IDENTIFIER": "payout-test", "JWT_SECRET": "payout-test-secret-0123456789abcdefghij", "PAYOUT_DRY_RUN": "false", "PAYOUT_INTERVAL_MINUTES": "1",
            "MIN_PAYOUT_THRESHOLD_SATS": "1000", "PAYOUT_CONFIRMATIONS_REQUIRED": "1", "POOL_FEE_PERCENT": "1.0",
        })
        env.update(extra_env)
        log = open(workdir / "pool.log", "a")
        proc = subprocess.Popen(["node", str(self.ppool_dir / "dist" / "main.js")], cwd=str(workdir), env=env, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"pool exited: {(workdir / 'pool.log').read_text()[-2000:]}")
            if "Stratum server is listening" in (workdir / "pool.log").read_text():
                return proc
            time.sleep(0.5)
        raise AssertionError("pool did not start")

    def start_photon(self, workdir, consolidate_above, batch, max_txs):
        (workdir / "photond.toml").write_text(f"""
[node]
rpc_url = "http://127.0.0.1:{rpc_port(0)}"
auth = "cookie:{self.nodes[0].chain_path / '.cookie'}"
poll_ms = 100
[pool]
network = "regtest"
payout_addresses = ["{self.pool_address}"]
min_candidates = 1
[stratum]
listen = "127.0.0.1:{p2p_port(8)}"
[payout]
modes = ["pplns"]
default_mode = "pplns"
min_payout_leptons = 1000
dry_run = false
interval_secs = 10
wallet = "pool"
maturity_poll_secs = 5
fee_from_explorer = false
fee_rate = 2.0
max_outputs_per_tx = 100
consolidate_above_coins = {consolidate_above}
consolidate_batch = {batch}
consolidate_max_txs = {max_txs}
[registry]
enabled = false
[api]
listen = "127.0.0.1:{p2p_port(9)}"
ui_dir = ""
[ledger]
path = "{workdir / 'photond.db'}"
""")
        binary = Path(os.environ.get("PHOTOND", str(self.photon_dir / "target" / "release" / "photond")))
        log = open(workdir / "pool.log", "a")
        proc = subprocess.Popen([str(binary), "-c", str(workdir / "photond.toml"), "run"], cwd=str(workdir), stdout=log, stderr=subprocess.STDOUT)
        time.sleep(3)
        if proc.poll() is not None:
            raise AssertionError(f"photond exited: {(workdir / 'pool.log').read_text()[-2000:]}")
        return proc

    def start(self, workdir, above, batch="100", max_txs="3"):
        if self.which == "photonpool":
            return self.start_photon(workdir, above, batch, max_txs)
        return self.start_pool(workdir, {"PAYOUT_CONSOLIDATE_ABOVE_COINS": str(above), "PAYOUT_CONSOLIDATE_BATCH": batch, "PAYOUT_CONSOLIDATE_MAX_TXS": max_txs})

    def log_text(self, workdir):
        import re as _re
        return _re.sub(r"\x1b\[[0-9;]*m", "", (workdir / "pool.log").read_text())

    @staticmethod
    def stop(proc):
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()

    def run_test(self):
        self.which = os.environ.get("POOL", "ppool")
        if self.which == "photonpool":
            photon = os.environ.get("PHOTON_DIR")
            if not photon or not Path(os.environ.get("PHOTOND", str(Path(photon) / "target" / "release" / "photond"))).exists():
                raise SkipTest("PHOTON_DIR with a release build of elektron-net-photonpool is needed")
            self.photon_dir = Path(photon)
        else:
            ppool = os.environ.get("PPOOL_DIR")
            if not ppool or not (Path(ppool) / "dist" / "main.js").exists():
                raise SkipTest("PPOOL_DIR with a built elektron-net-ppool is needed")
            self.ppool_dir = Path(ppool)
        node = self.nodes[0]
        node.createwallet("pool")
        node.createwallet("miners")
        pool_wallet, miners_wallet = node.get_wallet_rpc("pool"), node.get_wallet_rpc("miners")
        self.pool_address = pool_wallet.getnewaddress()
        miner_addresses = [miners_wallet.getnewaddress() for _ in range(MINERS)]
        burner = miners_wallet.getnewaddress()

        self.log.info("Fill the pool wallet with many small coins")
        wallet = MiniWallet(node)
        self.generate(wallet, 101 + FUNDING_TXS, sync_fun=self.no_op)
        pool_script = bytes.fromhex(pool_wallet.getaddressinfo(self.pool_address)["scriptPubKey"])
        for utxo in wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)[:FUNDING_TXS]:
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(COutPoint(int(utxo["txid"], 16), utxo["vout"]), nSequence=0xfffffffe)]
            tx.vout = [CTxOut(COIN_VALUE, pool_script) for _ in range(COINS_PER_TX)]
            tx.vout.append(CTxOut(int(utxo["value"] * COIN) - COINS_PER_TX * COIN_VALUE - 100_000, bytearray(wallet.get_output_script())))
            wallet.sign_tx(tx)
            node.sendrawtransaction(tx.serialize().hex())
        self.generate(node, 1, sync_fun=self.no_op)
        for _ in range(3):
            self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)
        coins = len(pool_wallet.listunspent(1))
        assert_equal(coins, FUNDING_TXS * COINS_PER_TX)
        self.log_bench("pool wallet before the payout", f"{coins} coins of 0.01, {coins // 100} coins in total")

        self.log.info("Create the ledger of the pool, then write what it owes")
        workdir = Path(self.options.tmpdir) / "pool"
        (workdir / "DB").mkdir(parents=True)
        proc = self.start(workdir, 0)
        self.stop(proc)
        if self.which == "photonpool":
            db = sqlite3.connect(str(workdir / "photond.db"))
            for address in miner_addresses:
                db.execute("insert into balance(account, confirmed, paid) values (?, ?, 0)", (address, CREDIT))
        else:
            db = sqlite3.connect(str(workdir / "DB" / "public-pool.sqlite"))
            for address in miner_addresses:
                db.execute("insert into payout_ledger_entity(minerAddress, blockHeight, amountSats, status, createdAt, updatedAt) values (?, 1, ?, 'PENDING', datetime('now'), datetime('now'))", (address, CREDIT))
        db.commit()
        db.close()
        owed = MINERS * CREDIT
        self.log_bench(f"[{self.which}] owed to the miners", f"{MINERS} miners, {owed / COIN:.2f} coins, about {owed // COIN_VALUE} inputs; one transaction takes about 1,470")

        self.log.info("The pool pays")
        proc = self.start(workdir, 0)
        if self.which == "photonpool":
            pattern = re.compile(r"payout \d+: (\d+) accounts, tx (\w+)")
            parse = lambda text: [(m.group(2), int(m.group(1))) for m in pattern.finditer(text)]
        else:
            pattern = re.compile(r"PPLNS payout batch sent: txid=(\w+), miners=(\d+), totalLep=(\d+)")
            parse = lambda text: [(m.group(1), int(m.group(2))) for m in pattern.finditer(text)]
        t0 = time.time()
        self.wait_until(lambda: sum(n for _, n in parse(self.log_text(workdir))) == MINERS, timeout=240, check_interval=2)
        sent = parse(self.log_text(workdir))
        assert len(sent) >= 2, "the payout was not split"
        assert_equal(len({t for t, _ in sent}), len(sent))

        self.generateblock(node, output=burner, transactions=[t for t, _ in sent if t in node.getrawmempool()], sync_fun=self.no_op)
        paid = {}
        for txid, _ in sent:
            raw = pool_wallet.gettransaction(txid, True, True)["decoded"]
            assert raw["weight"] <= 400_000, f"{txid} is not standard"
            self.log_bench("payout transaction", f"{raw['weight']} WU, {len(raw['vin'])} inputs, {len(raw['vout'])} outputs")
            for o in raw["vout"]:
                a = o["scriptPubKey"].get("address")
                if a in miner_addresses:
                    paid[a] = paid.get(a, 0) + int(round(o["value"] * COIN))
        assert_equal(paid, {a: CREDIT for a in miner_addresses})
        for a in miner_addresses:
            assert_equal(int(round(miners_wallet.getreceivedbyaddress(a) * COIN)), CREDIT)
        paid_total = sum(paid.values())
        self.log_bench(f"[{self.which}] payout", f"{len(sent)} transactions for {MINERS} miners after {time.time() - t0:.0f} s (" + ", ".join(f"{n} miners" for _, n in sent) + f"); {paid_total / COIN:.2f} coins")
        if self.which == "photonpool":
            db = sqlite3.connect(str(workdir / "photond.db"))
            assert_equal(db.execute("select count(*) from balance where confirmed != 0").fetchone()[0], 0)
            assert_equal(db.execute("select sum(paid) from balance").fetchone()[0], owed)
            assert_equal(db.execute("select count(*) from payouts where status = 'failed'").fetchone()[0], 0)
            assert_equal(db.execute("select count(*) from payouts where txid is not null").fetchone()[0], len(sent))
        else:
            db = sqlite3.connect(str(workdir / "DB" / "public-pool.sqlite"))
            assert_equal(db.execute("select count(*) from payout_ledger_entity where status = 'PENDING'").fetchone()[0], 0)
            assert_equal(db.execute("select count(distinct txid) from payout_ledger_entity where status in ('SENT', 'CONFIRMED')").fetchone()[0], len(sent))
        self.log_bench(f"[{self.which}] every miner paid once", f"{MINERS} miners, {MINERS * CREDIT} lep; every transaction standard; ledger, transactions and miner wallets agree")
        self.stop(proc)

        self.log.info("The pool merges the small coins")
        before = len(pool_wallet.listunspent(1))
        proc = self.start(workdir, 300, "800", "3")
        merged = re.compile(r"consolidation: (\d+) coins merged, (?:tx|txid=) ?(\w+)")
        self.wait_until(lambda: len(merged.findall(self.log_text(workdir))) >= 1, timeout=240, check_interval=2)
        found = merged.findall(self.log_text(workdir))
        self.generateblock(node, output=burner, transactions=[t for _, t in found if t in node.getrawmempool()], sync_fun=self.no_op)
        after = len(pool_wallet.listunspent(1))
        self.log_bench(f"[{self.which}] consolidation", f"{len(found)} transactions merged {sum(int(n) for n, _ in found)} coins; the wallet had {before} coins, now {after}")
        assert after <= before - 700, f"{before} coins before, {after} after"
        assert after <= 300 + 1, "the wallet is not below the limit"
        self.stop(proc)


if __name__ == '__main__':
    PoolPayoutWeightTest(__file__).main()
