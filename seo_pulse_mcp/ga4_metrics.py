"""GA4 counts for rows already filtered to the requested hosts."""


def organic_sessions(rows, source=None):
    return sum(row.get("sessions", 0) for row in rows
               if row.get("sessionDefaultChannelGroup") == "Organic Search"
               and (source is None or row.get("sessionSource") == source))


def ai_sessions(rows, sources):
    return sum(row.get("sessions", 0) for row in rows if row.get("sessionSource") in sources)


def key_events(rows):
    return sum(row.get("keyEvents", 0) for row in rows)
