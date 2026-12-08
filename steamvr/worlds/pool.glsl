// pool rooms: tile, arches, and knee-deep water in rooms that don't end. the lights are nearly off, and each kick
// walks away from you through the skylights. every room is a box with arches in it, so where a look ends, or what
// the water mirrors, is worked out by stepping from room to room
const float HOLD=0., GAIN=1., LEVEL=.35; const bool SOLID=true;
const float SZ=8., IN=3.62, OUT=4.38, CE=5.3, SH=7.6, HOLE=1.5, GW=2.25, GY=2.45, TILE_M=.21;   // a room, its walls' faces and their backs, the ceiling, the skylight's lamp and how wide it is, an arch
uniform sampler2D netting;
float gate(float a,float y){return y<GY?abs(a)-GW:length(vec2(a,y-GY))-GW;}
// some walls have no arch. yours all do
bool shut(vec2 c,bool x,vec2 sg){vec2 d=x?vec2(sg.x,0.):vec2(0.,sg.y);if(dot(abs(c),vec2(1))<.5||dot(abs(c+d),vec2(1))<.5)return false;
  return (x?h2(vec2(c.x*2.+sg.x,c.y)+9.1):h2(vec2(c.x,c.y*2.+sg.y)+3.7))<.2;}
vec3 lampl(vec2 c){float w=front(length(c*SZ),17.,2.9);return mix(vec3(1.,.93,.82),mix(vec3(1),C2,.55),.35)*(.035+.055*E+.34*D)+mix(C1,vec3(1),.22)*w*.62;}
// where a look ends. what: 0 a wall, the floor or a ceiling, 1 the inside of a skylight, 2 its lamp, 3 nowhere near
float ends(vec3 ro,vec3 rd,out vec3 X,out vec3 n,out int what){vec3 o=ro;vec2 c=floor(o.xz/SZ+.5),sg=vec2(rd.x<0.?-1.:1.,rd.z<0.?-1.:1.),ar=max(abs(rd.xz),vec2(1e-5));what=0;
  for(int i=0;i<5;i++){vec2 q=o.xz-c*SZ,tt=max((IN-q*sg)/ar,0.);float ty=rd.y>0.?(CE-o.y)/max(rd.y,1e-5):o.y/max(-rd.y,1e-5);
    if(ty<min(tt.x,tt.y)){X=o+rd*ty;n=vec3(0.,rd.y>0.?-1.:1.,0.);vec2 h=X.xz-c*SZ;
      if(rd.y>0.&&dot(h,h)<HOLE*HOLE){float a=dot(rd.xz,rd.xz),b=dot(h,rd.xz),s=(-b+sqrt(max(b*b-a*(dot(h,h)-HOLE*HOLE),0.)))/max(a,1e-5),u=(SH-CE)/rd.y;what=u<s?2:1;X+=rd*min(u,s);n=what==2?vec3(0,-1,0):vec3(-(X.xz-c*SZ)/HOLE,0.).xzy;}
      return length(X-ro);}
    bool x=tt.x<tt.y;float tm=min(tt.x,tt.y);X=o+rd*tm;float a=x?q.y+rd.z*tm:q.x+rd.x*tm,g=gate(a,X.y);n=x?vec3(-sg.x,0.,0.):vec3(0.,0.,-sg.y);
    if(g>0.||shut(c,x,sg))return length(X-ro);
    float d=(OUT-IN)/(x?ar.x:ar.y),sl=x?rd.z:rd.x,b=a+sl*d;vec3 Y=X+rd*d;float k=gate(b,Y.y);
    if(k>0.){float f=g/(g-k);X=mix(X,Y,f);float m=mix(a,b,f);vec2 r=X.y<GY?vec2(-sign(m),0.):-normalize(vec2(m,X.y-GY));n=x?vec3(0.,r.y,r.x):vec3(r,0.);return length(X-ro);}
    o=Y+rd*1e-3;c+=x?vec2(sg.x,0.):vec2(0.,sg.y);}
  X=o;n=-rd;what=3;return 90.;}
float netted(vec2 p){float a=texture(netting,p*.125+vec2(T*.011,T*.007)).r,b=texture(netting,p*.152-vec2(T*.009,-T*.012)+.31).g;return min(a,b)*2.4+a*b*1.2+pow(a,2.5)*.35;}
// how shut in a spot is, from how near the other walls, the ceiling and the floor are
float nook(vec2 q,float y,vec3 n){vec3 a=abs(n);float o=1.;vec2 w=max(IN-abs(q),0.);
  if(a.y<.6)o*=mix(.50,1.,1.-exp(-max(CE-y,0.)*1.5))*mix(.62,1.,1.-exp(-max(y-LEVEL*.3,0.)*2.))*mix(.55,1.,1.-exp(-(a.x>a.z?w.y:w.x)*1.7));
  else o*=mix(.5,1.,1.-exp(-w.x*1.5))*mix(.5,1.,1.-exp(-w.y*1.5));return o;}
// what's there, lit. fm: metres a pixel
vec3 shade(vec3 X,vec3 n,vec3 rd,int what,float fm){if(what==3)return vec3(0);vec2 c=floor(X.xz/SZ+.5),q=X.xz-c*SZ;vec3 L=lampl(c);
  if(what==2)return L*9.;if(what==1)return L*(1.2+4.*smoothstep(CE,SH,X.y));
  vec3 a=abs(n);vec2 uv=a.y>.6?X.xz:(a.x>a.z?X.zy:X.xy);vec2 g=uv/TILE_M,id=floor(g),f=abs(fract(g)-.5);float w=.028+fm*2.6;vec2 l=smoothstep(.5-w,.5-w*.35,f)*min(1.,.052/w);float gr=max(l.x,l.y),v=mix(.5,h2(id+floor(n.xz*3.)),smoothstep(.12,.03,fm));
  vec3 al=mix(vec3(.80,.81,.77),vec3(.88,.87,.82),v);float band=smoothstep(.105+fm,.105-fm,abs(X.y-1.365))*step(a.y,.5);al=mix(al,mix(C1,vec3(.2),.15)*.75,band*.9);
  bool deep=X.y<LEVEL;if(deep)al*=mix(vec3(1),mix(C1,vec3(.5,.9,.95),.6),.35);al*=1.-.55*gr;
  // each tile sits a hair differently in its bed
  vec3 m=normalize(n+(vec3(h2(id+3.1),h2(id+7.7),h2(id+1.3))-.5)*.035*smoothstep(.10,.02,fm));
  float oc=nook(q,X.y,n);vec3 col=vec3(0);
  for(int i=0;i<5;i++){vec2 o=i==0?vec2(0):i==1?vec2(1,0):i==2?vec2(-1,0):i==3?vec2(0,1):vec2(0,-1);vec3 l=vec3((c.x+o.x)*SZ,CE+.5,(c.y+o.y)*SZ)-X;float d2=dot(l,l);l/=sqrt(d2);vec3 lm=i==0?L:lampl(c+o);
    float nl=max(dot(n,l),0.)*.85+.15,fa=i==0?17./(d2+4.):4.2/(d2+10.);col+=lm*nl*fa;if(i==0)col+=lm*pow(max(dot(m,normalize(l-rd)),0.),90.)*.5*(1.-gr)*fa;}
  vec3 am=mix(vec3(.30,.34,.36),mix(C1,vec3(.4,.8,.85),.5)*.5,smoothstep(3.3,-.6,X.y))*(.018+.03*E);col=al*(col*mix(.45,1.,oc)+am*oc);
  float cs=deep?1.3:smoothstep(5.2,.5,X.y)*.55+.18*step(.5,-n.y);return col+al*netted(deep?X.xz*.85+n.xz:uv*.62)*cs*L*mix(C1,vec3(.85,1.,1.),.5)*.95*oc;}
vec3 fog(vec3 c,float t){vec3 f=mix(mix(C1,vec3(.62,.83,.84),.6),vec3(.9,.93,.9),.35)*(.006+.014*E+.06*D);return mix(f,c,exp(-t*.036));}
// ---- the water ----
float swell(vec2 p){return (N(p*.9+T*.16).g-.43)*.045+(N(p*2.6-T*.2).g-.43)*.012;}
vec3 lean(vec2 p,float t){float e=.03+t*.004,h=swell(p),r=length(p);vec2 up=rings(r,6.5,2.6).y*.05*exp(-r*.05)*e*p/max(r,.001);
  return normalize(vec3(h-swell(p+vec2(e,0))-up.x,e,h-swell(p+vec2(0,e))-up.y));}
vec3 murk(float d){return exp(-mix(vec3(.62,.17,.12),1.-C1,.42)*d*1.5);}
vec3 tint(float d){return mix(C1,vec3(.1,.6,.62),.5)*.020*(1.-exp(-d*2.))*(1.+E);}
float gloss(vec3 rd,vec3 n){return .035+.965*pow(1.-clamp(dot(-rd,n),0.,1.),4.);}
vec3 mirror(vec3 W,vec3 rd,vec3 n,float t){vec3 r=reflect(rd,n);r.y=abs(r.y)+.01;r=normalize(r);vec3 X,m;int w;float d=ends(W+vec3(0.,.01,0.),r,X,m,w);return fog(shade(X,m,r,w,(t+d)*pix*1.6),d*.8);}
// the bottom, as the water bends it: from where your look goes in, n the way the water leans there
vec3 under(vec3 W,vec3 rd,vec3 n,float t){vec3 r=refract(rd,n,.75);r=normalize(vec3(r.xz+n.xz*1.2,min(r.y,-.12)).xzy);float d=LEVEL/-r.y;vec3 X=W+r*d;return shade(X,vec3(0,1,0),r,0,t*pix*1.4)*murk(d)+tint(d);}
// a look from anywhere over the water, through arches, to wherever it ends
vec3 look_(vec3 ro,vec3 rd,float t0){vec3 X,n;int w;float t=ends(ro,rd,X,n,w),s=rd.y<0.?(LEVEL-ro.y)/min(rd.y,-1e-4):1e5;
  if(s<t&&s>0.){vec3 W=ro+rd*s,m=lean(W.xz,t0+s);return fog(mix(under(W,rd,m,t0+s),mirror(W,rd,m,t0+s),gloss(rd,m)),t0+s);}
  return fog(shade(X,n,rd,w,(t0+t)*pix/max(abs(dot(n,rd)),.2)),t0+t);}
// ---- what the kit asks for ----
bool open(vec3 rd,float r){return true;}
vec3 above(vec3 rd){return vec3(0);}
vec3 low(vec3 rd,vec2 p,float t,float r){return vec3(0);}
float gone(float r){return 1.;}
vec3 mirrored(vec3 rd,vec2 p,float t){return vec3(0);}
// your own room's water lets the bottom through, which is really down there. next door it's all painted on it
vec4 surface(vec3 rd,vec2 p,float t){vec2 c=floor(p/SZ+.5);if(dot(abs(c),vec2(1))>1.5)return vec4(0.,0.,0.,-1.);vec3 W=vec3(p.x,LEVEL,p.y),n=lean(p,t);float f=gloss(rd,n);vec3 m=mirror(W,rd,n,t);
  if(max(abs(p.x),abs(p.y))<IN-.01)return vec4(fog(m,t)*f,f);return vec4(fog(mix(under(W,rd,n,t),m,f),t),1.);}
// 0: one of your room's walls. 1: the plane at its back, seen through the arch: the arch's own thickness. 2: next
// door, a wall or the ceiling. 3: your ceiling. 4: the skylight over you. 5: the bottom. 6: your walls under water
vec4 solid(int kind,vec3 X,vec3 n,vec3 rd,float t,vec2 uv,sampler2D own){float fm=t*pix/max(abs(dot(n,rd)),.2);bool x=abs(n.x)>.5;float a=x?X.z:X.x;
  if(kind<2||kind==6){float g=gate(a,X.y),w=max(fwidth(g),.002),al=smoothstep(-w*.5,w*.5,g);
    if(kind==6){vec3 d=lean((eye+rd*((LEVEL-eye.y)/min(rd.y,-.02))).xz,t);
      if(al<.5){float s=min(max(X.y,0.)/max(-rd.y,.05),3.);vec3 Y=X+rd*s;Y.y=0.;return vec4(film(shade(Y+vec3(d.x,0.,d.z)*LEVEL,vec3(0,1,0),rd,0,fm*1.5)*murk(.5+s)+tint(.5+s)),1.);}
      return vec4(film(shade(X+vec3(d.x,0.,d.z)*.15,n,rd,0,fm)*murk(.35)+tint(.4)),1.);}
    if(al<=0.)return vec4(0);return vec4(kind==0?film(fog(shade(X,n,rd,0,fm),t)):film(look_(eye,rd,0.)),al);}
  if(kind==2){if(abs(n.y)>.5){vec2 q=X.xz-floor(X.xz/SZ+.5)*SZ;if(dot(q,q)>HOLE*HOLE)return vec4(film(fog(shade(X,n,rd,0,fm),t)),1.);return vec4(film(look_(X-rd*.02,rd,t)),1.);}
    vec2 c=floor((X.xz+n.xz*.5)/SZ+.5),q=X.xz-c*SZ;float b=x?q.y:q.x;if(gate(b,X.y)>0.||shut(c,x,-vec2(n.x,n.z)))return vec4(film(fog(shade(X,n,rd,0,fm),t)),1.);return vec4(film(look_(X-rd*.02,rd,t)),1.);}
  if(kind==3){float r=length(X.xz)-HOLE,w=max(fwidth(r),.002),al=smoothstep(-w*.5,w*.5,r);return al<=0.?vec4(0):vec4(film(fog(shade(X,n,rd,0,fm),t)),al);}
  if(kind==4)return vec4(film(look_(eye,rd,0.)),1.);
  float s=(LEVEL-eye.y)/min(rd.y,-.02);vec3 W=eye+rd*s,m=lean(W.xz,s);vec3 Y=X+vec3(m.x,0.,m.z)*LEVEL*1.1;float d=LEVEL/max(-rd.y,.3);return vec4(film(shade(Y,n,rd,0,max(fm,t*pix*1.4))*murk(d)+tint(d)),1.);}
// ---- how it comes: the water rises. it climbs past your eyes, what was there goes blue and wavers under it, and
// where it's deep enough you're looking at the rooms ----
const float REACH=.150, BAND=.125;      // the water's surface is this far before where it has closed over everything
float soft(){return .0015;}
float wave(vec3 d){float el=asin(clamp(d.y,-1.,1.)),ca=max(cos(el),1e-3);vec2 n=d.xz/ca;float a=atan(n.x,n.y);
  return mix(-.415,.285,min(V/.945,1.))-el/(2.*PI)+(.0075*sin(3.*a+T*1.7)+.0045*sin(7.*a-T*2.6)+.030*(N(n*1.6+vec2(T*.22,T*.1)).g-.43))*ca;}
void lip(float e,vec3 d,inout vec3 c,inout float al){float on=1.-smoothstep(.90,.985,V);if(on<=0.||e>.13)return;float el=asin(clamp(d.y,-1.,1.)),ca=max(cos(el),1e-3);vec2 n=d.xz/ca;float u=clamp(-e/BAND,0.,1.),top=e+BAND;
  // light comes down through it in shafts, and bubbles go up
  float ray=N(n*5.5+vec2(T*.10,d.y*.35)).r*.6+N(n*13.-vec2(T*.16,d.y*.5)).r*.4;ray=smoothstep(.40,.72,ray);float wob=netted(vec2(atan(n.x,n.y)*5.,el*5.)+T*.1);
  vec3 sea=mix(C1,vec3(.10,.62,.66),.45),m=sea*(mix(.045,.30,u*u)+ray*mix(.05,.26,u)+wob*.05*(.4+u))*(.9+.5*E+.4*P);
  vec2 g=vec2(atan(n.x,n.y)*9.,el*9.-T*1.5),gi=floor(g);float h=h2(gi+3.),rr=.025+.085*h2(gi+9.)*h2(gi+9.);vec2 f=fract(g)-.5-vec2(sin(T*3.+h*40.)*.16,0.)-(h22(gi)-.5)*.4;float q=length(f*vec2(ca,1.));// lit from above: a bright cap, a faint rim, and a glint
  float cap=smoothstep(-.6,1.,dot(f/max(q,1e-3),vec2(-.35,.94)));m+=mix(sea,vec3(1),.6)*step(.66,h)*(smoothstep(rr*.55,0.,abs(q-rr))*(.05+.30*cap)*smoothstep(rr+.02,rr-.01,q)+smoothstep(rr*.28,0.,length(f-vec2(-.30,.42)*rr))*.45)*smoothstep(0.,.03,top);
  // its surface: a bright line that runs, and foam
  float foam=N(n*11.+vec2(T*.5,0.)).r;vec3 line=mix(sea,vec3(1),.72)*(exp(-abs(top)*420.)*1.5+exp(-max(top,0.)*70.)*.30*step(0.,top)+smoothstep(.45,.70,foam)*exp(-abs(top-.004)*150.)*.9);
  if(e<0.){float in_=smoothstep(-.0012,.0012,top),w=in_*mix(1.,.38,u*u*(3.-2.*u));vec3 k=film(m*1.25)*in_+film(line);c=mix(c,coded(k),on);al=mix(al,max(w,min(1.,dot(film(line),vec3(.6)))),on);return;}
  c=mix(c,coded(film(m*1.25))*al,on*(1.-smoothstep(.0,.115,e)));}
