#pragma once
#include <algorithm>
#include <cmath>
#include <cstddef>
#include <vector>

namespace fileorbit::setup {
inline constexpr int ShellRadius=32;
inline constexpr int ShadowGutter=22;

inline unsigned opacity(double value) {
    return static_cast<unsigned>(std::clamp(value,0.,1.)*255.+.5);
}
inline double roundDistance(double x,double y,double w,double h,double radius) {
    const double dx=std::abs(x-w/2)-w/2+radius;
    const double dy=std::abs(y-h/2)-h/2+radius;
    const double a=std::max(0.,dx),b=std::max(0.,dy);
    return std::sqrt(a*a+b*b)+std::min(0.,std::max(dx,dy))-radius;
}
inline unsigned cornerAlpha(int x,int y,int w,int h,double radius) {
    return opacity(.5-roundDistance(x+.5,y+.5,w,h,radius));
}
inline unsigned premultiply(unsigned color,unsigned alpha) {
    return (color*alpha+127)/255;
}

// Rasterize the contour and soft shadow only when geometry changes. Pixels
// inside the opaque body do not need to be touched after GDI+ paints them.
struct Fringe {
    struct Pixel {std::size_t byte;unsigned char body,shadow;};
    std::vector<Pixel> pixels;
    void reset(int w,int h,int pad,double scale) {
        pixels.clear();
        const int pw=w-2*pad,ph=h-2*pad;
        const double radius=ShellRadius*scale;
        const int band=pad+static_cast<int>(std::ceil(radius))+1;
        const double sigma=6.2*scale,shift=4.5*scale;
        for(int y=0;y<h;++y) {
            for(int x=0;x<w;++x) {
                if(x>=pad+1 && x<w-pad-1 && y>=pad+1 && y<h-pad-1 &&
                   ((x>=band && x<w-band)||(y>=band && y<h-band)))continue;
                const double bx=x+.5-pad,by=y+.5-pad;
                const auto body=opacity(.5-roundDistance(bx,by,pw,ph,radius));
                if(body==255)continue;
                unsigned shadow=0;
                if(pad){
                    const double d=std::max(0.,roundDistance(bx,by-shift,pw,ph,radius));
                    // Taper the last 3 DIP to guarantee fully transparent surface bounds.
                    const double outer=std::min({x+.5,w-x-.5,y+.5,h-y-.5});
                    const double fade=std::clamp((outer-.5)/(3*scale),0.,1.);
                    shadow=opacity(.28*std::exp(-(d*d)/(2*sigma*sigma))*fade);
                }
                pixels.push_back({(static_cast<std::size_t>(y)*w+x)*4,
                    static_cast<unsigned char>(body),static_cast<unsigned char>(shadow)});
            }
        }
    }
    void composite(unsigned char* rgba) const {
        for(const auto& edge:pixels) {
            auto* p=rgba+edge.byte;
            const unsigned outside=premultiply(edge.shadow,255-edge.body);
            // A desaturated navy shadow, not an opaque outline.
            p[0]=static_cast<unsigned char>(premultiply(p[0],edge.body)+premultiply(64,outside));
            p[1]=static_cast<unsigned char>(premultiply(p[1],edge.body)+premultiply(34,outside));
            p[2]=static_cast<unsigned char>(premultiply(p[2],edge.body)+premultiply(16,outside));
            p[3]=static_cast<unsigned char>(edge.body+outside);
        }
    }
};
inline void applySurfaceAlpha(unsigned char* rgba,int w,int h,double scale) {
    Fringe fringe;
    fringe.reset(w,h,0,scale);
    fringe.composite(rgba);
}

// Time-based animation that preserves its position and velocity at retarget
// (rapid toggling, hovering and direction changes) instead of restarting.
struct Spring {
    double start=0,goal=0,velocity=0;
    unsigned long long origin=0;
    void reset(double value,unsigned long long now) {
        start=goal=value;velocity=0;origin=now;
    }
    double value(unsigned long long now,double duration,double damping=.82) const {
        if(start==goal && velocity==0)return goal;
        const double t=static_cast<double>(now-origin)/duration;
        if(t>=1)return goal;
        constexpr double k=7.3;
        const double a=k*damping,b=k*std::sqrt(1-damping*damping);
        const double u=start-goal,v=(velocity*duration+a*u)/b;
        return goal+std::exp(-a*t)*(u*std::cos(b*t)+v*std::sin(b*t));
    }
    void aim(double target,unsigned long long now,double duration,bool reduced=false,double damping=.82) {
        if(reduced){reset(target,now);return;}
        if(goal==target)return;
        const double from=value(now,duration,damping);
        const double to=value(now+1,duration,damping);
        start=from;goal=target;velocity=to-from;origin=now;
    }
    bool active(unsigned long long now,double duration) const {
        return (start!=goal || velocity!=0) && static_cast<double>(now-origin)<duration;
    }
};
}
