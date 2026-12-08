"""Concurrent submit only. Reserve checkpoints on the scheduler thread first.
Each network worker owns its own HTTP session; shared registries are committed
on the scheduler thread. No automatic retries.
"""
from concurrent.futures import ThreadPoolExecutor
from . import muse_direct_connection as direct

class Batch:
    def __init__(self,capacity):
        if type(capacity) is not int or not 0<=capacity<=15:raise ValueError("Invalid parallel capacity")
        self.capacity=capacity
        self.items=[]
    def reserve(self,center,root,manifest,task,execute,finish):
        if len(self.items)>=self.capacity or any(x[3]==task for x in self.items):raise ValueError("Parallel slot already reserved")
        if not isinstance(center,direct.Direct):raise ValueError("Parallel mode requires direct Muse2API")
        # Separate session and transport per request. No shared registry writes.
        client=direct.Direct(center.client.fork())
        self.items.append((client,root,manifest,task,execute,finish))
    @staticmethod
    def send(item):
        center,root,manifest,task,execute,_=item
        try:return execute(center,root,manifest,task,action="submit",allow_generation=True),None
        except Exception as exc:return None,exc
        finally:
            try:center.client.session.close()
            except Exception:pass
    def run(self):
        if not self.items:return 0
        items=list(self.items);self.items.clear()
        with ThreadPoolExecutor(max_workers=len(items),thread_name_prefix="muse-submit") as pool:
            futures=[pool.submit(self.send,i) for i in items]
            for item,future in zip(items,futures):
                result,error=future.result()
                # Commit results in order, never mutate shared JSON from threads.
                item[-1](result,error)
        return len(items)
