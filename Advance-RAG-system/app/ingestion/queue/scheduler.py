import asyncio

from collections import (
    OrderedDict,
    deque,
    defaultdict
)


class FairScheduler:

    def __init__(self, queue_config, scheduler_config):

        # Pending documents per user
        self.pending = OrderedDict()

        # Active documents per user
        self.active = defaultdict(int)

        # Global counters
        self.pending_count = 0
        self.active_total = 0

        # Configuration
        self.max_pending = queue_config["max_pending_tasks"]

        self.max_pending_per_user = (
            queue_config["max_pending_per_user"]
        )

        self.max_per_user = (
            scheduler_config["max_active_per_user"]
        )

        self.min_target = (
            scheduler_config["min_target_per_user"]
        )

        if not (
            0 < self.min_target <= self.max_per_user
            and self.max_pending > 0
            and self.max_pending_per_user > 0
        ):
            raise ValueError("Invalid scheduling limits")


    # ========================================================
    # ADD TASK
    # ========================================================

    def add(self, task):

        user = task.user_id

        # Global backpressure
        if self.pending_count >= self.max_pending:

            raise asyncio.QueueFull(
                "Global ingestion queue is full"
            )

        # Per-user backpressure
        if len(self.pending.get(user, ())) >= self.max_pending_per_user:

            raise asyncio.QueueFull(
                "User ingestion queue is full"
            )

        self.pending.setdefault(
            user,
            deque()
        ).append(task)

        self.pending_count += 1


    # ========================================================
    # SELECT NEXT TASK
    # ========================================================

    def next_task(self):

        eligible = [
            user
            for user in self.pending
            if self.active.get(user, 0) < self.max_per_user
        ]

        if not eligible:
            return None

        # Prioritize users with fewer active documents.
        # OrderedDict provides round-robin tie-breaking.

        user = min(
            eligible,
            key=lambda u: (
                self.active.get(u, 0) >= self.min_target,
                self.active.get(u, 0)
            )
        )

        task = self.pending[user].popleft()

        if self.pending[user]:

            self.pending.move_to_end(user)

        else:

            del self.pending[user]

        self.pending_count -= 1

        # Reserve execution capacity before dispatch
        self.active[user] += 1
        self.active_total += 1

        return task


    # ========================================================
    # RELEASE EXECUTION SLOT
    # ========================================================

    def complete(self, user):

        self.active[user] -= 1
        self.active_total -= 1

        if self.active[user] == 0:

            del self.active[user]