#!/usr/bin/env python3
# Copyright (c) 2026-present The Elektron Net developers
# Distributed under the MIT software license, see the accompanying
# file COPYING or http://www.opensource.org/licenses/mit-license.php.
"""Pool load with a mempool of normal, PQ-sized or equal numbers of both transactions (MIX).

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
and node. Without PPOOL_DIR the test is skipped. PQ_TXS (per kind) defaults to 300, MINERS to 100, MIX=normal|mixed|pq to mixed. SKIP_NOSHARE=1 and SKIP_PAYOUT=1 leave out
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
        proc = subprocess.Popen(["node", str(self.daemon_dir / "dist" / "main.js")], cwd=str(workdir), env=env, stdout=log, stderr=subprocess.STDOUT)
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
        # MIX=normal|mixed|pq: which kinds of transactions fill the mempool (total of each kind)
        mix = os.environ.get("MIX", "mixed")
        assert mix in ("normal", "mixed", "pq"), mix
        n_pq = total if mix in ("mixed", "pq") else 0
        n_normal = total if mix in ("mixed", "normal") else 0
        fanouts = -(-total // FANOUT)
        self.generate(wallet, 101 + 2 * fanouts, sync_fun=self.no_op)
        all_utxos = wallet.get_utxos(include_immature_coinbase=False, mark_as_spent=True)
        utxos, small_utxos = all_utxos[:fanouts], all_utxos[fanouts:2 * fanouts]
        # PQ-sized inputs
        funding = []
        for n, utxo in enumerate(utxos if n_pq else []):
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
        for utxo in (small_utxos if n_normal else []):
            small.extend(wallet.send_self_transfer_multi(from_node=node, utxos_to_spend=[utxo], num_outputs=FANOUT)["new_utxos"])
        self.generate(node, 1)
        small = small[:n_normal]
        coins = [COutPoint(int(tx.txid_hex, 16), v) for tx in funding for v, o in enumerate(tx.vout) if o.scriptPubKey == p2wsh_script()][:n_pq]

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
        if pq_txs:
            self.log_bench("PQ-sized payment", f"{pq_txs[0].get_weight()} WU")

        t0 = time.perf_counter()
        for i in range(max(n_pq, n_normal)):
            if i < n_pq:
                node.sendrawtransaction(pq_txs[i].serialize().hex())
            if i < n_normal:
                wallet.send_self_transfer(from_node=node, utxo_to_spend=small[i])
        accept_s = time.perf_counter() - t0
        info = node.getmempoolinfo()
        self.log_bench(f"{mix} mempool", f"{info['size']} transactions ({n_normal} normal, {n_pq} PQ-sized), {info['bytes'] / 1e6:.2f} MB, accepted {info['size'] / accept_s:.0f} tx/s")
        assert_equal(info["size"], n_pq + n_normal)
        t0 = time.perf_counter()
        self.wait_until(lambda: peer.getmempoolinfo()["size"] == n_pq + n_normal, timeout=900)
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
        # PROBE_MS: every miner sends a share every PROBE_MS ms (1000; a few ms simulates hungry ASIC miners)
        probe_ms = int(os.environ.get("PROBE_MS", "1000"))
        sim = Sim(self, port, miner_addresses, workdir)
        n = len(miner_addresses)
        self.wait_until(lambda: len(sim.first) == n, timeout=300, check_interval=0.5)
        self.log_bench(f"[{tag}] {n} miners connected and got a job", f"{time.time() - t0:.1f} s, {self.template_calls() - calls0} template calls to the node")
        time.sleep(3)
        sim.command(cmd="reset")
        sim.command(cmd="probe", ms=probe_ms)  # the shares start when all miners are connected and hold a job
        t_probe = time.time()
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
        # every miner sends one probe share per probe_ms, so a stale share is probe_ms of stale work
        elapsed = time.time() - t_probe
        self.log_bench(f"[{tag}] probe shares during the {rounds} blocks", f"{total} shares ({total / elapsed:.0f} per second from {n} miners, one every {probe_ms} ms each), {stale} stale ({100 * stale / max(total, 1):.2f} %), {dup} duplicate ({100 * dup / max(total, 1):.3f} %), answers {json.dumps(replies)}")
        stale_s = stale * probe_ms / 1000 / (n * rounds)
        self.log_bench(f"[{tag}] stale work per miner and block", f"{stale_s:.2f} s (of a 60 s block interval: {100 * stale_s / 60:.2f} %)")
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
        # BLOCKS limits the miners that find a block (default: all). Every block of the PPLNS window credits every
        # miner of the window, so n miners finding n blocks make n * n ledger rows to pay.
        nb = min(n, int(os.environ.get("BLOCKS", n)))
        for k in range(nb):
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
                        self.wait_until(lambda: node.getblockcount() == start_height + k + 1, timeout=1, check_interval=0.01)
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
        self.log_bench(f"{nb} blocks found through the pool", f"answer to the miner: median {durations[nb // 2]} ms; block accepted by the node: median {node_ms[nb // 2]:.0f} ms, max {node_ms[-1]:.0f} ms")
        self.log_bench("transactions in those blocks", f"first {txcounts[0]} ({sizes[0]} WU), total {sum(txcounts)}, mempool left {node.getmempoolinfo()['size']}")
        assert txcounts[0] > min(100, int(os.environ.get("PQ_TXS", "300")) // 2)
        sim.stop()

        self.log.info("Mature the rewards")
        for _ in range(110):
            self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)
        self.sync_all()
        self.log.info("Wait for the payout")
        logfile = workdir / "pool.log"
        pattern = re.compile(r"PPLNS payout batch sent: txid=(\w+), miners=(\d+), totalLep=(\d+)")
        # The pool pays what has matured when its scheduler runs, so the payout can come in several batches.
        self.wait_until(lambda: pattern.search(logfile.read_text()) is not None, timeout=240, check_interval=2)
        # A batch pays every miner with a share in the window of the blocks that matured so far: one more
        # scheduler run (PAYOUT_INTERVAL_MINUTES=1) after the last block matured pays the rest.
        time.sleep(70)
        db = sqlite3.connect(str(workdir / "DB" / "public-pool.sqlite"))
        table = db.execute("select name from sqlite_master where name like '%payout%ledger%'").fetchone()[0]
        # Mine every batch the pool has sent until the ledger shows all of them as confirmed.
        t_ledger = time.time()
        deadline = t_ledger + 1500
        while True:
            batches = pattern.findall(logfile.read_text())
            txids = [m[0] for m in batches]
            mempool = node.getrawmempool()
            pending = [t for t in txids if t in mempool]
            if pending:
                self.generateblock(node, output=burner, transactions=pending, sync_fun=self.no_op)
            open_rows = db.execute(f"select count(*) from \"{table}\" where status != 'CONFIRMED'").fetchone()[0]
            if not pending and open_rows == 0:
                break
            assert time.time() < deadline, f"payout ledger not confirmed: {open_rows} rows open"
            time.sleep(3)
        self.log_bench("payout ledger confirmed", f"{time.time() - t_ledger:.0f} s after the first batch was found")
        paid_miners, total_lep = sum(int(m[1]) for m in batches), sum(int(m[2]) for m in batches)
        self.log_bench("payout", f"{paid_miners} miner payments, {total_lep} lep, {len(txids)} transaction(s)")
        raws = [pool_wallet.gettransaction(t, True, True)["decoded"] for t in txids]
        for raw in raws:
            self.log_bench("payout transaction", f"{raw['weight']} WU, {len(raw['vin'])} inputs, {len(raw['vout'])} outputs")
            assert raw["weight"] <= 400_000, "payout is not standard"

        rows = db.execute(f"select minerAddress, sum(amountSats) from \"{table}\" group by minerAddress").fetchall()
        ledger = {a: int(s) for a, s in rows}
        on_chain = {}
        for raw in raws:
            for o in raw["vout"]:
                addr = o["scriptPubKey"].get("address")
                if addr in ledger:
                    on_chain[addr] = on_chain.get(addr, 0) + int(round(o["value"] * COIN))
        assert_equal(len(ledger), nb)
        assert_equal(on_chain, ledger)
        assert_equal(sum(ledger.values()), total_lep)
        received = sum(int(round(miners_wallet.getreceivedbyaddress(a) * COIN)) for a in miner_addresses)
        assert_equal(received, total_lep)
        self.log_bench("ledger, transaction and miner wallet agree", f"{len(ledger)} miners, {total_lep} lep, all CONFIRMED")
        self.log_bench("pool peak memory over the whole run", f"{self.peak_rss_mb(pool.pid):.0f} MB")
        self.stop_proc(pool)

    # --- photonpool: the money of the three modes -----------------------------------------

    def submit_kind(self, sim, k, kind):
        with sim.lock:
            seen = len(sim.events)
        sim.command(cmd="submit", client=k, kind=kind)

        def got():
            with sim.lock:
                return any(e["ev"] == "submit" and e["client"] == k for e in sim.events[seen:])
        self.wait_until(got, timeout=60, check_interval=0.02)
        with sim.lock:
            return [e for e in sim.events[seen:] if e["ev"] == "submit" and e["client"] == k][0]

    def find_block(self, sim, k):
        """Client k submits shares that are blocks until the node has one more block; returns the milliseconds."""
        node = self.nodes[0]
        height = node.getblockcount()
        for _ in range(40):
            t0 = time.time()
            res = self.submit_kind(sim, k, "block")
            if not res["ok"]:
                time.sleep(0.2)
                continue
            try:
                self.wait_until(lambda: node.getblockcount() > height, timeout=5, check_interval=0.01)
            except AssertionError:
                continue
            ms = (time.time() - t0) * 1000
            tip = node.getbestblockhash()
            self.wait_until(lambda: sim.clients_on(swap_words(tip)) == len(sim.first), timeout=120, check_interval=0.1)
            return ms
        raise AssertionError(f"client {k} found no block")

    def align_era(self, burner, offset=5):
        """The subsidy halves every 150 blocks on regtest: start a phase early in an era so that it keeps one subsidy."""
        node = self.nodes[0]
        while node.getblockcount() % 150 != offset:
            self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)
        return 5 * COIN >> (node.getblockcount() // 150)

    def ledger(self, workdir):
        return sqlite3.connect(str(workdir / "photond.db"), timeout=30)

    def wait_payout(self, db, accounts, burner, pool_wallet, expected=None):
        """Waits for the payout of all accounts, mines it and returns {account: leptons} that the transaction paid."""
        node = self.nodes[0]
        q = ",".join("?" * len(accounts))
        self.wait_until(lambda: db.execute(f"select count(distinct account) from payout_items where account in ({q})", accounts).fetchone()[0] == len(accounts), timeout=240, check_interval=2)
        if expected is not None:
            # an account can be paid in more than one transaction: wait until all of them are booked
            def booked():
                items = dict(db.execute(f"select account, sum(amount) from payout_items where account in ({q}) group by account", accounts).fetchall())
                return all(items.get(a) == v for a, v in expected.items())
            self.wait_until(booked, timeout=120, check_interval=1)
        txids = [r[0] for r in db.execute(f"select distinct p.txid from payouts p join payout_items i on i.payout_id = p.id where p.status = 'broadcast' and p.txid is not null and i.account in ({q})", accounts)]
        mempool = node.getrawmempool()
        self.generateblock(node, output=burner, transactions=[t for t in txids if t in mempool], sync_fun=self.no_op)
        paid = {}
        for txid in txids:
            # a block found by a miner meanwhile may already hold the payout: read it from the pool wallet
            raw = pool_wallet.gettransaction(txid, True, True)["decoded"]
            assert raw["weight"] <= 400_000, "payout is not standard"
            self.log_bench("payout transaction", f"{raw['weight']} WU, {len(raw['vin'])} inputs, {len(raw['vout'])} outputs")
            for o in raw["vout"]:
                a = o["scriptPubKey"].get("address")
                if a in accounts:
                    paid[a] = paid.get(a, 0) + int(round(o["value"] * COIN))
        return paid

    @staticmethod
    def window_split(db, window, distributable):
        """The PPLNS split of photonpool (ledger::window_split), calculated again: newest minutes first, the minute that crosses the window is taken in part."""
        taken, acc_total, current, group = {}, 0.0, None, []

        def flush():
            nonlocal acc_total, group
            t = sum(d for _, d in group)
            if t <= 0.0:
                group = []
                return False
            room = window - acc_total
            frac = 1.0 if t <= room else max(room / t, 0.0)
            for a, d in group:
                taken[a] = taken.get(a, 0.0) + d * frac
            acc_total += t * frac
            group = []
            return acc_total >= window
        done = False
        for m, a, d in db.execute("select minute, account, diff from share_buckets where mode = 1 order by minute desc"):
            if current is not None and current != m and flush():
                done = True
                break
            current = m
            group.append((a, d))
        if not done:
            flush()
        total = sum(taken.values())
        if total <= 0.0:
            return {}
        out = {a: int(distributable * d / total) for a, d in taken.items()}
        return {a: v for a, v in out.items() if v > 0}

    def photon_money(self, pool_wallet, miners_wallet, miner_addresses, burner):
        node = self.nodes[0]
        k = max(3, len(miner_addresses) // 3)
        groups = {"solo": miner_addresses[:k], "pplns": miner_addresses[k:2 * k], "pps": miner_addresses[2 * k:3 * k]}
        shares_each = int(os.environ.get("SHARES_EACH", "2"))
        pool_addresses = [pool_wallet.getnewaddress() for _ in range(4)]
        # Session difficulty below the network difficulty: every share is valid, only some are blocks.
        pool, workdir = self.start_photon("photon_money", pool_addresses, "1e-12", "1e-13")
        net_diff = float(node.getdifficulty())
        self.log_bench("network difficulty on regtest", f"{net_diff:.3e}")
        db = self.ledger(workdir)

        # Solo: every miner finds a block; the coinbase pays the miner, no fee, no pool wallet.
        self.log.info("photonpool solo")
        subsidy = self.align_era(burner)
        sim = Sim(self, self.photon_ports["solo"], groups["solo"], workdir)
        self.wait_until(lambda: len(sim.first) == len(groups["solo"]), timeout=300, check_interval=0.5)
        times = []
        for i, addr in enumerate(groups["solo"]):
            times.append(self.find_block(sim, i))
            block = node.getblock(node.getbestblockhash(), 2)
            cb = block["tx"][0]
            payees = [o for o in cb["vout"] if o["scriptPubKey"].get("address")]
            assert_equal([o["scriptPubKey"]["address"] for o in payees], [addr])
            assert int(round(payees[0]["value"] * COIN)) >= 5 * COIN >> (node.getblockcount() // 150), "the miner is paid less than the subsidy"
        sim.stop()
        times.sort()
        self.log_bench("[photonpool solo] blocks found", f"{len(times)}; submit to block in the node: median {times[len(times) // 2]:.0f} ms, max {times[-1]:.0f} ms; each coinbase pays the miner directly (subsidy {subsidy} lep, no fee output)")
        solo_rows = db.execute("select count(*), count(distinct account) from blocks where mode = 0").fetchone()
        assert_equal(solo_rows, (len(groups["solo"]), len(groups["solo"])))

        # PPS: shares are paid at once from the pool wallet. On regtest the pool never sets the share
        # difficulty below 1e-9, above the network difficulty, so every valid share is also a block.
        self.log.info("photonpool pps")
        subsidy = self.align_era(burner)
        sim = Sim(self, self.photon_ports["pps"], groups["pps"], workdir)
        self.wait_until(lambda: len(sim.first) == len(groups["pps"]), timeout=300, check_interval=0.5)
        # The subsidy halves every 150 blocks and every valid share here is a block, so a run of more than
        # 150 shares crosses a halving: the subsidy of every share's block is noted.
        pps_subsidy = {}
        for rnd in range(shares_each):
            for i in range(len(groups["pps"])):
                self.find_block(sim, i)
                pps_subsidy.setdefault(groups["pps"][i], []).append(5 * COIN >> (node.getblockcount() // 150))
        sim.stop()
        shares = len(groups["pps"]) * shares_each
        self.log_bench("[photonpool pps] shares", f"{shares} valid shares from {len(groups['pps'])} miners (each was also a block, which goes to the pool treasury)")
        def pps_range(a):
            """(lowest, highest) credit of the account. The ledger keeps one bucket per minute with the sum of the
            difficulty of its shares: with one share in a bucket the credit is exact, with several the split
            is unknown and the credit lies between the lowest and the highest value of a share's block."""
            subs = list(pps_subsidy[a])
            lo = hi = 0.0
            for bd, bc in db.execute("select diff, cnt from share_buckets where mode = 2 and account = ? order by minute", (a,)):
                group, subs = subs[:bc], subs[bc:]
                values = [sub * 0.98 / net_diff for sub in group]
                caps = sum(sub * 0.98 for sub in group)
                lo += min(bd * min(values), caps)
                hi += min(bd * max(values), caps)
            assert_equal(len(subs), 0)
            return lo, hi

        def pps_expected(a, d, c):
            lo, hi = pps_range(a)
            return lo if lo == hi else (lo + hi) / 2

        def pps_ok(a, have):
            lo, hi = pps_range(a)
            return lo - (0.0001 * lo + 5) <= have <= hi + (0.0001 * hi + 5)

        def pps_balances():
            return {a: c + p for a, c, p in db.execute("select account, confirmed, paid from balance where account in (%s)" % ",".join("?" * len(groups["pps"])), groups["pps"])}
        self.wait_until(lambda: len(pps_balances()) == len(groups["pps"]), timeout=60, check_interval=1)
        rows = {a: (d, c) for a, d, c in db.execute("select account, sum(diff), sum(cnt) from share_buckets where mode = 2 group by account")}
        assert_equal(sum(c for _, c in rows.values()), shares)
        # the pool books the credits a little after it counted the shares
        def pps_booked():
            have = pps_balances()
            return all(pps_ok(a, have[a]) for a in rows)
        try:
            self.wait_until(pps_booked, timeout=120, check_interval=1)
        except AssertionError:
            pass
        worst = 0
        for a, (d, c) in rows.items():
            expected = pps_expected(a, d, c)
            have = pps_balances()[a]
            if pps_range(a)[0] == pps_range(a)[1]:
                worst = max(worst, abs(have - expected) / max(expected, 1))
            assert pps_ok(a, have), f"{a}: PPS balance {have}, expected {pps_range(a)}"
        per_share = sum(pps_expected(a, d, c) for a, (d, c) in rows.items()) / shares
        self.log_bench("[photonpool pps] credit per share", f"{per_share:.0f} lep (share difficulty / network difficulty x subsidy x 0.98, at most a whole block); the {len(rows)} balances agree with the formula, largest deviation {worst:.2e}")
        paid = self.wait_payout(db, groups["pps"], burner, pool_wallet)
        for a in groups["pps"]:
            assert_equal(int(round(miners_wallet.getreceivedbyaddress(a) * COIN)), paid[a])
            assert_equal(db.execute("select paid from balance where account = ?", (a,)).fetchone()[0], paid[a])
        self.log_bench("[photonpool pps] payout", f"{len(paid)} miners, {sum(paid.values())} lep in one transaction; transaction, ledger and wallets agree")

        # PPLNS: every block is split over the shares in the window; credits are paid after maturity.
        self.log.info("photonpool pplns")
        self.align_era(burner)
        sim = Sim(self, self.photon_ports["pplns"], groups["pplns"], workdir)
        self.wait_until(lambda: len(sim.first) == len(groups["pplns"]), timeout=300, check_interval=0.5)
        expected_total = {}
        blocks = 0
        max_dev = 0
        for rnd in range(shares_each):
            for i in range(len(groups["pplns"])):
                ms = self.find_block(sim, i)
                block_hash = node.getbestblockhash()
                block = node.getblock(block_hash, 2)
                reward = int(round(sum(o["value"] for o in block["tx"][0]["vout"]) * COIN))
                self.wait_until(lambda: db.execute("select count(*) from blocks where hash = ? and mode = 1", (block_hash,)).fetchone()[0] == 1, timeout=60, check_interval=0.2)
                assert_equal(db.execute("select reward from blocks where hash = ?", (block_hash,)).fetchone()[0], reward)
                credits = {a: v for a, v in db.execute("select account, amount from credits where block_hash = ?", (block_hash,))}
                expected = self.window_split(db, 2 * net_diff, int(reward * 0.99))
                # The pool sums floating point numbers in the order of a hash map, so the last digit can differ by 1 lepton.
                assert_equal(sorted(credits), sorted(expected))
                for a, v in credits.items():
                    assert abs(v - expected[a]) <= 1, f"{a}: credit {v}, calculated {expected[a]}"
                    max_dev = max(max_dev, abs(v - expected[a]))
                for a, v in credits.items():
                    expected_total[a] = expected_total.get(a, 0) + v
                blocks += 1
                if blocks == 1:
                    self.log_bench("[photonpool pplns] first block", f"{len(block['tx']) - 1} transactions, reward {reward} lep, node has it {ms:.0f} ms after the share")
        sim.stop()
        self.log_bench("[photonpool pplns] blocks", f"{blocks} blocks by {len(groups['pplns'])} miners; for every block the credits equal the window split of the shares, calculated again independently (largest deviation {max_dev} lep, from the order of floating point sums)")
        for _ in range(101):
            self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)
        paid = self.wait_payout(db, list(expected_total), burner, pool_wallet, expected=expected_total)
        for a, v in expected_total.items():
            assert_equal(paid[a], v)
            assert_equal(int(round(miners_wallet.getreceivedbyaddress(a) * COIN)), v)
        self.log_bench("[photonpool pplns] payout", f"{len(paid)} miners, {sum(paid.values())} lep after maturity; transaction, ledger and wallets agree")
        self.log_bench("photonpool peak memory over the money run", f"{self.peak_rss_mb(pool.pid):.0f} MB")
        self.stop_proc(pool)

    def solo_blocks(self, sim, addresses, label):
        """Every miner finds a block; each coinbase must pay exactly that miner."""
        node = self.nodes[0]
        times = []
        for i, addr in enumerate(addresses):
            times.append(self.find_block(sim, i))
            cb = node.getblock(node.getbestblockhash(), 2)["tx"][0]
            payees = [o for o in cb["vout"] if o["scriptPubKey"].get("address")]
            assert_equal([o["scriptPubKey"]["address"] for o in payees], [addr])
            assert int(round(payees[0]["value"] * COIN)) >= 5 * COIN >> (node.getblockcount() // 150), "the miner is paid less than the subsidy"
        times.sort()
        self.log_bench(f"[{label}] blocks found", f"{len(times)}; submit to block in the node: median {times[len(times) // 2]:.0f} ms, max {times[-1]:.0f} ms; each coinbase pays the miner directly (one payout output)")

    def run_pool_solo(self, miner_addresses, burner):
        node = self.nodes[0]
        while node.getblockcount() < 125:
            self.generateblock(node, output=burner, transactions=[], sync_fun=self.no_op)
        pool_address = burner
        variants = (("one getblocktemplate per miner", {"BATCH_WINDOW_MS": "0"}), ("one getattestationbatch call", {"BATCH_WINDOW_MS": "20"}))
        for label, env in variants:
            if os.environ.get("SKIP_NOSHARE") and env["BATCH_WINDOW_MS"] == "0":
                continue
            tag = f"pool solo, {label}"
            env = dict(env, HOBBY_MINER_DIFFICULTY="1000000")
            self.job_rounds(tag, lambda env=env: self.start_pool(f"pool_{env['BATCH_WINDOW_MS']}", 1000, pool_address, env),
                            self.stratum_port, miner_addresses, burner)
        self.log.info("pool solo: the money")
        pool, workdir = self.start_pool("pool_money", 1000, pool_address, {"BATCH_WINDOW_MS": "20", "HOBBY_MINER_DIFFICULTY": "0.000000000001"})
        sim = Sim(self, self.stratum_port, miner_addresses, workdir)
        self.wait_until(lambda: len(sim.first) == len(miner_addresses), timeout=300, check_interval=0.5)
        self.solo_blocks(sim, miner_addresses, "pool solo")
        sim.stop()
        self.log_bench("pool solo peak memory over the money run", f"{self.peak_rss_mb(pool.pid):.0f} MB")
        self.stop_proc(pool)

    def run_photon(self, pool_wallet, miners_wallet, miner_addresses, burner):
        pool_addresses = [pool_wallet.getnewaddress() for _ in range(4)]
        # PPS needs a funded pool wallet (reserve_min): four block rewards go to the pool wallet and mature.
        # The chain must also be beyond the attestation fix height (110 on regtest).
        for _ in range(4):
            self.generateblock(self.nodes[0], output=pool_addresses[0], transactions=[], sync_fun=self.no_op)
        for _ in range(101):
            self.generateblock(self.nodes[0], output=burner, transactions=[], sync_fun=self.no_op)
        while self.nodes[0].getblockcount() < 215:
            self.generateblock(self.nodes[0], output=burner, transactions=[], sync_fun=self.no_op)
        self.log_bench("pool wallet before the run", f"{pool_wallet.getbalance()} ELEK spendable")
        pool, workdir = self.start_photon("photon_jobs", pool_addresses, 1000000, 1000000)
        for mode in ("solo", "pplns", "pps"):
            self.log.info(f"photonpool, mode {mode}: jobs")
            self.job_rounds(f"photonpool {mode}", None, self.photon_ports[mode], miner_addresses, burner, stop_pool=False, pool=pool, workdir=workdir)
        self.stop_proc(pool)
        if not os.environ.get("SKIP_PAYOUT"):
            self.photon_money(pool_wallet, miners_wallet, miner_addresses, burner)

    def run_test(self):
        which = os.environ.get("POOL", "ppool")
        if which == "photonpool":
            photon = os.environ.get("PHOTON_DIR")
            if not photon or not (Path(os.environ.get("PHOTOND", str(Path(photon) / "target" / "release" / "photond")))).exists():
                raise SkipTest("PHOTON_DIR with a release build of elektron-net-photonpool is needed")
            self.photon_dir = Path(photon)
            self.ppool_dir = Path(os.environ["PPOOL_DIR"])  # the simulated miners
        elif which == "pool":
            solo = os.environ.get("POOL_DIR")
            if not solo or not (Path(solo) / "dist" / "main.js").exists():
                raise SkipTest("POOL_DIR with a built elektron-net-pool is needed")
            self.daemon_dir = Path(solo)
            self.ppool_dir = Path(os.environ["PPOOL_DIR"])  # the simulated miners
        else:
            ppool = os.environ.get("PPOOL_DIR")
            if not ppool or not (Path(ppool) / "dist" / "main.js").exists():
                raise SkipTest("PPOOL_DIR with a built elektron-net-ppool is needed")
            self.ppool_dir = Path(ppool)
            self.daemon_dir = self.ppool_dir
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
        if which == "pool":
            self.run_pool_solo(miner_addresses, burner)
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
