#include "../installer/setup_surface.h"
#include <array>
#include <cassert>
#include <chrono>
#include <iostream>
#include <vector>

using namespace fileorbit::setup;

int main() {
    static_assert(ShellRadius==32);
    for(double scale:{.75,1.,1.25,1.5,1.75,2.,2.5}) {
        const int panelW=static_cast<int>(494*scale+.5),panelH=static_cast<int>(536*scale+.5);
        const int pad=static_cast<int>(ShadowGutter*scale+.5);
        const int w=panelW+2*pad,h=panelH+2*pad;
        const auto make=[&](int width,int height) {
            std::vector<unsigned char> pixels(width*height*4);
            for(int i=0;i<width*height;++i) {
                pixels[4*i]=251;
                pixels[4*i+1]=235;
                pixels[4*i+2]=222;
                pixels[4*i+3]=255;
            }
            return pixels;
        };
        auto plain=make(panelW,panelH);
        applySurfaceAlpha(plain.data(),panelW,panelH,scale);
        auto at=[&](int x,int y,int c=3){return plain[(y*panelW+x)*4+c];};
        assert(at(0,0)==0 && at(panelW/2,panelH/2)==255 && at(panelW/2,0)==255);
        int intermediate=0;
        for(int y=0;y<panelH/2;++y)for(int x=0;x<panelW/2;++x) {
            const auto a=at(x,y);
            assert(a==at(x,panelH-1-y) && a==at(panelW-1-x,y));
            assert(a<=at(x+1,y) && a<=at(x,y+1));
            if(a>0 && a<255)++intermediate;
            assert(at(x,y,0)==(251*a+127)/255);
            assert(at(x,y,1)==(235*a+127)/255);
            assert(at(x,y,2)==(222*a+127)/255);
        }
        assert(intermediate>12);
        auto pixels=make(w,h);
        Fringe fringe;
        fringe.reset(w,h,pad,scale);
        auto get=[&](int x,int y,int c=3){return pixels[(y*w+x)*4+c];};
        const auto epoch=std::chrono::steady_clock::now();
        constexpr int copies=180;
        const auto input=pixels;
        for(int i=0;i<copies;++i){pixels=input;fringe.composite(pixels.data());}
        const auto ms=std::chrono::duration<double,std::milli>(std::chrono::steady_clock::now()-epoch).count()/copies;
        for(int x=0;x<w;++x)assert(get(x,0)==0 && get(x,h-1)==0);
        for(int y=0;y<h;++y)assert(get(0,y)==0 && get(w-1,y)==0);
        assert(get(w/2,h/2)==255 && get(w/2,h/2,0)==251 && get(w/2,h/2,2)==222);
        const auto outside=get(w/2,pad-2);
        assert(outside>0 && outside<80);
        assert(get(w/2,pad-2,0)>get(w/2,pad-2,2));
        for(int y=0;y<h;++y)for(int x=0;x<w;++x)for(int c=0;c<3;++c)
            assert(get(x,y,c)<=get(x,y));
        // No double-alpha fringe when composited onto either dark or light desktops.
        for(unsigned desktop:std::array<unsigned,2>{20,245}) {
            const auto over=[&](int x,int y,int channel) {
                return get(x,y,channel)+premultiply(desktop,255-get(x,y));
            };
            assert(over(0,0,2)==desktop);
            assert(over(w/2,h/2,2)==222);
            assert(over(w/2,pad-2,2)>0 && over(w/2,pad-2,2)<=desktop);
        }
        std::cout<<scale*100<<"%: "<<intermediate
            <<" antialiased pixels per corner; valid soft shadow and light/dark blends; fringe + memory copy "
            <<ms<<" ms/frame (CPU microbenchmark, not Windows runtime FPS)\n";
    }
    Spring spring;
    spring.reset(0,1000);
    spring.aim(1,1000,470,false,.63);
    assert(spring.active(1001,470));
    assert(spring.value(1300,470,.63)>1.);
    assert(spring.value(1470,470,.63)==1.);
    assert(!spring.active(1470,470));
    spring.reset(0,2000);
    spring.aim(1,2000,220);
    const auto atRetarget=spring.value(2080,220);
    spring.aim(0,2080,220);
    assert(std::abs(atRetarget-spring.value(2080,220))<.000001);
    assert(spring.value(2300,220)==0);
    spring.aim(1,3000,220,true);
    assert(!spring.active(3000,220) && spring.value(3000,220)==1);
    std::cout<<"Spring checks: overshoot, continuity on reversed input, exact settling and reduced motion.\n";
}
