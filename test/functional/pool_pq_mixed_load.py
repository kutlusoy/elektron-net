#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Pool load with a mempool of equal numbers of normal and PQ-sized transactions.

Combines the mempool load of mempool_pq_sized_load.py with elektron-net-ppool and 100
simulated Stratum miners (elektron-net-ppool/test/load/stratum-sim.js):

1. Mempool: PQ_TXS normal transactions and PQ_TXS payments with a witness of the size of a
   PQ spend (7.9 KB), relayed to a second node, template size and time.
2. Template sharing: 100 miners connect, then new blocks arrive; getblocktemplate calls,
   time until all miners hold the new job, and CPU of pool and node, with
   TEMPLATE_SHARE_MS=0 (one call per miner) and 1000 (shared).
3. Found blocks: every miner finds one block through the pool (the shares carry no work,
   on regtest almost every share meets the target). Time from submit to answer, block
   size and content.
4. Payout: the blocks mature, the pool pays all miners in one transaction. Ledger, outputs
   and wallet balances are checked against each other.

Needs the pool built: PPOOL_DIR=/path/to/elektron-net-ppool (with dist/ and node_modules)
and node. Without PPOOL_DIR the test is skipped. PQ_TXS defaults to 300, MINERS to 100. SKIP_NOSHARE=1 and SKIP_PAYOUT=1 leave out
the run without template sharing and the found blocks and payout; POOL_EXTRA_ENV is a JSON
object of environment variables for the pool (for example {"BLOCK_POLL_INTERVAL_MS": "100"}).
The results are logged as "PQ-BENCH" lines and, with PQ_RESULTS_FILE set, appended to that file.
"""

import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

from test_framework.messages import COIN, COutPoint, CTransaction, CTxIn, CTxInWitness, CTxOut
from test_framework.test_framework import BitcoinTestFramework, SkipTest
from test_framework.util import assert_equal, p2p_port, rpc_port
from test_framework.wallet import MiniWallet

from mempool_pq_sized_load import FANOUT, FEE, ITEMS, WITNESS_SCRIPT, p2wsh_script, pq_script

PQ_INPUT_VALUE = 4_000_000


def swap_words(block_hash_hex):
    """The prevhash of a mining.notify: internal byte order, every 4 byte word reversed."""
    internal = bytes.fromhex(block_hash_hex)[::-1]
    return b"".join(internal[i:i + 4][::-1] for i in range(0, 32, 4)).hex()


class Sim:
    """The stratum simulator process and the events it reports."""

    def __init__(self, test, port, addresses, workdir, probe_ms=0):
        self.test = test
        self.events = []
        self.lock = threading.Lock()
        self.last_clean = {}
        self.first = {}
        addr_file = workdir / "addresses.json"
        addr_file.write_text(json.dumps(addresses))
        self.proc = subprocess.Popen(
            ["node", str(test.ppool_dir / "test" / "load" / "stratum-sim.js"), "--port", str(port), "--addresses", str(addr_file), "--gap", "5"] + (["--probe-ms", str(probe_ms)] if probe_ms else []),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(workdir / f"sim-{port}.err", "w"), text=True, cwd=str(workdir))
        self.log_file = open(workdir / f"sim-{port}.log", "w")
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        for line in self.proc.stdout:
            e = json.loads(line)
            self.log_file.write(line)
            self.log_file.flush()
            with self.lock:
                self.events.append(e)
                if e["ev"] == "notify":
                    if e["clean"]:
                        self.last_clean[e["client"]] = (e["prevhash"], e["t"])
                    if e["first"]:
                        self.first[e["client"]] = e["t"]

    def command(self, **c):
        self.proc.stdin.write(json.dumps(c) + "\n")
        self.proc.stdin.flush()

    def count(self, ev):
        with self.lock:
            return sum(1 for e in self.events if e["ev"] == ev)

    def clients_on(self, prevhash):
        with self.lock:
            return sum(1 for v in self.last_clean.values() if v[0] == prevhash)

    def times_for(self, prevhash):
        with self.lock:
            return sorted(v[1] for v in self.last_clean.values() if v[0] == prevhash)

    def report(self):
        with self.lock:
            seen = len(self.events)
        self.command(cmd="report")

        def got():
            with self.lock:
                return any(e["ev"] == "report" for e in self.events[seen:])
        self.test.wait_until(got, timeout=30, check_interval=0.1)
        with self.lock:
            return [e for e in self.events[seen:] if e["ev"] == "report"][0]

    def stop(self):
        try:
            self.command(cmd="quit")
        except Exception:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()


class PoolPQMixedLoadTest(BitcoinTestFramework):
    def set_test_params(self):
        self.setup_clean_chain = True
        self.num_nodes = 2
        common = ["-testmandatoryprunedepth=100000", "-maxmempool=1000", "-rpcworkqueue=256", "-rpcthreads=32"]
        self.extra_args = [common + ["-debug=rpc"], common]
        self.rpc_timeout = 600

    def skip_test_if_missing_module(self):
        self.skip_if_no_wallet()

    def log_bench(self, name, value, unit=""):
        line = f"{name}: {value}{(' ' + unit) if unit else ''}"
        self.log.info(f"PQ-BENCH {line}")
        results = os.environ.get("PQ_RESULTS_FILE")
        if results:
            with open(results, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    # --- process helpers ---------------------------------------------------------------

    @staticmethod
    def cpu_seconds(pid):
        with open(f"/proc/{pid}/stat") as f:
            fields = f.read().rsplit(")", 1)[1].split()
        return (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")

    @staticmethod
    def peak_rss_mb(pid):
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmHWM"):
                    return int(line.split()[1]) / 1024
        return 0

    def gbt_calls(self):
        with open(self.nodes[0].debug_log_path, encoding="utf-8", errors="replace") as f:
            return sum(1 for line in f if "method=getblocktemplate" in line)

    def start_pool(self, name, share_ms, pool_address, extra_env=None):
        workdir = Path(self.options.tmpdir) / name
        (workdir / "DB").mkdir(parents=True)
        env = dict(os.environ)
        env.update({
            "ELEKTRON_RPC_URL": "http://127.0.0.1",
            "ELEKTRON_RPC_PORT": str(rpc_port(0)),
            "ELEKTRON_RPC_COOKIEFILE": str(self.nodes[0].chain_path / ".cookie"),
            "WALLET_RPC_COOKIEFILE": str(self.nodes[0].chain_path / ".cookie"),
            "ELEKTRON_RPC_TIMEOUT": "60000",
            "WALLET_RPC_WALLET_NAME": "pool",
            "WALLET_RPC_TIMEOUT": "120000",
            "API_PORT": str(self.api_port),
            "STRATUM_PORT": str(self.stratum_port),
            "NETWORK": "regtest",
            "POOL_WALLET_ADDRESS": pool_address,
            "POOL_IDENTIFIER": "load-test",
            "JWT_SECRET": "load-test-secret",
            "HOBBY_MINER_USER_AGENTS": "NerdMiner",
            "HOBBY_MINER_DIFFICULTY": "0.000000000001",
            "TEMPLATE_SHARE_MS": str(share_ms),
            "DIFFICULTY_CHECK_INTERVAL_MS": "86400000",  # no vardiff during the run
            "PAYOUT_DRY_RUN": "false",
            "PAYOUT_INTERVAL_MINUTES": "1",
            "MIN_PAYOUT_THRESHOLD_SATS": "1000",
            "PAYOUT_CONFIRMATIONS_REQUIRED": "1",
            "POOL_FEE_PERCENT": "1.0",
            "PPLNS_WINDOW_MINUTES": "90",
        })
        env.update(extra_env or {})
        env.update(json.loads(os.environ.get("POOL_EXTRA_ENV", "{}")))
        log = open(workdir / "pool.log", "w")
        proc = subprocess.Popen(["node", str(self.ppool_dir / "dist" / "main.js")], cwd=str(workdir), env=env, stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + 90
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"pool exited: {(workdir / 'pool.log').read_text()[-2000:]}")
            if "Stratum server is listening" in (workdir / "pool.log").read_text():
                break
            time.sleep(0.5)
        else:
            raise AssertionError("pool did not start")
        return proc, workdir

    @staticmethod
    def stop_proc(proc):
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()

    # --- mempool -----------------------------------------------------------------------

    def build_mempool(self, wallet, total):
        node, peer = self.nodes
        fanouts = -(-total // FANOUT)
        self.generate(wallet, 101 + 2 * fanouts, sync_fun=self.no_op)
        all_utxos = wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)
        utxos, small_utxos = all_utxos[:fanouts], all_utxos[fanouts:2 * fanouts]
        # PQ-sized inputs
        funding = []
        for n, utxo in enumerate(utxos):
            count = min(FANOUT, total - n * FANOUT)
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(COutPoint(int(utxo["txid"], 16), utxo["vout"]), nSequence=0xfffffffe)]
            each = min(PQ_INPUT_VALUE, (int(utxo["value"] * COIN) - 100_000) // (count + 1))
            self.pq_input_value = each
            tx.vout = [CTxOut(each, p2wsh_script()) for _ in range(count)]
            tx.vout.append(CTxOut(int(utxo["value"] * COIN) - count * each - 100_000, bytearray(wallet.get_output_script())))
            wallet.sign_tx(tx)
            node.sendrawtransaction(tx.serialize().hex())
            funding.append(tx)
        # small inputs for the normal transactions
        small = []
        for utxo in small_utxos:
            small.extend(wallet.send_self_transfer_multi(from_node=node, utxos_to_spend=[utxo], num_outputs=FANOUT)["new_utxos"])
        self.generate(node, 1)
        small = small[:total]
        coins = [COutPoint(int(tx.txid_hex, 16), v) for tx in funding for v, o in enumerate(tx.vout) if o.scriptPubKey == p2wsh_script()][:total]

        pq_txs = []
        for i, coin in enumerate(coins):
            tx = CTransaction()
            tx.version = 2
            tx.vin = [CTxIn(coin, nSequence=0xfffffffe)]
            out_value = (self.pq_input_value - FEE - 2_000) // 2
            tx.vout = [CTxOut(out_value, pq_script(2 * i + 1)), CTxOut(out_value, pq_script(2 * i + 2))]
            wit = CTxInWitness()
            wit.scriptWitness.stack = ITEMS + [bytes(WITNESS_SCRIPT)]
            tx.wit.vtxinwit = [wit]
            pq_txs.append(tx)
        self.log_bench("PQ-sized payment", f"{pq_txs[0].get_weight()} WU")

        t0 = time.perf_counter()
        for pq, utxo in zip(pq_txs, small):
            node.sendrawtransaction(pq.serialize().hex())
            wallet.send_self_transfer(from_node=node, utxo_to_spend=utxo)
        accept_s = time.perf_counter() - t0
        info = node.getmempoolinfo()
        self.log_bench("mixed mempool", f"{info['size']} transactions ({total} normal, {total} PQ-sized), {info['bytes'] / 1e6:.2f} MB, accepted {info['size'] / accept_s:.0f} tx/s")
        assert_equal(info["size"], 2 * total)
        t0 = time.perf_counter()
        self.wait_until(lambda: peer.getmempoolinfo()["size"] == 2 * total, timeout=900)
        self.log_bench("relay of the mixed mempool", f"{time.perf_counter() - t0:.1f}", "s")
        t0 = time.perf_counter()
        template = node.getblocktemplate({"rules": ["segwit"]})
        self.log_bench("getblocktemplate with the mixed mempool", f"{(time.perf_counter() - t0) * 1000:.0f} ms, {len(json.dumps(template)) / 1e6:.2f} MB of JSON, {len(template['transactions'])} transactions, {sum(t['weight'] for t in template['transactions'])} WU")

    # --- scenarios ---------------------------------------------------------------------

    def notify_rounds(self, share_ms, pool_address, miner_addresses, burner):
        # High session difficulty: a share for a current job is answered "Difficulty too low", a
        # share for a job the pool already dropped "Job not found" (stale); no probe share is a block.
        self.job_rounds(f"TEMPLATE_SHARE_MS={share_ms}", lambda: self.start_pool(f"pool_share{share_ms}", share_ms, pool_address, {"HOBBY_MINER_DIFFICULTY": "1000000"}),
                        self.stratum_port, miner_addresses, burner)

    def job_rounds(self, tag, start, port, miner_addresses, burner, stop_pool=True, pool=None, workdir=None):
        """Miners connect to `port`, new blocks arrive; measures calls to the node, the time until all
        miners hold the new job, stale shares (probe), CPU and memory. `start` returns (process, workdir)."""
        node = self.nodes[0]
        if pool is None:
            pool, workdir = start()
        calls0, t0 = self.template_calls(), time.time()
        sim = Sim(self, port, miner_addresses, workdir, probe_ms=1000)
        n = len(miner_addresses)
        self.wait_until(lambda: len(sim.first) == n, timeout=300, check_interval=0.5)
        self.log_bench(f"[{tag}] {n} miners connected and got a job", f"{time.time() - t0:.1f} s, {self.template_calls() - calls0} template calls to the node")
        time.sleep(3)
        sim.command(cmd="reset")
        cpu0 = self.cpu_seconds(pool.pid)
        node_cpu0 = self.cpu_seconds(node.process.pid)
        rounds = int(os.environ.get("ROUNDS", "3"))
        for r in range(rounds):
            calls = self.template_calls()
            block_hash = self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)["hash"]
            t_block = time.time() * 1000
            prevhash = swap_words(block_hash)
            self.wait_until(lambda: sim.clients_on(prevhash) == n, timeout=300, check_interval=0.2)
            lat = [t - t_block for t in sim.times_for(prevhash)]
            self.log_bench(f"[{tag}] new block {r + 1}", f"{self.template_calls() - calls} template calls to the node, all {n} miners hold the new job after {max(lat):.0f} ms (median {lat[len(lat) // 2]:.0f} ms)")
        rep = sim.report()
        replies = rep["replies"]
        total = sum(replies.values())
        stale = sum(v for k, v in replies.items() if "not found" in k.lower() or "stale" in k.lower())
        dup = sum(v for k, v in replies.items() if "uplicate" in k)
        # every miner sends one probe share per second, so a stale share is a second of stale work
        self.log_bench(f"[{tag}] probe shares during the {rounds} blocks", f"{total} shares, {stale} stale, {dup} duplicate, answers {json.dumps(replies)}")
        self.log_bench(f"[{tag}] stale work per miner and block", f"{stale / (n * rounds):.2f} s (of a 60 s block interval: {100 * stale / (n * rounds) / 60:.2f} %)")
        self.log_bench(f"[{tag}] jobs that repeat earlier work of the same miner", f"{rep['repeatedJobs']} of {rep['notifies']}")
        self.log_bench(f"[{tag}] CPU for the {rounds} blocks", f"pool {self.cpu_seconds(pool.pid) - cpu0:.1f} s, node {self.cpu_seconds(node.process.pid) - node_cpu0:.1f} s")
        self.log_bench(f"[{tag}] pool peak memory", f"{self.peak_rss_mb(pool.pid):.0f} MB")
        sim.stop()
        if stop_pool:
            self.stop_proc(pool)
        return pool, workdir

    # --- photonpool ---------------------------------------------------------------------

    def template_calls(self):
        with open(self.nodes[0].debug_log_path, encoding="utf-8", errors="replace") as f:
            return sum(1 for line in f if "method=getblocktemplate" in line or "method=getattestationbatch" in line)

    def start_photon(self, name, pool_addresses, initial_difficulty, min_difficulty, extra_toml=""):
        binary = Path(os.environ.get("PHOTOND", str(self.photon_dir / "target" / "release" / "photond")))
        workdir = Path(self.options.tmpdir) / name
        workdir.mkdir(parents=True)
        self.photon_ports = {m: p2p_port(10 + i) for i, m in enumerate(("solo", "pplns", "pps"))}
        ports = "\n".join(f'[[stratum.ports]]\nlisten = "127.0.0.1:{p}"\nmode = "{m}"\n' for m, p in self.photon_ports.items())
        addrs = ", ".join(f'"{a}"' for a in pool_addresses)
        (workdir / "photond.toml").write_text(f"""
[node]
rpc_url = "http://127.0.0.1:{rpc_port(0)}"
auth = "cookie:{self.nodes[0].chain_path / '.cookie'}"
poll_ms = 100
[pool]
network = "regtest"
payout_addresses = [{addrs}]
min_candidates = 2
[stratum]
initial_difficulty = {initial_difficulty}
min_difficulty = {min_difficulty}
max_difficulty = 1.0e12
require_address = true
{ports}
[payout]
default_mode = "pplns"
modes = ["solo", "pplns", "pps"]
min_payout_leptons = 1000
dry_run = false
interval_secs = 10
wallet = "pool"
maturity_poll_secs = 5
fee_from_explorer = false
fee_rate = 2.0
[payout.pps]
enabled = true
reserve_min = 2.0
[registry]
enabled = false
[api]
listen = "127.0.0.1:{self.api_port}"
ui_dir = ""
[ledger]
path = "{workdir / 'photond.db'}"
{extra_toml}
""")
        log = open(workdir / "pool.log", "w")
        proc = subprocess.Popen([str(binary), "-c", str(workdir / "photond.toml"), "run"], cwd=str(workdir), stdout=log, stderr=subprocess.STDOUT)
        deadline = time.time() + 120
        while time.time() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"photond exited: {(workdir / 'pool.log').read_text()[-3000:]}")
            ok = 0
            for p in self.photon_ports.values():
                try:
                    socket.create_connection(("127.0.0.1", p), timeout=1).close()
                    ok += 1
                except OSError:
                    pass
            if ok == len(self.photon_ports):
                return proc, workdir
            time.sleep(0.5)
        raise AssertionError("photond did not start")

    def found_blocks_and_payout(self, pool_address, miner_addresses, burner, miners_wallet, pool_wallet):
        node = self.nodes[0]
        n = len(miner_addresses)
        pool, workdir = self.start_pool("pool_payout", 1000, pool_address)
        sim = Sim(self, self.stratum_port, miner_addresses, workdir)
        self.wait_until(lambda: len(sim.first) == n, timeout=300, check_interval=0.5)
        start_height = node.getblockcount()
        durations, sizes, txcounts, node_ms = [], [], [], []
        for k in range(n):
            for attempt in range(40):
                with sim.lock:
                    seen = len(sim.events)
                t_send = time.time()
                sim.command(cmd="submit", client=k)

                def answered():
                    with sim.lock:
                        return any(e["ev"] == "submit" and e["client"] == k for e in sim.events[seen:])
                self.wait_until(answered, timeout=120, check_interval=0.05)
                with sim.lock:
                    res = [e for e in sim.events[seen:] if e["ev"] == "submit" and e["client"] == k][0]
                if res["ok"]:
                    # a valid share is a block with a chance of about one in two
                    try:
                        self.wait_until(lambda: node.getblockcount() == start_height + k + 1, timeout=3, check_interval=0.01)
                    except AssertionError:
                        continue
                    node_ms.append((time.time() - t_send) * 1000)
                    break
            assert node.getblockcount() == start_height + k + 1, f"miner {k}: no block, last answer {res}"
            durations.append(res["ms"])
            tip = node.getbestblockhash()
            assert_equal(node.getblockcount(), start_height + k + 1)
            block = node.getblock(tip, 1)
            sizes.append(block["weight"])
            txcounts.append(len(block["tx"]) - 1)
            self.wait_until(lambda: sim.clients_on(swap_words(tip)) == n, timeout=120, check_interval=0.2)
        durations.sort()
        node_ms.sort()
        self.log_bench(f"{n} blocks found through the pool", f"answer to the miner: median {durations[n // 2]} ms; block accepted by the node: median {node_ms[n // 2]:.0f} ms, max {node_ms[-1]:.0f} ms")
        self.log_bench("transactions in those blocks", f"first {txcounts[0]} ({sizes[0]} WU), total {sum(txcounts)}, mempool left {node.getmempoolinfo()['size']}")
        assert txcounts[0] > 100
        sim.stop()

        self.log.info("Mature the rewards")
        for _ in range(110):
            self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)
        self.sync_all()
        self.log.info("Wait for the payout")
        logfile = workdir / "pool.log"
        pattern = re.compile(r"PPLNS payout batch sent: txid=(\w+), miners=(\d+), totalLep=(\d+)")
        t0 = time.time()
        self.wait_until(lambda: pattern.search(logfile.read_text()) is not None, timeout=240, check_interval=2)
        m = pattern.search(logfile.read_text())
        txid, paid_miners, total_lep = m.group(1), int(m.group(2)), int(m.group(3))
        self.log_bench("payout", f"{paid_miners} miners, {total_lep} lep, one transaction {txid[:16]}")
        assert_equal(paid_miners, n)
        assert txid in node.getrawmempool()
        self.generateblock(node, output=burner, transactions=[txid], sync_fun=self.no_op)
        raw = node.getrawtransaction(txid, True, node.getbestblockhash())
        self.log_bench("payout transaction", f"{raw['weight']} WU, {len(raw['vin'])} inputs, {len(raw['vout'])} outputs")
        assert raw["weight"] <= 400_000, "payout is not standard"

        db = sqlite3.connect(str(workdir / "DB" / "public-pool.sqlite"))
        table = db.execute("select name from sqlite_master where name like '%payout%ledger%'").fetchone()[0]
        self.wait_until(lambda: db.execute(f"select count(*) from \"{table}\" where status != 'CONFIRMED'").fetchone()[0] == 0, timeout=240, check_interval=3)
        rows = db.execute(f"select minerAddress, sum(amountSats) from \"{table}\" group by minerAddress").fetchall()
        ledger = {a: int(s) for a, s in rows}
        on_chain = {}
        for o in raw["vout"]:
            addr = o["scriptPubKey"].get("address")
            if addr in ledger:
                on_chain[addr] = int(round(o["value"] * COIN))
        assert_equal(on_chain, ledger)
        assert_equal(sum(ledger.values()), total_lep)
        received = sum(int(round(miners_wallet.getreceivedbyaddress(a) * COIN)) for a in miner_addresses)
        assert_equal(received, total_lep)
        self.log_bench("ledger, transaction and miner wallet agree", f"{len(ledger)} miners, {total_lep} lep, all CONFIRMED")
        self.log_bench("pool peak memory over the whole run", f"{self.peak_rss_mb(pool.pid):.0f} MB")
        self.stop_proc(pool)

    def run_photon(self, pool_wallet, miners_wallet, miner_addresses, burner):
        pool_addresses = [pool_wallet.getnewaddress() for _ in range(4)]
        # PPS needs a funded pool wallet (reserve_min): four block rewards go to the pool wallet and mature.
        # The chain must also be beyond the attestation fix height (110 on regtest).
        for _ in range(4):
            self.generateblock(self.nodes[0], output=pool_addresses[0], transactions=[], sync_fun=self.no_op)
        while self.nodes[0].getblockcount() < 215:
            self.generateblock(self.nodes[0], output=burner, transactions=[], sync_fun=self.no_op)
        self.log_bench("pool wallet before the run", f"{pool_wallet.getbalance()} ELEK spendable")
        pool, workdir = self.start_photon("photon_jobs", pool_addresses, 1000000, 1000000)
        for mode in ("solo", "pplns", "pps"):
            self.log.info(f"photonpool, mode {mode}: jobs")
            self.job_rounds(f"photonpool {mode}", None, self.photon_ports[mode], miner_addresses, burner, stop_pool=False, pool=pool, workdir=workdir)
        self.stop_proc(pool)

    def run_test(self):
        which = os.environ.get("POOL", "ppool")
        if which == "photonpool":
            photon = os.environ.get("PHOTON_DIR")
            if not photon or not (Path(os.environ.get("PHOTOND", str(Path(photon) / "target" / "release" / "photond")))).exists():
                raise SkipTest("PHOTON_DIR with a release build of elektron-net-photonpool is needed")
            self.photon_dir = Path(photon)
            self.ppool_dir = Path(os.environ["PPOOL_DIR"])  # the simulated miners
        else:
            ppool = os.environ.get("PPOOL_DIR")
            if not ppool or not (Path(ppool) / "dist" / "main.js").exists():
                raise SkipTest("PPOOL_DIR with a built elektron-net-ppool is needed")
            self.ppool_dir = Path(ppool)
        self.stratum_port, self.api_port = p2p_port(8), p2p_port(9)
        total = int(os.environ.get("PQ_TXS", "300"))
        miners = int(os.environ.get("MINERS", "100"))
        node = self.nodes[0]

        node.createwallet("pool")
        node.createwallet("miners")
        pool_wallet, miners_wallet = node.get_wallet_rpc("pool"), node.get_wallet_rpc("miners")
        pool_address = pool_wallet.getnewaddress()
        burner = miners_wallet.getnewaddress()
        miner_addresses = [miners_wallet.getnewaddress() for _ in range(miners)]
        self.log_bench("pool address", pool_address)

        wallet = MiniWallet(node)
        self.build_mempool(wallet, total)

        if which == "photonpool":
            self.run_photon(pool_wallet, miners_wallet, miner_addresses, burner)
            return

        self.log.info("Template sharing")
        if not os.environ.get("SKIP_NOSHARE"):
            self.notify_rounds(0, pool_address, miner_addresses, burner)
        self.notify_rounds(1000, pool_address, miner_addresses, burner)

        if not os.environ.get("SKIP_PAYOUT"):
            self.log.info("Found blocks and payout")
            self.found_blocks_and_payout(pool_address, miner_addresses, burner, miners_wallet, pool_wallet)


if __name__ == '__main__':
    PoolPQMixedLoadTest(__file__).main()
