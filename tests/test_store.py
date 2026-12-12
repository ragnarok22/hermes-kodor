from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from kodor_bridge.store import Store


def test_single_use_and_rotation(tmp_path):
    store = Store(tmp_path)
    device = str(uuid4())
    code = store.issue("Display", device)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: store.pair(code, device), range(4)))
    assert len([x for x in results if x]) == 1
    old = next(x for x in results if x)
    assert store.complete(old)
    new = store.pair(store.issue("Display", device), device)
    assert store.authenticate(old, active_only=True)
    assert not store.authenticate(new, active_only=True)
    assert store.complete(new)
    assert not store.authenticate(old)
    assert store.authenticate(new, active_only=True)
    store.revoke(device)
    assert not store.authenticate(new)


def test_expiry_and_binding(tmp_path):
    now = [100.0]
    store = Store(tmp_path, clock=lambda: now[0])
    device = str(uuid4())
    code = store.issue("Display", device)
    assert not store.pair(code, str(uuid4()))
    now[0] += 601
    assert not store.pair(code, device)


def test_notifications_are_scoped(tmp_path):
    store = Store(tmp_path)
    a, b = str(uuid4()), str(uuid4())
    ta, tb = (store.pair(store.issue(d), d) for d in (a, b))
    assert store.complete(ta) and store.complete(tb)
    delivery = store.notify(a, "Reminder")
    assert store.notifications(tb, ack=delivery) == []
    assert store.notifications(ta)[0]["id"] == delivery
    assert store.notifications(ta)[0]["speak"] is False
    assert store.notifications(ta, ack=delivery) == []
