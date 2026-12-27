#!/usr/bin/env python3
"""End-to-end tests of gqd over HTTP: python3 tests/e2e.py [name...]

Starts its own nodes on loopback in a temporary directory (GQ_TMP to choose
where). Needs bin/gqd."""
import base64, collections, concurrent.futures, hashlib, hmac, http.client, http.server, json, os, shutil, signal, subprocess, sys, tempfile, threading, time, traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GQD = os.path.join(ROOT, "bin", "gqd")
# Each process has its own ports, so tests run side by side; they are below the
# range Linux takes the ports of outgoing connections from.
BASE = 26000 + os.getpid() % 600 * 10
TOKEN, ADMIN, PUSHKEY = "client-test", "admin-test", "push-test"


class Node:
    def __init__(self, tmp, i, extra=(), base=BASE):
        self.i, self.http, self.rpc = i, base + i, base + 5 + i
        self.args = [GQD, "-id", f"n{i}", "-dir", f"{tmp}/n{i}", "-http", f"127.0.0.1:{self.http}", "-rpc", f"127.0.0.1:{self.rpc}",
                     "-workers", "2", "-loops", "2", *extra]
        self.log = open(f"{tmp}/n{i}.log", "ab")
        self.local = threading.local()

    def start(self):
        env = dict(os.environ, GQ_API_TOKEN=TOKEN, GQ_ADMIN_TOKEN=ADMIN, GQ_CLUSTER_TOKEN="c", GQ_PUSH_KEY=PUSHKEY)
        self.p = subprocess.Popen(self.args, stdout=self.log, stderr=self.log, env=env)
        return self

    def ready(self, limit=15):
        end = time.time() + limit
        while time.time() < end:
            try:
                if self.call("GET", "/readyz", raw=True)[0] == 200:
                    return self
            except OSError:
                pass
            if self.p.poll() is not None:
                raise AssertionError(f"n{self.i} exited {self.p.returncode}")
            time.sleep(0.05)
        raise AssertionError(f"n{self.i} not ready")

    def stop(self, sig=signal.SIGTERM):
        if self.p.poll() is None:
            self.p.send_signal(sig)
            self.p.wait(20)

    def call(self, method, path, body=None, token=ADMIN, raw=False):
        c = getattr(self.local, "c", None) or http.client.HTTPConnection("127.0.0.1", self.http, timeout=70)
        self.local.c = c
        try:
            c.request(method, path, json.dumps(body) if body is not None else None, {"Authorization": "Bearer " + token} if token else {})
            r = c.getresponse()
            data = r.read()
        except (OSError, http.client.HTTPException) as e:
            c.close()
            self.local.c = None
            raise OSError(str(e))
        return r.status, (data.decode() if raw else json.loads(data))

    def ok(self, method, path, body=None, token=ADMIN):
        s, r = self.call(method, path, body, token)
        assert s == 200, (method, path, s, str(r)[:300])
        return r

    def topic(self, t, **kw):
        self.ok("PUT", f"/v1/topics/{t}", kw)

    def sub(self, s, t, **kw):
        self.ok("PUT", f"/v1/subscriptions/{s}", dict(topic=t, **kw))

    def pub(self, t, *msgs):
        r = self.ok("POST", f"/v1/topics/{t}/publish", {"messages": list(msgs)}, TOKEN)
        return [x.get("id") if not x.get("error") else x for x in r["results"]]

    def pull(self, s, n=100, wait=0, **kw):
        return self.ok("POST", f"/v1/subscriptions/{s}/pull", dict(max=n, waitMs=wait, **kw), TOKEN)["messages"]

    def ack(self, s, ms, op="ack", **kw):
        return self.ok("POST", f"/v1/subscriptions/{s}/{op}", dict(ackIds=[m["ackId"] for m in ms], **kw), TOKEN)

    def drain(self, s, want, limit=10):
        out, end = [], time.time() + limit
        while len(out) < want and time.time() < end:
            ms = self.pull(s, 500, 300)
            if ms:
                out += ms
                self.ack(s, ms)
        return out


def text(m):
    return base64.b64decode(m["data"]).decode()


TESTS = []


def test(f):
    TESTS.append(f)
    return f


def single(tmp):
    return Node(tmp, 1, ["-shards", "8"]).start().ready()


@test
def basics(tmp):
    n = single(tmp)
    assert n.call("GET", "/v1/topics", token=None)[0] == 401
    assert n.call("GET", "/v1/topics", token="wrong")[0] == 401
    assert n.call("PUT", "/v1/topics/x", {}, token=TOKEN)[0] == 401, "a client may not configure"
    n.topic("orders")
    n.sub("a", "orders")
    n.sub("vip", "orders", filter='attributes.level = "vip"')
    ids = n.pub("orders", {"tenant": "s1", "text": "你好", "attributes": {"level": "vip"}}, {"tenant": "s2", "data": base64.b64encode(b"\0\1").decode()})
    assert len(set(ids)) == 2
    got = n.drain("a", 2)
    assert sorted(m["id"] for m in got) == sorted(ids)
    m = next(m for m in got if m["tenant"] == "s1")
    assert text(m) == "你好" and m["attributes"] == {"level": "vip"} and m["attempt"] == 1
    assert [m["tenant"] for m in n.drain("vip", 1)] == ["s1"]
    assert n.pull("a") == [] and n.pull("vip") == []
    for method, path, body, want in [
        ("POST", "/v1/topics/none/publish", {"messages": [{"text": "x"}]}, 404), ("POST", "/v1/topics/orders/publish", {"messages": []}, 400),
        ("PUT", "/v1/topics/..bad", {}, 400), ("PUT", "/v1/subscriptions/q", {"topic": "none"}, 404),
        ("PUT", "/v1/subscriptions/q", {"topic": "orders", "filter": "nonsense"}, 400), ("DELETE", "/v1/topics/orders", None, 409),
        ("PUT", "/v1/subscriptions/q", {"topic": "orders", "ackDeadlineMs": 1}, 400), ("GET", "/v1/nope", None, 404),
        ("POST", "/v1/topics/orders/publish", {"messages": [{"data": "%%%"}]}, 400)]:
        s, r = n.call(method, path, body)
        assert s == want and "error" in r, (path, body, s, r)
    # Long poll: answered as soon as something is published.
    t0 = time.time()
    threading.Timer(0.5, lambda: n.pub("orders", {"tenant": "late", "text": "x"})).start()
    ms = n.pull("a", 10, 10000)
    assert len(ms) == 1 and 0.4 < time.time() - t0 < 2, time.time() - t0
    n.ack("a", ms)
    big = os.urandom(3 << 20)
    n.pub("orders", {"tenant": "big", "data": base64.b64encode(big).decode()})
    assert base64.b64decode(n.drain("a", 1)[0]["data"]) == big
    n.stop()


@test
def retries(tmp):
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t", ackDeadlineMs=300, minBackoffMs=100, maxBackoffMs=200, maxAttempts=3)
    ids = n.pub("t", {"tenant": "a", "text": "poison"}, {"tenant": "b", "text": "fine"})
    seen = collections.Counter()
    end = time.time() + 8
    while time.time() < end and n.ok("GET", "/v1/subscriptions/s/backlog")["dead"] == 0:
        for m in n.pull("s", 10, 200):
            seen[text(m)] += 1
            if text(m) == "fine":
                n.ack("s", [m])
            elif m["attempt"] == 1:
                n.ack("s", [m], "nack", delayMs=0)  # the others run out of time
    assert seen == {"poison": 3, "fine": 1}, seen
    dead = n.ok("GET", "/v1/subscriptions/s/dead?tenant=a")
    assert [d["id"] for d in dead] == ids[:1] and dead[0]["attempts"] == 3 and base64.b64decode(dead[0]["data"]) == b"poison"
    assert n.ok("GET", "/v1/subscriptions/s/dead?tenant=b") == []
    assert n.ok("POST", "/v1/subscriptions/s/dead/redrive", {"tenant": "a"})["count"] == 1
    m, = n.pull("s", 10, 1000)
    assert m["attempt"] == 1
    # Extending keeps it; then it is ours to ack.
    assert n.ack("s", [m], "extend", deadlineMs=2000)["ok"] == 1
    time.sleep(0.8)
    assert n.pull("s") == []
    assert n.ack("s", [m])["ok"] == 1
    n.stop()


@test
def ordering_delay_priority(tmp):
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t", ordered=True, ackDeadlineMs=5000, minBackoffMs=50, maxBackoffMs=50)
    n.pub("t", *[{"tenant": "shop", "orderingKey": f"o{i % 5}", "text": f"{i % 5}/{i // 5}"} for i in range(50)])
    last, failed, got = collections.defaultdict(int), set(), 0
    end = time.time() + 10
    while got < 50 and time.time() < end:
        for m in n.pull("s", 10, 200):
            o, k = map(int, text(m).split("/"))
            assert k == last[o], (o, k, last[o])
            if k % 3 == 1 and (o, k) not in failed:
                failed.add((o, k))
                n.ack("s", [m], "nack")
                continue
            last[o] += 1
            got += 1
            n.ack("s", [m])
    assert got == 50 and len(failed) == 15
    n.pub("t", {"tenant": "x", "text": "later", "delayMs": 700}, {"tenant": "x", "text": "now"})
    t0 = time.time()
    assert [text(m) for m in n.drain("s", 1)] == ["now"]
    assert [text(m) for m in n.drain("s", 1)] == ["later"] and 0.6 < time.time() - t0 < 1.5
    n.pub("t", *[{"tenant": "p", "text": "low", "priority": "low"}] * 20, *[{"tenant": "p", "text": "high", "priority": "high"}] * 10)
    first = [text(m) for m in n.pull("s", 10)]
    assert first.count("high") == 10, first
    n.stop()


@test
def dedup_and_limits(tmp):
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t")
    a = n.pub("t", {"tenant": "a", "text": "1", "dedupId": "k"})
    r = n.ok("POST", "/v1/topics/t/publish", {"messages": [{"tenant": "a", "text": "1", "dedupId": "k"}]})
    assert r["results"][0]["id"] == a[0] and r["results"][0]["duplicate"]
    assert len(n.drain("s", 2, 1)) == 1
    n.ok("PUT", "/v1/tenants/a", {"maxBacklog": 5})
    rs = n.pub("t", *[{"tenant": "a", "text": str(i)} for i in range(8)], {"tenant": "b", "text": "x"})
    assert sum(isinstance(x, dict) for x in rs[:8]) == 3 and isinstance(rs[8], str)
    s, _ = n.call("POST", "/v1/topics/t/publish", {"messages": [{"tenant": "a", "text": "no"}]})
    assert s == 429
    n.ok("PUT", "/v1/tenants/a", {"paused": True})
    assert [m["tenant"] for m in n.drain("s", 6, 1)] == ["b"]
    assert n.ok("GET", "/v1/subscriptions/s/tenants/a") == {"tenant": "a", "backlog": 5, "inflight": 0, "held": True}
    n.ok("PUT", "/v1/tenants/a", {"deliverPerSec": 10})
    t0 = time.time()
    n.pub("t", *[{"tenant": "a", "text": "r"} for _ in range(20)])
    assert len(n.drain("s", 25)) == 25
    assert 1.2 < time.time() - t0 < 4, time.time() - t0
    n.ok("PUT", "/v1/tenants/a", {"publishPerSec": 5})
    rs = n.pub("t", *[{"tenant": "a", "text": "f"} for _ in range(20)])
    assert 4 <= sum(isinstance(x, str) for x in rs) <= 7
    n.stop()


@test
def seek_snapshot_retention(tmp):
    n = single(tmp)
    n.topic("t", retainAckedMs=3_600_000)
    n.sub("s", "t")
    n.pub("t", *[{"tenant": f"a{i}", "text": f"old{i}"} for i in range(10)])
    assert len(n.drain("s", 10)) == 10
    time.sleep(0.05)
    mid = int(time.time() * 1000)
    time.sleep(0.05)
    n.pub("t", *[{"tenant": f"a{i}", "text": f"new{i}"} for i in range(5)])
    n.ok("PUT", "/v1/snapshots/snap", {"subscription": "s"})
    assert len(n.drain("s", 5)) == 5
    assert n.ok("POST", "/v1/subscriptions/s/seek", {"timeMs": mid})["count"] == 5
    assert sorted(text(m) for m in n.drain("s", 5)) == [f"new{i}" for i in range(5)]
    n.topic("t", retainAckedMs=0)
    n.pub("t", {"tenant": "z", "text": "after"})
    assert len(n.drain("s", 1)) == 1
    n.stop()
    n.start().ready()
    assert n.ok("POST", "/v1/subscriptions/s/seek", {"snapshot": "snap"})["count"] == 6
    assert len(n.drain("s", 6)) == 6
    n.ok("DELETE", "/v1/snapshots/snap")
    n.pub("t", *[{"tenant": "p", "text": "x"}] * 7, {"tenant": "q", "text": "y"})
    assert n.call("POST", "/v1/subscriptions/s/purge", {})[0] == 400
    assert n.ok("POST", "/v1/subscriptions/s/purge", {"tenant": "p"})["count"] == 7
    assert [m["tenant"] for m in n.drain("s", 2, 1)] == ["q"]
    n.stop()


@test
def exactly_once(tmp):
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t", exactlyOnce=True, ackDeadlineMs=300, minBackoffMs=0, maxBackoffMs=0)
    n.pub("t", {"text": "x"})
    old, = n.pull("s", 1, 500)
    time.sleep(0.5)
    new, = n.pull("s", 1, 1000)
    r = n.ack("s", [old])
    assert r["ok"] == 0 and "not current" in r["failures"][0]["error"]
    assert n.ack("s", [new])["ok"] == 1
    assert n.ack("s", [new])["ok"] == 1, "the same ack again, as after a lost answer"
    assert n.ack("s", [old])["ok"] == 0
    assert n.pull("s", 1, 500) == []
    n.stop()


@test
def stream(tmp):
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t")
    c = http.client.HTTPConnection("127.0.0.1", n.http, timeout=15)
    c.request("GET", "/v1/subscriptions/s/stream?maxOutstanding=10", headers={"Authorization": "Bearer " + TOKEN})
    r = c.getresponse()
    assert r.status == 200
    got = []

    def read():
        try:
            while line := r.readline():
                if line.strip():
                    got.append(json.loads(line))
        except Exception:
            pass
    threading.Thread(target=read, daemon=True).start()
    n.pub("t", *[{"tenant": f"a{i}", "text": str(i)} for i in range(50)])
    time.sleep(1)
    assert len(got) == 10, f"{len(got)} unsettled"
    done = 0
    end = time.time() + 10
    while done < 50 and time.time() < end:
        if len(got) > done:
            k = len(got)
            n.ack("s", got[done:k])
            done = k
        time.sleep(0.01)
    assert len({m["id"] for m in got}) == 50
    c.sock and c.close()
    n.stop()


class Hook(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        hook = self
        self.got, self.bad, self.lock, self.fail = collections.defaultdict(list), 0, threading.Lock(), {"broken"}

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                mac = hmac.new(PUSHKEY.encode(), self.headers["X-GQ-Time"].encode() + b"." + body, hashlib.sha256).hexdigest()
                t = self.headers["X-GQ-Tenant"]
                with hook.lock:
                    if self.headers["X-GQ-Signature"] != "sha256=" + mac:
                        hook.bad += 1
                    hook.got[t].append((self.path, body.decode(), self.headers.get("X-GQ-Attr-kind")))
                self.send_response(500 if t in hook.fail else 204)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass
        super().__init__(("127.0.0.1", 0), H)
        threading.Thread(target=self.serve_forever, daemon=True).start()


@test
def push(tmp):
    n, h = single(tmp), Hook()
    url = f"http://127.0.0.1:{h.server_port}"
    n.topic("t")
    n.ok("PUT", "/v1/tenants/own", {"pushEndpoint": url + "/own"})
    n.sub("s", "t", pushEndpoint=url + "/all", pushConcurrency=8, minBackoffMs=10, maxBackoffMs=20)
    n.pub("t", *[{"tenant": "broken", "text": str(i)} for i in range(100)],
          *[{"tenant": f"ok{i % 10}", "text": str(i), "attributes": {"kind": "k"}} for i in range(100)], {"tenant": "own", "text": "mine"})
    end = time.time() + 10
    while time.time() < end and sum(len(v) for k, v in h.got.items() if k != "broken") < 101:
        time.sleep(0.05)
    good = [x for k, v in h.got.items() if k.startswith("ok") for x in v]
    assert len(good) == 100 and all(x[0] == "/all" and x[2] == "k" for x in good), len(good)
    assert h.got["own"] == [("/own", "mine", None)] and h.bad == 0
    time.sleep(0.5)
    tries = len(h.got["broken"])
    assert 5 <= tries <= 20, f"the breaker let {tries} through"
    n.sub("s", "t", pushEndpoint="")
    n.stop()


@test
def split_tenant(tmp):
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t", ordered=True)
    n.ok("PUT", "/v1/tenants/huge", {"shards": 4})
    ids = n.pub("t", *[{"tenant": "huge", "text": str(i)} for i in range(400)])
    assert len({i.split("-")[0] for i in ids}) == 4
    ids = n.pub("t", *[{"tenant": "huge", "orderingKey": "o", "text": f"o{i}"} for i in range(20)])
    assert len({i.split("-")[0] for i in ids}) == 1
    b = n.ok("GET", "/v1/subscriptions/s/backlog")
    assert b["queued"] == 420
    got = [text(m) for m in n.drain("s", 420)]
    assert len(set(got)) == 420 and [x for x in got if x[0] == "o"] == [f"o{i}" for i in range(20)]
    n.stop()


@test
def crash(tmp):
    """kill -9 while publishing: everything confirmed is there afterwards."""
    n = single(tmp)
    n.topic("t")
    n.sub("s", "t")
    confirmed, stop = [], threading.Event()

    def work(w):
        i = 0
        while not stop.is_set():
            batch = [f"{w}/{i + k}" for k in range(20)]
            i += 20
            try:
                r = n.pub("t", *[{"tenant": f"t{hash(b) % 50}", "text": b} for b in batch])
                confirmed.extend(b for b, x in zip(batch, r) if isinstance(x, str))
            except (OSError, AssertionError):
                return
    ts = [threading.Thread(target=work, args=(w,)) for w in range(4)]
    [t.start() for t in ts]
    time.sleep(2)
    n.stop(signal.SIGKILL)
    stop.set()
    [t.join() for t in ts]
    n.start().ready()
    got = {text(m) for m in n.drain("s", len(confirmed) + 200, 5)}
    missing = set(confirmed) - got
    assert len(confirmed) > 500 and not missing, (len(confirmed), len(missing))
    n.stop()


@test
def crash_with_snapshots(tmp):
    """kill -9 again and again while small logs force snapshots all the time."""
    n = Node(tmp, 1, ["-shards", "6", "-wal-segment", "300000"]).start().ready()
    n.topic("t")
    n.sub("s", "t", ackDeadlineMs=60000)
    confirmed, acked, i = set(), set(), 0
    doubt = set()  # their ack was sent and its answer lost with the process: either outcome is right
    for life in range(5):
        killer = threading.Timer(1.5 + life * 0.13, lambda: n.p.kill())
        killer.start()
        try:
            while True:
                batch = [f"{i + k}" for k in range(50)]
                i += 50
                r = n.pub("t", *[{"tenant": f"t{int(b) % 40}", "text": b + " " * 900} for b in batch])
                confirmed.update(b for b, x in zip(batch, r) if isinstance(x, str))
                if i % 100 == 0:  # leave a backlog, with holes
                    ms = n.pull("s", 60)
                    keep = [m for m in ms if int(text(m)) % 7]
                    names = {text(m).strip() for m in keep}
                    doubt |= names
                    assert ms and (not keep or n.ack("s", keep)["ok"] == len(keep))
                    doubt -= names
                    acked |= names
        except OSError:
            pass
        n.p.wait()
        files = len(os.listdir(f"{tmp}/n1/wal-0")) + len(os.listdir(f"{tmp}/n1/wal-1"))
        assert files < 300, f"{files} log files pile up"
        n.start().ready()
    n.sub("s", "t", ackDeadlineMs=1000)
    got = [text(m).strip() for m in n.drain("s", len(confirmed - acked) + 60, 6)]
    gone = confirmed - acked - set(got)
    missing, back = gone - doubt, acked & set(got)
    print(f"    {len(confirmed)} confirmed, {len(acked)} acked, {len(doubt)} in doubt of which {len(gone & doubt)} were")
    assert len(confirmed) > 3000 and not missing and not back, (len(missing), len(back))
    snaps = [f for f in os.listdir(f"{tmp}/n1/groups/1")]
    assert "snap" in snaps
    n.stop()


@test
def one_shop_cannot_take_over(tmp):
    """Neither by calling everything urgent nor by filling the node up."""
    n = Node(tmp, 1, ["-shards", "8", "-max-messages", "20000"]).start().ready()
    n.topic("t")
    n.sub("s", "t", ackDeadlineMs=60000)
    big = {"tenant": "greedy", "priority": "high", "text": "x"}
    refused = 0
    for _ in range(30):
        code, r = n.call("POST", "/v1/topics/t/publish", {"messages": [big] * 1000}, TOKEN)
        assert code in (200, 429), code
        refused += sum(bool(x.get("error")) for x in r["results"])
    assert 20000 < refused < 28000, refused
    small = [{"tenant": f"shop-{k}", "text": "y"} for k in range(100) for _ in range(10)]
    ids = n.pub("t", *small)
    assert all(isinstance(x, str) for x in ids), next(x for x in ids if isinstance(x, dict))
    got = collections.Counter()
    for _ in range(11):
        ms = n.pull("s", 100)
        got.update(m["tenant"] == "greedy" for m in ms)
        n.ack("s", ms)
    assert got[False] >= 950, f"the others got {got[False]} of 1100 deliveries"
    n.stop()


@test
def lost_disk(tmp):
    """A node whose data is gone is told to join under a new name, and can."""
    peers = ",".join(f"n{i}=127.0.0.1:{BASE + 5 + i}" for i in (1, 2, 3))
    ns = [Node(tmp, i, ["-shards", "6", "-peers", peers, "-bootstrap"]).start() for i in (1, 2, 3)]
    [n.ready() for n in ns]
    ns[0].topic("t")
    ns[0].sub("s", "t")
    ids = ns[0].pub("t", *[{"tenant": f"shop-{k % 30}", "text": str(k)} for k in range(300)])
    assert all(isinstance(x, str) for x in ids)
    time.sleep(1)
    ns[2].stop(signal.SIGKILL)
    shutil.rmtree(f"{tmp}/n3")
    ns[2].start()
    assert ns[2].p.wait(20) == 1 and "new id" in open(ns[2].log.name).read()
    fresh = Node(tmp, 4, ["-join", f"127.0.0.1:{BASE + 6}"]).start().ready(30)
    fresh.ok("DELETE", "/v1/cluster/nodes/n3")
    end = time.time() + 30
    while True:
        mine = [s for s in fresh.ok("GET", "/v1/cluster")["local"] if s["settled"] and s["voters"] == 3 and s["leader"]]
        if len(mine) == 7:  # the meta group too
            break
        assert time.time() < end, f"{len(mine)} of 7 groups settled on the new node"
        time.sleep(0.2)
    ns[0].stop(signal.SIGKILL)  # what is left has to be enough
    assert len({text(m) for m in fresh.drain("s", 300, 20)}) == 300
    fresh.stop()
    ns[1].stop()


@test
def rolling_restart(tmp):
    """Restarting each node of three in turn: no request fails for good, no message is lost."""
    peers = ",".join(f"n{i}=127.0.0.1:{BASE + 5 + i}" for i in (1, 2, 3))
    ns = [Node(tmp, i, ["-shards", "12", "-peers", peers, "-bootstrap"]).start() for i in (1, 2, 3)]
    [n.ready() for n in ns]
    ns[0].topic("t")
    ns[1].sub("s", "t", ackDeadlineMs=2000)
    sent, got, stop, slow, errors = [], set(), threading.Event(), [], []

    def any_node(k, f):
        for a in range(60):
            n = ns[(k + a) % 3]
            try:
                return f(n)
            except (OSError, AssertionError) as e:
                errors.append(str(e)[:80])
                time.sleep(0.05)
        raise AssertionError("no node served")

    def produce(w):
        i = 0
        while not stop.is_set():
            batch = [f"{w}/{i + k}" for k in range(10)]
            i += 10
            t0 = time.time()
            r = any_node(w, lambda n: n.pub("t", *[{"tenant": f"s{b}", "text": b, "dedupId": b} for b in batch]))
            slow.append(time.time() - t0)
            sent.extend(b for b, x in zip(batch, r) if isinstance(x, str))
            time.sleep(0.01)

    def consume(w):
        while not done.is_set() or len(got) < len(sent):
            ms = any_node(w, lambda n: n.pull("s", 100, 200))
            if ms:
                any_node(w, lambda n: n.ack("s", ms))
                got.update(text(m) for m in ms)
            elif done.is_set() and time.time() > limit[0]:
                return
    limit, done = [0], threading.Event()  # done: all that will be sent is in sent
    ts = [threading.Thread(target=produce, args=(w,)) for w in range(3)] + [threading.Thread(target=consume, args=(w,)) for w in range(3)]
    [t.start() for t in ts]
    for n in ns:
        time.sleep(1.5)
        n.stop()
        time.sleep(1)
        n.start().ready()
    time.sleep(1.5)
    stop.set()
    [t.join() for t in ts[:3]]
    limit[0] = time.time() + 15
    done.set()
    [t.join() for t in ts[3:]]
    assert len(sent) > 300 and not set(sent) - got, (len(sent), len(set(sent) - got))
    slow.sort()
    print(f"    {len(sent)} messages, publish p99 {slow[int(len(slow) * .99)] * 1000:.0f} ms, max {slow[-1] * 1000:.0f} ms, {len(errors)} retried calls")
    c = ns[0].ok("GET", "/v1/cluster")
    assert all(x["alive"] for x in c["nodes"]) and sum(x["leads"] for x in c["nodes"]) == 12
    s, m = ns[0].call("GET", "/metrics", raw=True)
    assert s == 200 and "gq_published_total" in m and 'gq_subscription_queued{subscription="s"}' in m
    [n.stop() for n in ns]


def main():
    only = sys.argv[1:]
    bad = 0
    if len(only) != 1:
        # Each in a process of its own, a few at a time: they mostly wait.
        names = [f.__name__ for f in TESTS if not only or f.__name__ in only]
        run = lambda n: subprocess.run([sys.executable, __file__, n], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for p in pool.map(run, names):
                print(p.stdout, end="", flush=True)
                bad += p.returncode != 0
        sys.exit(1 if bad else 0)
    for f in TESTS:
        if only and f.__name__ not in only:
            continue
        tmp = tempfile.mkdtemp(prefix="gq-", dir=os.environ.get("GQ_TMP"))
        t0 = time.time()
        nodes = []
        start = Node.start

        def tracked(self):
            nodes.append(self)
            return start(self)
        Node.start = tracked
        try:
            f(tmp)
            print(f"ok    {f.__name__} ({time.time() - t0:.1f} s)", flush=True)
        except Exception:
            bad += 1
            print(f"FAIL  {f.__name__}\n{traceback.format_exc()}", flush=True)
            for n in {x.i: x for x in nodes}.values():
                print(f"--- n{n.i}\n" + open(n.log.name).read()[-1500:])
        finally:
            Node.start = start
            for n in nodes:
                n.stop(signal.SIGKILL)
            shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if bad else 0)


main()
