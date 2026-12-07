def read_cpu_times():
    with open("/proc/stat", encoding="ascii") as stream:
        label, *fields = stream.readline().split()
    if label != "cpu" or len(fields) < 8:
        raise ValueError("Missing aggregate CPU counters")

    # Linux already includes guest time in the user and nice counters.
    times = tuple(map(int, fields[:8]))
    return sum(times), times[3] + times[4]


class CpuUsage:
    def __init__(self):
        self.percent = None
        self._previous = None

    def sample(self):
        try:
            current = read_cpu_times()
        except (OSError, ValueError):
            current = None

        previous, self._previous = self._previous, current
        if current is None or previous is None:
            self.percent = None
            return

        total = current[0] - previous[0]
        idle = current[1] - previous[1]
        busy = min(max(total - idle, 0), total)
        self.percent = round(100 * busy / total, 1) if total > 0 else None
