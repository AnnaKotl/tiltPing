"""One outstanding page request per machine. SQLite never leaves the UI thread."""

from concurrent.futures import Future
from threading import Thread
from time import monotonic

from desktop import core, network


def background(fn, *args):
    result = Future()

    def work():
        try:
            result.set_result(fn(*args))
        except Exception:  # noqa: BLE001 -- isolate worker failures from the UI.
            # Do not pass server payloads, credentials or request paths to the UI.
            result.set_result(None)

    Thread(target=work, daemon=True).start()
    return result


class Runner:
    def __init__(self, db):
        self.db = db
        self.jobs = {}
        self.pages = {}
        self.pending = None
        self.start_after = 0
        self.manual = set()
        self.discard_pending = False

    def clear(self):
        self.jobs.clear()
        self.manual.clear()
        self.pages.clear()
        self.discard_pending = self.pending is not None

    def busy(self, token):
        return token in self.manual or token in self.jobs

    def tick(self, now):
        if not self.jobs:
            self.jobs = core.plan(self.db, now, self.manual)
            self.manual.intersection_update(self.jobs)
        alerts = {}
        if self.pending:
            key, future = self.pending
            if not future.done():
                return None
            if not self.discard_pending:
                self.pages[key] = future.result()
            self.discard_pending = False
            self.pending = None
        changed = False
        for token, requests in list(self.jobs.items()):
            row = core.current(self.db, token, token in self.manual)
            if not row:
                del self.jobs[token]
                self.manual.discard(token)
            elif all(key in self.pages for key in requests):
                batch = {key: self.pages[key] for key in requests}
                cards = (card for page in batch.values() for card in page or ())
                if core.needs_rates(row, cards) and not self.db.rates.ready(
                    self.db, now, background
                ):
                    return alerts if changed else None
                alerts[token[0]] = core.apply(self.db, token, batch, now, once=token in self.manual)
                self.manual.discard(token)
                del self.jobs[token]
                changed = True
        if not self.jobs:
            self.pages.clear()
        elif monotonic() >= self.start_after:
            key = next(k for pages in self.jobs.values() for k in pages if k not in self.pages)
            self.pending = (key, background(network.fetch, *key))
            self.start_after = monotonic() + 2
        return alerts if changed else None


class Delivery:
    def __init__(self):
        self.account = None
        self.queue = []
        self.pending = None
        self.after = 0

    def enqueue_chats(self, ident, messages):
        self.queue.extend((ident, message) for message in messages)

    def enqueue_web(self, ident, messages):
        self.queue.extend((ident, message, "web") for message in messages)

    def clear_chats(self, ident=None):
        self.queue = [
            msg
            for msg in self.queue
            if isinstance(msg, str) or (len(msg) == 3 if ident is None else msg[0] != ident)
        ]

    def tick(self):
        sent = None
        if self.pending and self.pending.done():
            sent = self.pending.result() is True
            self.pending = None
        if self.account and self.queue and not self.pending and monotonic() >= self.after:
            entry = self.queue.pop(0)
            self.pending = background(
                self.send, self.account, entry if isinstance(entry, str) else entry[1]
            )
            self.after = monotonic() + 2
        return sent

    @staticmethod
    def send(account, text):
        network.notify(account, text)
        return True
