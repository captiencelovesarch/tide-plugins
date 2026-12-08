// concrete: a hall of board-marked concrete, taken at its word. the only light comes through tall slots in its
// walls when it's played, and the beat runs down the hall through them. nothing here is traced: the light on a
// surface is worked out from the slots, the haze from how your look crosses the sheets of light between them
const float LEVEL=0., HOLD=0., GAIN=1.; const bool SOLID=true;
const float Q=11., PX=10.7, PO=24., HZ=1.55, TOP=24.1, END=31.45, FIN=15.3;   // a bay; the pillars' faces, the outer wall, half a pillar, where the ceiling's beams begin, the far end
const vec3 RING=vec3(0.,13.7,58.);
uniform vec4 S[7];                   // how lit each slot is, for the bays from -7 to 6, left and right
float slot(float k,float s){int i=clamp((int(floor(k))+7)*2+(s>0.?1:0),0,27);return S[i/4][i%4];}
vec3 hot(){return mix(C1,vec3(1.,.95,.9),.18);}
vec3 NL(vec2 p,float s,float fm){return textureLod(noise,p*s/TILE,max(0.,log2(fm*s*32.))).rgb;}
// concrete, cast against boards: its grain, its stains, the joints between the shutters and the holes their ties
// left. fm: how many metres a pixel is there
vec3 con(vec3 X0,vec3 n,float fm){vec3 a=abs(n);vec2 u=a.y>.6?X0.xz:(a.x>a.z?X0.zy:X0.xy);
  float v=.17+.07*NL(u,.55,fm).r+.05*textureLod(noise,u*vec2(5.,.7)/TILE,max(0.,log2(fm*5.*32.))).r;
  v-=.09*smoothstep(.45,.8,textureLod(noise,(u*vec2(1.5,.16)+9.)/TILE,max(0.,log2(fm*1.5*32.))).r)*step(a.y,.5);
  vec2 g=u/vec2(2.2,1.45),f=abs(fract(g)-.5),w=vec2(.0055,.0085)+fm*vec2(.45,.69);vec2 l=smoothstep(.5-w,.5-w*.25,f)*min(vec2(1.),vec2(.0055,.0085)*1.6/w);v*=1.-.5*max(l.x,l.y);
  vec2 h=(f-vec2(.28,.26))*vec2(2.2,1.45);float r=.045+fm*.6;v*=1.-.65*smoothstep(r+.012+fm*.5,r-.012-fm*.5,length(h))*min(1.,.0032/(r*r));
  v*=.85+.3*mix(.5,NL(u,24.,fm).b,smoothstep(.06,.01,fm));return vec3(v)*vec3(1.,.985,.96);}
// what the slots, the ring at the end and the last of the daylight put on a spot
vec3 fall(vec3 X0,vec3 n,float o){vec3 H=hot(),s=vec3(0);float k0=floor(X0.z/Q+.5);
  for(int i=-1;i<=2;i++)for(int x=-1;x<=1;x+=2){float k=k0+float(i)-.5;vec3 l=vec3(float(x)*17.8,clamp(X0.y,1.,24.),k*Q)-X0;float d2=dot(l,l);l/=sqrt(d2);float nl=max(dot(n,l),0.);if(nl<=0.)continue;
    float vis=abs(X0.x)<15.?smoothstep(3.6,1.6,abs(X0.z+l.z/max(abs(l.x),.05)*abs(13.-abs(X0.x))-k*Q)):1.;s+=H*slot(k,float(x))*nl*vis*62./(d2+30.);}
  s+=mix(vec3(.8,.9,1.),C2,.4)*(.007+.012*E)*(.4+.6*n.y)*o;
  // and what the lit bays throw back into the dark ones
  s+=H*(slot(k0-.5,-1.)+slot(k0-.5,1.)+slot(k0+.5,-1.)+slot(k0+.5,1.))*.020*(.6+.4*abs(n.x))*o;
  vec3 l=RING-X0;float d2=dot(l,l);return s+mix(C2,vec3(1),.3)*max(dot(n,l)/sqrt(d2),0.)*(.10+.25*E+.9*P+1.6*D)*230./(d2+300.);}
// light in the air: a sheet of it stands across the hall at every slot. how long your look is in each, and how
// bright it is there
float er(float x){return tanh(1.2*x);}
vec3 air(vec3 rd,float t){float z=rd.z<0.?min(rd.z,-.02):max(rd.z,.02),g=0.;const float W=1.75;
  float a0=eye.z,b0=eye.z+z*t;int j0=max(-6,int(floor((min(a0,b0)-3.)/Q))),j1=min(5,int(floor((max(a0,b0)+3.)/Q)));
  for(int j=j0;j<=j1;j++){float k=float(j)+.5,zk=k*Q,len=W*.886/abs(z)*abs(er((eye.z+z*t-zk)/W)-er((eye.z-zk)/W));if(len<.002)continue;
    float sc=clamp((zk-eye.z)/z,0.,t),ds=min(W*.8/abs(z),t*.5);
    for(int i=-1;i<=1;i+=2){float s=clamp(sc+float(i)*ds*.6,0.,t);vec3 p=eye+rd*s;float ax=min(abs(p.x),23.),sd=p.x>0.?1.:-1.;
      float a=slot(k,sd)*exp(-(22.-ax)*.105)+slot(k,-sd)*exp(-(22.+ax)*.105);float n=.45+.9*textureLod(noise,(vec2(p.x*.22+T*.10,p.y*.20-T*.05)+k*3.)/TILE,1.).g;
      g+=a*n*exp(-s*.010)*smoothstep(30.,14.,p.y)*len*.5;}}
  vec3 o=RING-eye;float b=dot(o,rd),r=length(rd*b-o);
  return hot()*g*.055+mix(C2,vec3(1),.35)*step(0.,b)*(exp(-max(r-7.2,0.)*1.3)*(.10+.30*E+.85*P+1.4*D)*.75*step(b-3.,t)+exp(-r*.085)*.016*(.4+E+2.4*P+2.*D));}
// the outer wall: a slot in the middle of each bay
vec3 outer(vec3 X0,vec3 n,float fm){float k=floor(X0.z/Q)+.5,dz=abs(X0.z-k*Q),w=.10+fm,st=smoothstep(1.25+w,1.25-w,dz)*smoothstep(24.6,22.9,X0.y)*smoothstep(.4,1.2,X0.y);vec3 H=hot();float s=slot(k,sign(X0.x));
  return con(X0,n,fm)*H*s*.5*exp(-dz*.5)+mix(H,vec3(1),.30*st)*s*st*3.6;}
vec3 spot(vec3 X0,vec3 n,float o,float fm){return abs(X0.x)>PO-.5?outer(X0,n,fm):con(X0,n,fm)*fall(X0,n,o)*mix(.35,1.,o);}
// the floor: lit like the rest, and in places wet
vec3 ground(vec3 X0,vec3 rd,float t){float fm=t*pix/max(-rd.y,.06);vec3 up=vec3(0,1,0);float edge=smoothstep(0.,2.2,PO-abs(X0.x));
  float k=floor(X0.z/Q+.5),bx=max(abs(X0.x)-PX,0.)<13.4&&abs(X0.x)>PX?1.:0.;float o=mix(1.,.45+.55*smoothstep(HZ,HZ+2.4,abs(X0.z-k*Q)),smoothstep(PX-1.6,PX+.4,abs(X0.x)))*mix(.55,1.,edge);
  vec3 c=con(X0,up,min(fm,t*pix*4.))*fall(X0,up,o)*mix(.35,1.,o);
  // two channels run the length of the hall
  float ch=abs(abs(X0.x)-3.4);c*=1.-.75*smoothstep(.06+fm*.2,.03,ch);
  float wet=smoothstep(.34,.54,N(X0.xz*.16+2.).r+.05*N(X0.xz*1.3).r);if(wet<=.001)return c;
  float r0=length(X0.xz);vec2 up2=rings(r0,14.,.8).y*.05*X0.xz/max(r0,.001);float rx=up2.x,rz=up2.y;
  vec3 n=normalize(up+vec3(N(X0.xz*2.).g-.43,0.,N(X0.xz*2.+5.).g-.43)*.02+vec3(-rx,0.,-rz)*.35),r=reflect(rd,n);r.y=max(r.y,.01);r=normalize(r);
  // where the mirrored look ends: between two pillars and on to the outer wall, or on concrete
  float sx=r.x<0.?-1.:1.,ax=max(abs(r.x),1e-3),t1=(PX-X0.x*sx)/ax,t2=(PO-X0.x*sx)/ax;vec3 rc=vec3(0);float tr=min(t2,120.);
  float z1=X0.z+r.z*max(t1,0.),z2=X0.z+r.z*t2,k1=floor(z1/Q+.5),soft=.10+.012*t2;
  float clear=(t1>0.?smoothstep(HZ-soft,HZ+soft,abs(z1-k1*Q)):1.)*(floor(z1/Q)==floor(z2/Q)?1.:0.);float kb=floor(z2/Q)+.5,y2=X0.y+r.y*t2;
  float st=smoothstep(1.25+soft,1.25-soft,abs(z2-kb*Q))*smoothstep(25.,22.,y2);
  rc+=hot()*slot(kb,sx)*(.12+3.2*st)*clear+vec3(.17)*(hot()*.5*slot(floor(z1/Q)+.5,sx)*.6+.04*(.3+E))*(1.-clear);
  {vec3 q=RING-X0;float b=dot(q,r),d=length(r*b-q);rc+=mix(C2,vec3(1),.35)*step(0.,b)*(exp(-max(d-7.2,0.)*.9)*(.10+.30*E+.85*P+1.4*D)*.75*smoothstep(PX+1.,PX-1.,abs(X0.x+r.x*b))+exp(-d*.085)*.02*(.4+E));}
  float fr=.03+.97*pow(1.-max(dot(-rd,n),0.),5.);return mix(c,rc*exp(-tr*.012)+c*.35,wet*clamp(fr*1.5+.16,0.,1.));}
vec3 seen(vec3 c,vec3 rd,float t){return film((c*exp(-t*.013)+air(rd,t))*GAIN);}
// ---- what the kit asks for ----
// behind the hall there's only the wave's own light
bool open(vec3 rd,float r){return true;}
vec3 above(vec3 rd){return vec3(0);}
vec3 low(vec3 rd,vec2 p,float t,float r){return vec3(0);}
float gone(float r){return 1.;}
vec3 mirrored(vec3 rd,vec2 p,float t){return vec3(0);}
vec4 surface(vec3 rd,vec2 p,float t){if(abs(p.x)>PO+.6||abs(p.y)>END+.9)return vec4(0.,0.,0.,-1.);return vec4(ground(vec3(p.x,0.,p.y),rd,t)*exp(-t*.013)+air(rd,t),1.);}
// 0: the outer wall. 1: a far end or the ceiling, from a picture of how far things are there and which way they
// face. 2: the wall between two bays. 3: a pillar's face
vec2 sgn(vec2 v){return vec2(v.x<0.?-1.:1.,v.y<0.?-1.:1.);}
vec4 solid(int kind,vec3 X0,vec3 n,vec3 rd,float t,vec2 uv,sampler2D own){float fm=t*pix/max(abs(dot(n,rd)),.2);
  if(kind==0)return vec4(seen(outer(X0,n,fm),rd,t),1.);
  if(kind==1){ivec2 sz=textureSize(own,0),at=ivec2(uv*vec2(sz)-.5);vec3 c=vec3(0);const vec3 from=vec3(0.,1.7,0.);float far=0.;
    // four looks a pixel, for its edges, once nothing moves. the air before them is the same
    int m4=V<1.?1:4;for(int i=0;i<m4;i++){vec4 q=texelFetch(own,clamp(at+ivec2(i&1,i>>1),ivec2(0),sz-1),0);far=max(far,min(q.x,225.));if(q.x>225.)continue;
      vec3 m=vec3(q.yz,1.-abs(q.y)-abs(q.z));if(m.z<0.)m.xy=(1.-abs(m.yx))*sgn(m.xy);m=normalize(m);vec3 Y=from+normalize(X0-from)*q.x;float tt=length(Y-eye),f=tt*pix/max(abs(dot(m,rd)),.2);
      c+=(Y.y<.05&&m.y>.5?ground(Y,rd,tt):spot(Y,m,q.w,f))*exp(-tt*.013);}
    return vec4(film((c/float(m4)+air(rd,far))*GAIN),1.);}
  if(kind==2){float ax=abs(X0.x),in_=step(FIN,ax);vec3 X=X0-n*in_;float o=mix(.5,1.,smoothstep(0.,3.,X0.y))*mix(1.,.35+.65*smoothstep(FIN,FIN+1.3,ax),in_)*mix(.6,1.,smoothstep(PO,PO-2.,ax));
    vec3 c=con(X,n,fm)*fall(X,n,o)*mix(.35,1.,o);return vec4(seen(c,rd,t),1.);}
  float o=mix(.5,1.,smoothstep(0.,3.,X0.y));return vec4(seen(con(X0,n,fm)*fall(X0,n,o)*mix(.35,1.,o),rd,t),1.);}
// ---- how it comes: it's built round you. slabs slide in and slam shut, those behind you first and the last ones
// right before your eyes. light stands in the gaps till they close, and then the slabs give way to the hall ----
const float REACH=2., GRID=4., DUR=.085;
float soft(){return .0006;}
// the slab in this direction: where on it, when it sets off, which way it slides (how far across, 0 to 1)
void panel(vec3 d,out vec2 uv,out float at,out float s,out float id){vec3 a=abs(d),m;vec2 q;float f;if(a.x>a.y&&a.x>a.z){q=d.zy/a.x;f=d.x>0.?1.:2.;}else if(a.y>a.z){q=d.xz/a.y;f=d.y>0.?3.:4.;}else{q=d.xy/a.z;f=d.z>0.?5.:6.;}
  vec2 g=(q*.5+.5)*GRID,c=min(floor(g),GRID-1.);uv=g-c;vec2 z=(c+.5)/GRID*2.-1.;m=f<1.5?vec3(1.,z.y,z.x):f<2.5?vec3(-1.,z.y,z.x):f<3.5?vec3(z.x,1.,z.y):f<4.5?vec3(z.x,-1.,z.y):f<5.5?vec3(z,1.):vec3(z,-1.);
  id=h2(c+f*17.3);at=.035+.655*acos(clamp(-normalize(m).z,-1.,1.))/PI+.155*h2(c*1.7+f*5.9+2.);float w=floor(h2(c+f*3.1+7.)*4.);s=w<1.?uv.x:w<2.?1.-uv.x:w<3.?uv.y:1.-uv.y;}
float slid(float at){float p=clamp((V-at)/DUR,0.,1.);return p*p*(1.6-.6*p);}              // slow to start, and no slowing down
float wave(vec3 d){vec2 uv;float at,s,id;panel(d,uv,at,s,id);if(V<=at)return -1.;float p=slid(at);return p>=1.?.004+(V-at-DUR)*.5:(p-s)*.0625;}
void lip(float e,vec3 d,inout vec3 c,inout float al){if(VG<=0.&&V>.5)return;vec2 uv;float at,s,id;panel(d,uv,at,s,id);float p=V<=at?0.:slid(at),after=V-at-DUR;vec2 b2=min(uv,1.-uv);float b=min(b2.x,b2.y);vec3 H=hot();
  if(e<0.){
    // its place is marked out before it comes, and it throws its shadow ahead
    float mark=smoothstep(at-.055,at-.015,V)*smoothstep(.012,.006,b)*.55,sh=V>at?.62*exp(-(s-p)*5.5):0.;al=max(al,sh);vec3 l=H*(mark*.5+(V>at?exp(-(s-p)*34.)*1.1:0.));c=coded(lit(c)+film(l));al=max(al,min(.8,dot(film(l),vec3(.5))));return;}
  // the slab itself, raw, with the light of the gap still on its edges
  float gone_=1.-smoothstep(.006,max(.03,min(.15,.975-at-DUR)),after);if(gone_<=0.)return;
  vec2 u=uv*2.3+id*31.;float v=.16+.09*N(u*.9).r+.05*N(u*vec2(5.,.8)).r-.07*smoothstep(.45,.8,N(u*vec2(1.6,.2)+9.).r);vec2 h=abs(uv-.5)-.30;v*=1.-.6*smoothstep(.026,.018,length(h));v*=.9+.2*N(u*21.).b;
  float lit_=(.030+.035*E+.06*uv.y)*(.7+.6*id),slam=exp(-max(after,0.)*20.);vec3 f=vec3(v)*vec3(1.,.985,.96)*(mix(vec3(1),H,.35)*lit_*1.5+H*exp(-b*15.)*(.16+1.1*slam));
  f+=H*smoothstep(.010,.004,b)*slam*2.2;if(p<1.)f+=mix(H,vec3(1),.5)*exp(-abs(p-s)*60.)*1.6;f*=1.-.8*smoothstep(.010,.004,b)*(1.-slam);
  c=mix(c,coded(film(f*1.5)),gone_*al);}
