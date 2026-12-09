# Three-station HF relay bench

The HF relay workflow builds a pinned version of the experimental hm-net station on ARM64. Three independent identities run the native mailbox, web API and packet protocol. Each connects to a separate KISS port. The middle station is the only one that hears both endpoints.

The test discovers adjacent stations, cuts the last hop, queues mail from the first station and waits for the relay to accept custody. It kills the relay process and restarts it using the same database. It requires a verified destination receipt, exactly one inbox item with the original text, and frame traffic in each direction on both hops. All processes run inside a loopback-only network namespace. The accelerated KISS timing measures protocol behavior. It does not measure RF airtime, sensitivity or range.

Run **Actions → HF relay bench** to repeat it. The test creates temporary keys and mailboxes and never uses the operating station. [hm-net](https://github.com/mashu/hm)
