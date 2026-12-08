// what every world uses: the music, the stars, the wave that brings it over you, and the rules steamvr
// blends by. a world's own file comes after this and says (wall.frag and floor.frag ask):
//   HOLD, GAIN                        out to where the floor hides what's on the walls, and how bright to film it
//   bool open(vec3 rd,float r)        there's nothing but sky that way
//   vec3 above(vec3 rd)               ...and the light from there
//   vec3 low(vec3 rd,vec2 p,float t,float r)   what a far wall shows where there is, filmed. p: where you'd see the
//                                     floor, t metres off and r from its middle
//   vec4 surface(vec3 rd,vec2 p,float t)       the floor itself: its light, and how much it hides of...
//   vec3 mirrored(vec3 rd,vec2 p,float t)      ...what's mirrored in it
//   LEVEL                             how high the floor is: 0, unless it's water you stand in
//   float gone(float r)               1 where there's floor, 0 where there isn't
// and how it comes over you, each in its own way:
//   REACH                             how far before its edge there's anything to see
//   float soft()                      how soft that edge is. both in turns, like...
//   float wave(vec3 d)                ...how far it has come past this direction. below 0 it hasn't
//   void lip(float e,vec3 d,inout vec3 c,inout float al)       what it looks like there: c is as a screen has it, with
//                                     al in it already. nothing may be left of this by the time V is 1
//   SOLID                             it's built of solid things at all depths (slab.frag). then the see-through part
//                                     of the wave, its spray and its shadow, is on the far walls alone: on every
//                                     pillar and wall for itself it showed their outlines
// and a place with solid things in it (slab.frag):
//   vec4 solid(int kind,vec3 P,vec3 n,vec3 rd,float t,vec2 uv,sampler2D own)      what one looks like, filmed,
//                                     and a: whether it's there at all (an arch in a wall)
// or one with things that glow and let light through (drift.frag):
//   vec4 glow(int kind,vec3 P,vec3 n,vec3 rd,float t,vec2 uv)      the light there, and how much it hides
uniform sampler2D noise;
uniform vec3 eye;                 // between your eyes, in the world, metres, y up from the floor
uniform vec2 fwd;                 // the way you faced when you pulled, in the world
uniform vec4 K[2], KS[2]; uniform float T, E, P, D, V, VG; uniform vec3 C1, C2, C3;
uniform float glass;              // 1: the floor lets what's mirrored under it through, 0: it's painted on
uniform float pix;                // how wide a pixel is, in radians
uniform float lamp;               // the lights: down to 0 and up again when one world becomes another
vec4 N(vec2 p){return texture(noise,p/TILE);}
// the last eight kicks, as they run outward: K how long ago each was, KS how hard. there were four once, and in a
// busy song a ring was gone in plain sight as the next one began
float front(float r,float speed,float w){float s=0.;for(int j=0;j<2;j++){vec4 f=(r-K[j]*speed)/w;s+=dot(KS[j],exp(-f*f-K[j]*.5));}return s;}
// the circles each kick sends out over water, r from the middle: how high the water is there, and how steep
// (steeper further out is +)
vec2 rings(float r,float speed,float tight){vec2 s=vec2(0);float w=sqrt(tight)*4.2;for(int j=0;j<2;j++){vec4 f=r-K[j]*speed,a=KS[j]*exp(-f*f*tight-K[j]*.6)*smoothstep(0.,.12,K[j]),c=cos(f*w);
  s+=vec2(dot(a,c),-dot(a,2.*tight*f*c+w*sin(f*w)));}return s;}
vec3 stars(vec3 d){vec3 a=abs(d),c=vec3(0);vec2 q;float f;if(a.x>a.y&&a.x>a.z){q=d.yz/a.x;f=1.;}else if(a.y>a.z){q=d.xz/a.y;f=2.;}else{q=d.xy/a.z;f=3.;}
  for(int i=0;i<2;i++){float s=42.*(1.+float(i)*.8);vec2 g=q*s,id=floor(g),r=h22(id+f*17.+float(i)*31.);vec2 p=fract(g)-.2-.6*r;float b=pow(h2(id+f*7.+float(i)),14.);
    c+=b*exp(-dot(p,p)*mix(260.,90.,b))*(.75+.25*sin(T*(1.+3.*r.x)+r.y*40.))*mix(vec3(1.,.85,.7),vec3(.75,.87,1.),r.y);}return c*2.2;}
// light to what a screen shows, still linear: steamvr lays one overlay on the next in light
vec3 film(vec3 x){x=max(x,0.);return clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.);}
vec3 coded(vec3 x){x=max(x,0.);return mix(x*12.92,1.055*pow(x,vec3(1./2.4))-.055,step(.0031308,x));}
vec3 lit(vec3 x){x=max(x,0.);return mix(x/12.92,pow((x+.055)/1.055,vec3(2.4)),step(.04045,x));}
// what goes to steamvr. it turns the colours back to light, lays overlays on each other in light, and throws
// away whatever has no alpha at all, glowing or not (all read out of its shaders).
// two overlays that meet hand over within a hair. where it's see-through, the two together let through
// just what one would. m: how much of it is this one's. solid ones lie over each other
vec4 share(vec4 o,float m,float solid){float k=o.a>=.998?solid:o.a<.004?m:(1.-pow(1.-o.a,m))/o.a;float a=o.a*k;
  return k<=0.?vec4(0):vec4(coded(lit(o.rgb)*k),max(a,max(o.r,max(o.g,o.b))*k>.004?.008:0.));}
