import os
import sys

from services.common.db import Repo
from services.worker.run import Worker

worker = Worker(Repo(sys.argv[1]))


def stop(phase):
    if phase == sys.argv[2]:
        os._exit(87)


worker.checkpoint = stop
with worker.lock:
    worker.step()
