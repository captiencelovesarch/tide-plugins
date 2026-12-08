// north: a frozen lake, mountains, and an aurora that is the music. nothing here is worked out that a
// picture drawn earlier already knows
uniform sampler2D land, ice, feet, sky0, sky1; uniform float skymix;
const float LEVEL=0., SPAN=32., FEET=7., TOP=.24, END=57., HOLD=END*.42, GAIN=1.2;   // the floor ends here, and the walls go on with it
vec3 aurora(vec3 d,float lod){vec2 q=hemi_uv(d);vec4 a=mix(textureLod(sky0,q,lod),textureLod(sky1,q,lod),skymix);
  float run=1.;for(int j=0;j<2;j++){vec4 k=a.a-K[j]*5.5;run+=2.4*dot(KS[j],exp(-k*k*1.1-K[j]*.5));}
  return (a.r*mix(C1,vec3(.75,1.,.85),.12)+a.g*C2+a.b*C3)*run*(.30+.72*E+.75*D);}
vec3 sky(vec3 d,float lod,bool sharp){vec3 c=mix(vec3(.006,.011,.024),vec3(.001,.002,.007),clamp(d.y*1.7,0.,1.));
  c+=mix(C1,C2,.3)*exp(-abs(d.y)*5.)*.022*(.5+E);vec3 a=vec3(0);if(d.y>.008)a=aurora(d,lod);c+=a;
  if(sharp&&d.y>.05)c+=stars(d)*.75*smoothstep(.05,.3,d.y)/(1.+dot(a,vec3(9.)));
  float el=d.y/length(d.xz);if(el<TOP){vec4 m=textureLod(land,vec2(atan(d.x,d.z)/(2.*PI)+.5,clamp(el/TOP,.004,.996)),max(0.,log2(pix*652.))+lod)*smoothstep(TOP,TOP*.96,el);float g=.5+.6*E+P*.3+D;
    vec3 far=mix(vec3(.0035,.006,.011),mix(C1,vec3(.55,.8,.9),.55)*.055*g,m.r>.001?m.g/m.r:0.)+C1*.006*g;c=mix(c,far,m.r);
    vec3 nr=mix(vec3(.0012,.002,.004),mix(C1,vec3(.5),.4)*.02*g,m.b>.001?m.a/m.b:0.);c=mix(c,nr,m.b);}
  return c;}
// the ice at a spot: the fine picture near you, the wide one further out
vec4 iced(vec2 p){float k=smoothstep(FEET*.5,FEET*.42,max(abs(p.x),abs(p.y)));vec4 w=texture(ice,p/SPAN+.5),f=texture(feet,p/FEET+.5);return mix(w,f,k);}
// the sky in the ice, before the ice itself
vec3 mirrored(vec3 rd,vec2 p,float t){float fa=exp(-t*.03);vec2 q=p*1.4;float e=.06,n0=N(q).g;vec3 n=normalize(vec3((n0-N(q+vec2(e,0)).g)*.38*fa,1.,(n0-N(q+vec2(0,e)).g)*.38*fa));
  vec3 r=reflect(rd,n);r.y=abs(r.y)+.004;r=normalize(r);float f=.05+.95*pow(1.-clamp(-rd.y,0.,1.),5.);return sky(r,1.2,false)*mix(f,1.,.10);}
// the ice and snow themselves: their light, and how much of the mirrored sky they hide (a)
vec4 surface(vec3 rd,vec2 p,float t){float fa=exp(-t*.03),r0=length(p),f=.05+.95*pow(1.-clamp(-rd.y,0.,1.),5.);
  vec2 tx=fwidth(p);vec2 cw=max(vec2(.0042),max(tx.x,tx.y)*vec2(.42,.64)*2.6);
  float snow=smoothstep(.50,.66,N(p*.11+3.).r+.12*N(p*1.7).r-.10*smoothstep(7.,0.,r0));
  vec3 up=mix(C1,C2,.35)*(.035+.06*E+.06*P+.12*D);float fr=front(r0,11.,1.3);
  vec3 b=vec3(.004,.012,.018)+mix(C1,vec3(.05,.2,.25),.6)*.018*N(p*.5).r;
  if(snow<.99){vec2 sl=rd.xz/max(-rd.y,.12);float in40=smoothstep(SPAN*.5,SPAN*.36,max(abs(p.x),abs(p.y)));
    for(int i=0;i<3;i++){float dp=.10+float(i)*.38;float k=iced(p+sl*dp*.7)[i];
      b+=(up*1.2+mix(C1,vec3(1),.35)*fr*.85)*(exp(-k*mix(120.,44.,float(i)*.5)*mix(.35,1.,fa))*(.80-.25*float(i))+(i<2?smoothstep(cw[i],0.,k)*pow(.0042/cw[i],.75)*(1.25-.6*float(i))*mix(.5,1.,fa):0.))*in40;}
    b+=up*iced(p+sl*.42).a*fa*in40;
    // hairline scratches and frost, only as far out as they're finer than nothing
    float cl=exp(-t*.22);vec2 sc=p*mat2(.8,.6,-.6,.8);float hair=smoothstep(.035,.0,abs(N(sc*vec2(9.,1.1)).b-.5))*N(p*1.9).a+smoothstep(.03,.0,abs(N(sc.yx*vec2(7.,.9)+4.).a-.5))*N(p*1.6+8.).b;
    b+=up*(hair*.55+max(N(p*21.).r-.50,0.)*1.1)*cl;}
  vec2 wp=p*vec2(1.3,2.3)+N(p*.35).b*1.4;float sn0=N(wp).r,lit=(sn0-N(wp+vec2(.10,.16)).r)*2.6*exp(-t*.07)+(N(p*17.).r-N(p*17.+.22).r)*2.2*exp(-t*.30);
  vec3 s=vec3(.005,.0062,.0075)+up*.85*(.7+.6*N(p*5.).r)*clamp(1.+lit,.25,2.2)+mix(C1,vec3(1),.2)*fr*.05;
  // a glint where a grain happens to face you
  if(t<7.){vec2 g=p*70.,gi=floor(g);vec2 h=h22(gi);float gl=smoothstep(.985,1.,fract(h.x*7.+dot(rd,vec3(3.1,1.7,2.3))*2.2+h.y))*smoothstep(.22,.05,length(fract(g)-.3-.4*h));s+=mix(C1,vec3(1),.6)*gl*.55*(.4+E+P)*smoothstep(7.,2.5,t);}
  float k=snow*.93;vec4 o=vec4(mix(b*(1.-f),s,k),1.-(1.-.35*N(p*3.).r)*(1.-k));
  float m=1.-exp(-t*.0055);m*=m;return vec4(mix(o.rgb,sky(normalize(vec3(rd.x,.006,rd.z)),2.,false)*.8,m),1.-(1.-o.a)*(1.-m));}
const bool SOLID=false;
bool open(vec3 rd,float r){return rd.y>-.0004;}
vec3 above(vec3 rd){return sky(rd,0.,true);}
float gone(float r){return smoothstep(END*.96,END*.70,r);}
vec3 low(vec3 rd,vec2 p,float t,float r){float there=mix(smoothstep(END*.36,END*.42,r),1.-gone(r),glass);vec3 c=film(mirrored(rd,p,t)*GAIN);
  if(there>0.){vec4 s=surface(rd,p,t);c=mix(c,film(s.rgb*GAIN)+c*(1.-s.a),there);}return c;}
// ---- how it comes: a wave, from behind you and over your head ----
const float REACH=.16;
float soft(){return .0015;}
// how far the wave has come past this direction: below 0 it hasn't. it opens from a point up behind
// you, comes over your head and past both sides at once, and closes 4 m ahead of you: a ring, so
// there's no line anywhere it starts or ends on
float wave(vec3 d){d.xz=vec2(d.x*fwd.y-d.z*fwd.x,dot(d.xz,fwd));
  vec2 p=vec2(d.x,d.y*.927+d.z*.375);float a=atan(length(p),d.y*.375-d.z*.927)/(2.*PI);
  float w=.014*sin(p.x*9.+p.y*4.+T*2.3)+.008*sin(p.x*21.-p.y*13.-T*3.1)+.075*(N(p*2.+vec2(0,T*.5)).g-.43);
  return V*.70-.10-a+w*smoothstep(0.,.05,a)*smoothstep(.5,.45,a);}
// the wave's edge over what's under it: its light, its spray, and its shadow on the game
void lip(float e,vec3 d,inout vec3 c,inout float al){if(VG<=0.||e>=.6)return;float fo=exp(-abs(e)*95.);float sp=smoothstep(.40,.62,N(d.xz*14.+vec2(0,T*3.)).r)*exp(-abs(e+.006)*42.);
  vec3 hi=mix(C1,vec3(.85,1.,1.),.55);float k=clamp(fo*.9+sp*.7,0.,1.)*VG;c=mix(c,hi,k);al=mix(al,1.,k);
  c+=C1*exp(-max(e,0.)*18.)*step(0.,e)*.35*VG*al;float sh=.45*exp(-abs(e+.035)*42.)*step(e,0.)*VG;al=al+sh*(1.-al);}
