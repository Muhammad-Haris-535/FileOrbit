"""Pure render-time motion for the FileOrbit orbit; durations are milliseconds."""
from math import cos, exp, sin, sqrt

PREVIEW_MS = 320
TOOLS_MS = 420
STAGGER_MS = 25
HOVER_MS = 160
CLICK_MS = 90
CLOSE_MS = 280
SUBMENU_MS = 220
FRAME_MS = 1000/60

def unit(p):
    return max(0., min(1., p))

def smooth(p):
    p=unit(p)
    return p*p*(3-2*p)

def ease(p):
    return 1-(1-unit(p))**3

def spring(p,damping=.72,cycles=9.1):
    """Normalised underdamped step response (zero velocity at the start)."""
    if p<=0:
        return 0.
    if p>=1:
        return 1.
    d=sqrt(1-damping*damping)
    def response(t):
        w=cycles*t
        return 1-exp(-damping*w)*(cos(d*w)+damping/d*sin(d*w))
    # Blend the tiny end residual away without adding an end velocity jump.
    return response(p)+(1-response(1))*smooth(p)

def tool_opening(age,index):
    t=(age-24-index*STAGGER_MS)/TOOLS_MS
    return spring(t,.73),smooth(t*3.4)

def lift(age):
    return spring(age/PREVIEW_MS,.79)

def hover_progress(age):
    return unit(spring(age/HOVER_MS,.81))

def pressed(age):
    t=unit(age/CLICK_MS)
    return smooth(t/.44) if t<.44 else 1-smooth((t-.44)/.56)

def submenu(age):
    t=unit(age/SUBMENU_MS)
    return 1-smooth(t*2),smooth(2*t-1),spring(2*t-1,.82)

def close_factor(elapsed):
    # Gentle launch from the current interpolated state, accelerated inward.
    return 1-smooth(elapsed/CLOSE_MS)

class HoverBank:
    """Retargetable, underdamped spring retaining velocity during fast mouse moves."""
    def __init__(self,n,now):
        self.values=[0.]*n
        self.speeds=[0.]*n
        self.goal=(0.,)*n
        self.last=now

    def move(self,goal,now,motion=True):
        self.read(now,motion)
        self.goal=tuple(goal)

    def read(self,now,motion=True):
        if not motion:
            self.values=list(self.goal)
            self.speeds=[0.]*len(self.goal)
            self.last=now
            return tuple(self.values),False
        dt=max(0.,now-self.last)
        self.last=now
        # Dominant step response settles by 160ms; physical speed survives retargeting.
        damping=.82
        w=8.8/HOVER_MS
        a=w*damping
        b=w*sqrt(1-damping*damping)
        d=exp(-a*dt)
        si,co=sin(b*dt),cos(b*dt)
        active=False
        for i,g in enumerate(self.goal):
            x=self.values[i]-g
            c=(self.speeds[i]+a*x)/b
            v=(x*co+c*si)
            y=d*v
            speed=d*(-a*v+b*(c*co-x*si))
            if abs(y)<.001 and abs(speed)<.00012:
                self.values[i],self.speeds[i]=g,0.
            else:
                self.values[i],self.speeds[i]=g+y,speed
                active=True
        return tuple(unit(v) for v in self.values),active
