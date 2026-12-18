"""One warm, isolated, read-only worker for explicitly selected previews."""
from collections import deque
import multiprocessing as mp
from time import monotonic

_WAIT=45
_UNAVAILABLE='Could not start the offline preview worker.'
_STOPPED='The preview worker stopped or reached its time limit.'


def _preview_loop(port):
    try:
        from .jobs import run,safe_error
        port.send('ready')
        while True:
            args=port.recv()
            try:
                result=True,run('orbit_preview',args)
            except Exception as exc:
                result=False,safe_error(exc)
            port.send(result)
    except (EOFError,OSError):
        pass
    finally:
        port.close()


class PreviewLane:
    """Keep decoding away from Tk and never inspect unselected files."""
    def __init__(self,context=None,clock=monotonic):
        self.context=context or mp.get_context('spawn')
        self.clock=clock
        self.pending=deque()
        self.process=self.port=self.current=None
        self.retiring=[]
        self.ready=False
        self.warm_requested=True
        self.closed=False
        self.deadline=0

    @property
    def busy(self):
        return bool(self.pending or self.current or self.warm_requested or
                    (self.process and not self.ready))

    def submit(self,token,args,callback):
        self.pending.append((token,args,callback))

    def _start(self):
        proc=out=child=None
        try:
            out,child=self.context.Pipe()
            proc=self.context.Process(target=_preview_loop,args=(child,),daemon=True)
            proc.start()
        except (OSError,RuntimeError):
            if out:
                out.close()
            if proc:
                proc.close()
            return False
        finally:
            if child:
                child.close()
        self.process,self.port=proc,out
        self.ready=False
        self.deadline=self.clock()+_WAIT
        return True

    def _reap(self):
        alive=[]
        for proc in self.retiring:
            if proc.is_alive():
                alive.append(proc)
            else:
                proc.join(0)
                proc.close()
        self.retiring=alive

    def _retire(self):
        if self.port:
            self.port.close()
        if self.process:
            if self.process.is_alive():
                try:
                    self.process.terminate()
                except OSError:
                    pass
            self.retiring.append(self.process)
        self.process=self.port=None
        self.ready=False
        self._reap()

    def _fail(self,text):
        current,self.current=self.current,None
        self._retire()
        if current:
            current[2](False,text)
        elif self.pending:
            self.pending.popleft()[2](False,text)

    def tick(self):
        if self.closed:
            return
        self._reap()
        if self.process and (not self.process.is_alive() or
                             ((self.current or not self.ready) and self.clock()>=self.deadline)):
            self._fail(_STOPPED)
        if not self.process and not self.retiring and (self.warm_requested or self.pending):
            self.warm_requested=False
            if not self._start():
                if self.pending:
                    self.pending.popleft()[2](False,_UNAVAILABLE)
                return
        if not self.port or self.closed:
            return
        if not self.ready or self.current:
            try:
                if not self.port.poll():
                    return
                reply=self.port.recv()
            except (EOFError,OSError):
                self._fail(_STOPPED)
                return
            if not self.ready:
                if reply!='ready':
                    self._fail(_STOPPED)
                    return
                self.ready=True
            else:
                current,self.current=self.current,None
                current[2](*reply)
        if not self.closed and self.ready and not self.current and self.pending:
            self.current=self.pending.popleft()
            try:
                self.port.send(self.current[1])
            except (OSError,EOFError):
                self._fail(_STOPPED)
                return
            self.deadline=self.clock()+_WAIT

    def cancel(self,token):
        if self.current and self.current[0]==token:
            callback=self.current[2]
            self.current=None
            self._retire()
            self.warm_requested=True
            return callback
        found=next((entry for entry in self.pending if entry[0]==token),None)
        if found:
            self.pending.remove(found)
            return found[2]
        return None

    def close(self):
        self.closed=True
        self.warm_requested=False
        self.pending.clear()
        self.current=None
        self._retire()
