from idsc.streams.windows import Conn, WindowEngine


def test_two_second_and_host_windows():
    w = WindowEngine()
    w.add(Conn(0.0, "h1", "http", "SF", 1000, "a"))
    w.add(Conn(0.5, "h1", "http", "S0", 1001, "b"))
    w.add(Conn(1.0, "h2", "http", "REJ", 1002))
    f = w.add(Conn(1.5, "h1", "smtp", "S0", 1000))
    assert f["count"] == 3  # three to h1 in the last 2 s, including this one
    assert f["srv_count"] == 1
    assert f["serror_rate"] == 0.67
    assert f["same_srv_rate"] == 0.33 and f["diff_srv_rate"] == 0.67
    assert f["dst_host_count"] == 3
    assert f["dst_host_same_src_port_rate"] == 0.67
    g = w.add(Conn(3.4, "h1", "http", "SF", 1003, "a"))
    assert g["count"] == 2  # connections at 0.0 and 0.5 have left the 2-second window
    assert g["srv_count"] == 1 and g["srv_rerror_rate"] == 0.0
    # Host-service figures use the http connections in h1's host window: sources a, b, a.
    assert g["dst_host_srv_count"] == 3
    assert g["dst_host_srv_diff_host_rate"] == 0.33
    assert g["dst_host_srv_serror_rate"] == 0.33 and g["dst_host_srv_rerror_rate"] == 0.0


def test_peek_does_not_remember():
    w = WindowEngine()
    w.add(Conn(0.0, "h", "http", "SF", 1, "a"))
    ghost = w.peek(
        Conn(0.5, "h", "http", "S0", 2, "b"), extra=[Conn(0.4, "h", "http", "S0", 3, "b")]
    )
    assert ghost["count"] == 3 and ghost["serror_rate"] == 0.67
    assert w.add(Conn(1.0, "h", "http", "SF", 4, "a"))["count"] == 2


def test_host_window_caps_at_255():
    w = WindowEngine()
    for i in range(300):
        f = w.add(Conn(i * 10.0, "h", "http", "SF", i))
    assert f["dst_host_count"] == 255 and f["count"] == 1
