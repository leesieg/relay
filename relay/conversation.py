"""Read-only chat projection. IDs reference the original events and deliveries."""
import re
from collections import defaultdict

from .dsh import NO_ANSWER


def conversation(tickets, inbox, outbox, follows):
    tickets = {t["id"]: t for t in tickets}
    system_timers = {f["id"] for f in follows if f["kind"] in ("sweep", "dream", "digest")}
    ticks = {e["id"] for e in inbox if e["kind"]=="timer.fire" and e["follow"] in system_timers}
    sends = {o["id"] for o in outbox if o["exit"] == "send" and o["published"]}
    by_event, parts = defaultdict(list), defaultdict(list)
    for o in outbox:
        by_event[o["event"]].append(o)
        if o["exit"] == "digest" and o["published"] and o["digest"] in sends:
            parts[o["digest"]].append(o)

    turns, roots, active, attempts, first = {}, {}, {}, {}, {}
    timeline, consumed, destinations = [], set(), {}
    collected = set()

    def slot(root, tid):
        return turns[root]["slots"].setdefault(tid, {"ticket": tid, "history": []})

    for e in inbox:  # Durable event order, not wall-clock order.
        eid, kind, tid = e["id"], e["kind"], e["ticket"]
        deliveries = by_event[eid]
        o = deliveries[0] if deliveries else None
        published = o and (o["id"] in sends or o["published"] and o["digest"] in sends)
        root, status = None, None
        if kind == "user.message":
            turns[eid] = {"event": eid, "time": e["created"], "slots": {}}
            timeline.append(turns[eid])
            root = eid
            # A queued supplement's acknowledgement belongs to the child, even
            # after delegate() associates its user event with the team.
            if published and o["ticket"] and e["thread"] == f"T-{o['ticket']}":
                tid = o["ticket"]
            if tid:
                first.setdefault(tid, eid)
            if published:
                status = "answer"
                if tid and (e["thread"]=="chat" or e["thread"].startswith("reply:")) and tickets.get(tid, {}).get("agent") in ("local","freefall"):
                    active[tid] = eid
                    attempts[tid, 1] = eid
                    status = "queued"
        elif kind == "task.question":
            request = re.fullmatch(r"request:(\d+):(\d+)", e["dedup"])
            if request and int(request[2]) == tid:
                root = roots.get(int(request[1]))
            elif e["dedup"] == f"action:{tid}":
                root = first.get(tid)
            if root and published:
                active[tid] = root
                status = "review"
        elif kind == "user.answer":
            match = re.fullmatch(r"T-(\d+)", e["thread"])
            tid = int(match[1]) if match else tid
            root = active.get(tid)
            if root and published:
                status = "cancelled" if o["purpose"] == "answer" else "queued"
        elif kind == "task.progress":
            start = re.fullmatch(r"start:(\d+):(\d+)", e["dedup"])
            if start and int(start[1]) == tid:
                root = active.get(tid)
                if root:
                    attempts[tid, int(start[2])] = root
                    status = "working"
            elif e["dedup"] == f"promote:{tid}":
                root, status = active.get(tid), "working"
        elif kind in ("task.succeeded", "task.failed", "task.cancelled"):
            end = re.fullmatch(r"finish:(\d+):(\d+)", e["dedup"])
            if end and int(end[1]) == tid:
                root = attempts.get((tid, int(end[2])))
                # A paused worker can fail at claim time, before a start event exists.
                if not root and tid in active and slot(active[tid], tid).get("status") == "queued":
                    root = active[tid]
            elif tickets.get(tid, {}).get("agent") == "team" and e["dedup"].startswith(f"collect:{tid}:"):
                # Old aggregates also recorded the triggering event as their
                # last number. Leave ambiguous legacy reports as dated notices.
                ref = re.fullmatch(r"collect:\d+:(?:from|\d+):(\d+)", e["dedup"])
                if tid not in collected and ":from:" not in e["dedup"]:
                    root = first.get(tid)
                elif ref:
                    candidate = roots.get(int(ref[1]))
                    if candidate and not turns[candidate]["slots"].get(tid,{}).get("status"):
                        root = candidate
                collected.add(tid)
            if root:
                status = {"task.failed":"failed","task.cancelled":"cancelled"}.get(kind,"answer") if published else "unpublished"
                if published and tickets[tid]["agent"] == "dsh" and o["body"] == NO_ANSWER and kind == "task.succeeded":
                    status = "no_answer"
        if root:
            roots[eid] = root
            if status:
                s = slot(root, tid)
                s.update(status=status, event=eid, delivery=o["id"] if published else None)
                if published:
                    destinations[o["id"]] = root
            if tid and root in turns:
                slot(root, tid)["history"].append(eid)
            if o and (status or kind == "user.answer"):
                consumed.add(o["id"])

    for root, turn in turns.items():
        replies = []
        for tid, s in turn.pop("slots").items():
            status = s.get("status")
            if not status:
                continue
            if status == "review":
                t = tickets[tid]
                if active.get(tid) == root and t["stage"] in ("approval", "blocked"):
                    s["status"] = t["stage"]
                else:
                    s.update(status="superseded", delivery=None)
            replies.append(s)
        # Successful child reports are silent; only the published team aggregate speaks.
        team_ids = {s["ticket"] for s in replies if s["status"] in ("answer","unpublished")
                    and tickets.get(s["ticket"], {}).get("agent") == "team"}
        turn["replies"] = [s for s in replies if not (s["status"] == "unpublished" and tickets[s["ticket"]]["parent"] in team_ids)]

    for o in outbox:
        if o["id"] in sends and o["id"] not in consumed and not (o["event"] in ticks and o["purpose"] == "alert"):
            notice = {"notice": o["id"], "event": o["event"], "time": o["published"]}
            if parts[o["id"]]:
                notice["parts"] = [{"delivery": p["id"], "turn": destinations.get(p["id"])} for p in parts[o["id"]]
                                   if not (p["event"] in ticks and p["purpose"] == "alert")]
                if not notice["parts"]:
                    continue
            timeline.append(notice)
    return sorted(timeline, key=lambda row: (row["time"], row["event"], row.get("notice", 0)))
