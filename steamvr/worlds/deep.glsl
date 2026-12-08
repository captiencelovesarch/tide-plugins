// the deep: a sea floor at night. jellyfish, some as big as houses, swim round you on the beat, and a ring of sparks
// runs out over the sand on each kick.
// a jellyfish isn't a picture. its bell is a ball cut off at the rim, its threads and arms are lines that hang, and
// where a look meets those is worked out, so they're as fine as the headset shows. each is spread over three windows
// at three depths, by how far off each bit of it is: your eyes put it together again
const float LEVEL=0., END=57., HOLD=END*.42, GAIN=1.; const bool SOLID=false;
const int MANY=10, SHAFTS=7; const float DEEP=.62;
uniform sampler2D netting;
uniform vec4 LS[SHAFTS];             // where each near shaft of light meets the sand, how wide it is, how bright
uniform vec4 J[MANY], JS[MANY];      // where each one is and how big. how far it's drawn together, its light, the way it leans
const vec3 SUN=vec3(.2556,.9563,-.1418);
vec3 sea(){return mix(C1*.6,vec3(.01,.12,.30),.72);}
vec3 water(vec3 d){vec3 w=sea();float up=d.y*.5+.5,sn=max(dot(d,SUN),0.);up*=up;vec3 c=w*mix(.020,.16,up*up)*(1.+.5*E);
  c+=mix(w,vec3(.6,.9,1.),.4)*(pow(sn,9.)*.09+pow(sn,80.)*.3)*(1.+.8*E+D);
  // the light comes down in shafts. these are the far ones
  vec3 X=vec3(.9661,-.2582,0.),Y=cross(SUN,X);vec2 n=normalize(vec2(dot(d,X),dot(d,Y))+1e-5);float r=acos(clamp(dot(d,SUN),-1.,1.)),s=N(n*2.4+vec2(T*.02,3.)).g*.6+N(n*6.5+vec2(-T*.035,8.)).g*.4;s=smoothstep(.34,.64,s);
  return c+mix(w,vec3(.5,.85,1.),.35)*s*exp(-r*1.35)*.13*smoothstep(-.35,.45,d.y)*(1.+.9*E+1.6*D);}
float netted(vec2 p){float a=texture(netting,p*.125+vec2(T*.011,T*.007)).r,b=texture(netting,p*.152-vec2(T*.009,-T*.012)+.31).g;return min(a,b)*2.4+a*b*1.2+pow(a,2.5)*.35;}
bool open(vec3 rd,float r){return rd.y>-.0004;}
vec3 above(vec3 rd){return water(rd);}
vec3 mirrored(vec3 rd,vec2 p,float t){return vec3(0);}
float gone(float r){return smoothstep(END*.96,END*.70,r);}
vec3 sand(vec2 q,vec3 rd,float t){float fm=t*pix/max(-rd.y,.06);vec3 w=sea();
  // dunes, the ripples a current leaves, and grain
  float h=N(q*.5).g,ph=q.x*27.+q.y*9.+N(q*.45+3.).g*13.,ra=exp(-fm*30.)*smoothstep(.30,.55,N(q*.19+7.).g);
  vec2 s=vec2(N((q+vec2(.06,0))*.5).g-h,N((q+vec2(0,.06))*.5).g-h)/.06*.42;float cr=sin(ph);s+=vec2(.949,.316)*(cr+.35*sin(2.*ph+.6))*.27*ra;
  vec4 gn=N(q*23.);s+=(gn.ba-.5)*.30*exp(-fm*150.);vec3 n=normalize(vec3(-s.x,1.,-s.y));
  vec3 al=mix(vec3(.27,.27,.26),vec3(.44,.41,.35),N(q*2.3).r)*(1.-.22*ra*smoothstep(.2,-1.,cos(ph)))*mix(1.,.72+.56*gn.g,exp(-fm*90.));
  float li=max(dot(n,SUN),0.);float pool=0.;for(int i=0;i<SHAFTS;i++){vec2 d=(q-LS[i].xy)/LS[i].z;pool+=LS[i].w*exp(-dot(d,d)*2.2);}
  vec3 c=al*(w*li*.62+w*.07)+al*netted(q*1.1)*li*mix(w,vec3(.35,.78,1.),.40)*(.40+1.5*pool)*(1.+E+D)+al*li*mix(w,vec3(.35,.78,1.),.4)*pool*.35;
  // what glows over it lights it
  vec3 p=vec3(q.x,0.,q.y);for(int i=0;i<7;i++){vec3 l=J[i].xyz-vec3(0.,J[i].w*.3,0.)-p;float d2=dot(l,l);c+=al*mix(C1,C2,.3)*max(dot(n,l)/sqrt(d2),0.)*J[i].w*J[i].w*.85/(d2+3.*J[i].w)*(.30+1.7*JS[i].y);}
  // sparks in the sand wake as the kick runs over them
  {float r=length(q),w0=front(r,7.5,.6)*exp(-r*.05);vec2 g=q*15.,i=floor(g),f=h22(i);float sz=.105+fm*9.,sp=smoothstep(sz,0.,length(fract(g)-.2-.6*f))*step(.72,h2(i+5.))*min(1.,.011/(sz*sz));c+=mix(C1,C2,.35)*w0*.06*(.4+1.2*gn.r)+mix(C1,C2,f.x)*w0*2.6*sp+mix(C1,C2,f.y)*sp*.03;}
  return c;}
vec4 surface(vec3 rd,vec2 p,float t){return vec4(mix(water(rd),sand(p,rd,t),exp(-t*.062)),1.);}
vec3 low(vec3 rd,vec2 p,float t,float r){return film(surface(rd,p,t).rgb);}
// ---- what swims ----
// how much of something this deep is for this window
float mine(float z,float lay){return lay>8.?1.:max(0.,1.-abs(clamp(z,-DEEP,DEEP)-lay)/DEEP);}
// a kick goes down it as light (the last four are all there's time for)
float lit_(float y){vec4 f=(y-.8+K[0]*2.6)*3.2;return 1.+2.3*dot(KS[0],exp(-f*f-K[0]*.8));}
float strand(float d,float w,float px){float k=w+px*.75;d/=k;return exp(-d*d)*w/k;}
vec4 jelly(int i,float lay,vec3 rd,float dist){vec3 at=J[i].xyz;float S=J[i].w,sq=JS[i].x,id=float(i)*2.7+1.,px=dist*pix/S;
  vec3 Y=normalize(vec3(JS[i].z,1.,JS[i].w)),Z=normalize(vec3(at.x,0.,at.z));Z=normalize(Z-Y*dot(Y,Z));vec3 X=cross(Y,Z),o=(eye-at)/S;o=vec3(dot(o,X),dot(o,Y),dot(o,Z));vec3 d=vec3(dot(rd,X),dot(rd,Y),dot(rd,Z));
  vec3 acc=vec3(0);float hide=0.,ht=.78+sq*.5,spin=id*1.3+T*.03,frim=1.-sq;
  // the bell: where the look goes in and where it comes out, through its skin and through a second one inside
  for(int s=0;s<4;s++){float way=s%2==0?-1.:1.,in_=s<2?1.:.80,y=0.,t=0.,m=0.;for(int k=0;k<3;k++){float f=(1.-sq*smoothstep(.5,-.35,y))*in_;vec3 r=vec3(f,ht*in_,f),a=o/r,b=d/r;float A=dot(b,b),B=dot(a,b);m=1.-dot(a,a)+B*B/A;t=(-B+way*sqrt(max(m,0.)/A))/A*1.;t=(-B+way*sqrt(max(m*A,0.)))/A;y=o.y+d.y*t;}
    if(m<-.12)continue;vec3 p=o+d*t;float z=mine(p.z,lay);if(z<=0.)continue;float an=atan(p.z,p.x)+spin,rr=length(p.xz);
    float lob=abs(sin(an*8.)),rim=-.12-.075*sqrt(lob)+.022*sin(an*3.+T*1.7+id);float there=smoothstep(-px-.004,px+.004,y-rim);if(there<=0.)continue;
    float out_=exp(min(m,0.)*55.),edge=.5/sqrt(max(m,0.)+.012)*.11*out_,g=lit_(y);
    if(s<2){// veins: from the middle out, and each forks on its way to the rim
      float u=an/(2.*PI)*16.,q=(fract(u)-.5)*2.*PI/16.*rr,v=strand(q,.0055,px)*smoothstep(.10,.3,rr);float fk=smoothstep(.42,.02,y),q2=(abs(fract(u)-.5)-.22*fk)*2.*PI/16.*rr;v+=strand(q2,.0045,px)*fk*.8;float q3=(abs(abs(fract(u)-.5)-.22)-.13*smoothstep(.16,-.1,y))*2.*PI/16.*rr;v+=strand(q3,.0035,px)*smoothstep(.18,.0,y)*.6;
      // freckles
      vec2 c=vec2(an/(2.*PI)*44.,y*13.),ci=floor(c),cf=h22(ci+id*7.);float fr=smoothstep(.20+px*9.,.05,length((fract(c)-.25-.5*cf)*vec2(rr*1.0,1.)))*step(.55,h2(ci+id))*smoothstep(.05,.5,y);
      float skin=.055+.055*N(vec2(an*2.546,y*3.)+id).r;vec3 cb=mix(C2,C1,smoothstep(.75,-.15,y));
      acc+=z*there*g*out_*(cb*(skin+edge*1.15+v*(.30+edge*1.2))+mix(C2,vec3(1),.35)*fr*.30);
      // the rim: a bright hem, and what glows there
      float e=y-rim;acc+=z*g*out_*mix(C1,vec3(1),.5)*(exp(-e/(.012+px))*.95+exp(-e/.06)*.30)*there*(.65+edge*2.);hide+=z*there*out_*(.07+edge*.5);}
    else{float ring=.5+.5*sin(y*62.+sq*9.);acc+=z*there*g*mix(C1,C2,.4)*(.022+edge*.24)*(.55+.45*ring)*out_;}}
  // the four rings on top of its stomach
  for(int k=0;k<4;k++){float a=float(k)*PI*.5+.5+spin;vec3 c=vec3(cos(a)*.31,.34*ht/.78,sin(a)*.31)*vec3(frim*.5+.5,1.,frim*.5+.5);float z=mine(c.z,lay);if(z<=0.)continue;vec3 r=vec3(.185,.13,.185),q=(o-c)/r,b=d/r;float bb=dot(q,b)/dot(b,b),m=length(q-b*bb);vec3 h=c+(q-b*bb)*r-c;float ga=atan(h.y*1.4,h.x),fz=N(vec2(ga*2.546,m*4.+float(k)*5.)).g,wb=.78+.10*sin(ga*7.+float(k)*2.1);
    acc+=z*mix(C2,vec3(1.,.84,.76),.38)*(exp(-abs(m-wb)*6.5)*(.12+.75*fz)+smoothstep(1.,.1,m)*.10)*lit_(.4);hide+=z*smoothstep(1.,.5,m)*.10;}
  // what hangs from it. each is a line; the look is followed to as deep as the line is at that height
  float y1=o.y+d.y*(-o.z/max(d.z,.05));if(y1<.35){
    vec2 sw0=vec2(T*.9+id,T*.72+id*2.);
    // arms: four frilled ribbons from the middle
    for(int k=0;k<4;k++){float a0=float(k)*PI*.5+spin+.9,zz=0.,dx=0.,dn=0.,t=0.;for(int q=0;q<3;q++){t=(zz-o.z)/max(d.z,.05);dn=.10-(o.y+d.y*t);float b=max(dn,0.),a=a0+b*1.25,R=.10+.07*b+.03*sin(b*5.-T*1.1+a0);vec2 c=vec2(cos(a),sin(a))*R+vec2(sin(sw0.x-b*1.5),cos(sw0.y-b*1.3))*.075*b*b/(.6+b);zz=c.y;dx=o.x+d.x*t-c.x;}
      if(dn<-.12||dn>2.05)continue;float z=mine(zz,lay);if(z<=0.)continue;float b=max(dn,0.),wd=mix(.135,.045,smoothstep(0.,1.9,b))*mix(.22,1.,smoothstep(-.12,.45,dn))*(1.+.25*sin(b*7.-T*1.3+a0*3.)),sd=sign(dx),u=dx/wd;
      // its edge is gathered: it runs in folds
      float fo=N(vec2(dn*8.5+a0*3.,sd*1.7+T*.12)).g-.43,ed=1.+fo*2.1,in_=smoothstep(ed+px/wd,ed-px/wd-.02,abs(u)),lace=N(vec2(u*1.6+sin(b*13.+a0)*.5,b*6.-T*.05)+a0*2.).r;lace=smoothstep(.36,.62,lace);
      float g=lit_(-b)*smoothstep(2.0,.5,b)*smoothstep(-.12,.05,dn);float hem=exp(-abs(abs(u)-ed)*wd/(.0055+px*.8));
      acc+=z*g*(mix(mix(C2,C1,.30),vec3(1),.16)*in_*(.06+.25*lace)+mix(mix(C2,C1,.2),vec3(1),.45)*hem*.42);hide+=z*in_*.06*smoothstep(2.,.5,b);}
    // threads from between the lobes of its rim
    for(int k=0;k<24;k++){float h=h1(float(k)*7.3+id),a=(float(k)+.35*(h-.5))/24.*2.*PI+spin,len=mix(.95,1.95,h1(float(k)*3.1+id*5.)),zz=sin(a)*.8,dx=0.,dn=0.,t=0.;
      for(int q=0;q<2;q++){t=(zz-o.z)/max(d.z,.05);dn=-.15-(o.y+d.y*t);float b=max(dn,0.);vec4 kf=(b-K[0]*2.1+.15)*3.4;float R=.955*frim*(1.-.10*b)+.05*dot(KS[0],exp(-kf*kf-K[0]*1.4))*min(b*3.,1.)+.032*sin(b*5.5+a*5.-T*1.9)*min(b,1.);vec2 c=vec2(cos(a),sin(a))*R+vec2(sin(sw0.x-b*1.5),cos(sw0.y-b*1.3))*.085*b*b/(.6+b)+vec2(sin(b*3.1+h*20.-T*1.2),cos(b*2.7+h*11.-T))*.035*b;zz=c.y;dx=o.x+d.x*t-c.x;}
      if(dn<-.03||dn>len)continue;float z=mine(zz,lay);if(z<=0.)continue;float b=max(dn,0.),fd=smoothstep(len,len*.3,b)*smoothstep(-.03,.02,dn),g=lit_(-b);float bead=.86+.14*sin(b*70.+h*9.)*smoothstep(.02,.005,px);
      acc+=z*fd*g*(mix(C1,vec3(1),.22)*strand(dx,.0052*(1.-.45*b/len),px)*.85*bead+C1*exp(-abs(dx)/.022)*.045);}}
  // the water round it glows
  {vec3 c=vec3(0.,.1,0.);float b=dot(c-o,d),q=length(o+d*b-c);acc+=mine(0.,lay)*mix(C1,C2,.35)*exp(-q*1.5)*.085*pow(max(1.-q/1.34,0.),1.5)*(1.+2.2*JS[i].y);}
  vec3 f=exp(-dist*vec3(.052,.037,.035))*(.80+.4*E+.9*D);return vec4(acc*f,min(hide,.6)*exp(-dist*.02));}
// specks in the water near you. they light up as a kick passes
vec4 specks(vec3 P,vec3 n,float t,vec2 uv){vec2 q=vec2(dot(P,cross(vec3(0,1,0),n)),P.y);float px=max(t*pix,fwidth(q.x)),a=0.;vec3 c=vec3(0);float w=.05+.05*E+2.0*front(length(P.xz),7.5,.9);
  for(int k=0;k<2;k++){float s=k==0?2.3:3.9;vec2 g=q*s+vec2(T*.05+sin(T*.21+q.y*.8)*.12,-T*.045*(1.+float(k)*.6)+sin(T*.17+q.x)*.1)*s*.5+float(k)*17.+n.xz*31.,i=floor(g),f=h22(i);float h=h2(i+9.);if(h<.42)continue;float r=mix(.0016,.0060,f.x*f.x*f.y)*(k==0?1.5:1.),l=length(fract(g)-.2-.6*f)/s;
    float k2=max(r,px*1.05),b=exp(-l*l/(k2*k2)*1.6)*min(1.,r*r/(k2*k2)*1.5+.18);c+=mix(sea()*3.+.12,C1*1.6+.35,clamp(w,0.,1.))*b*w*mix(.5,1.3,f.y);a+=b*.25;}
  float e=smoothstep(0.,.05,uv.x)*smoothstep(1.,.95,uv.x)*smoothstep(0.,.06,uv.y)*smoothstep(1.,.80,uv.y);return vec4(c*e,min(a,.5)*e*.6);}
// a shaft of light, near enough to have a place. it slants the way the light does: everything in it is told by where
// on the sand it would end up
vec4 shaft(int k,vec3 P,vec3 n,vec2 uv){vec3 r=cross(vec3(0,1,0),-n);float x=dot((P-SUN*(P.y/SUN.y)).xz-LS[k].xy,r.xz)/LS[k].z,i=float(k);
  float s=N(vec2(x*1.2+i*5.,T*.045+i)).g*.55+N(vec2(x*3.8+i*9.,T*.08)).g*.45;s=smoothstep(.28,.64,s)*exp(-x*x*2.6)*smoothstep(1.,.92,abs(uv.x*2.-1.));
  float v=smoothstep(0.,.10,uv.y)*smoothstep(1.,.62,uv.y)*mix(.30,1.,uv.y);return vec4(mix(sea()*1.4,vec3(.22,.62,1.),.38)*s*v*LS[k].w*.17*(1.+.9*E+1.8*D),0.);}
vec4 glow(int kind,vec3 P,vec3 n,vec3 rd,float t,vec2 uv){
  if(kind>=200)return shaft(kind-200,P,n,uv);if(kind>=100)return specks(P,n,t,uv);
  int l=kind%4;float e=smoothstep(0.,.07,uv.x)*smoothstep(1.,.93,uv.x)*smoothstep(0.,.05,uv.y)*smoothstep(1.,.95,uv.y);return jelly(kind/4,l==0?9.:float(l-2)*DEEP,rd,length(J[kind/4].xyz-eye))*e;}
// ---- how it comes: a jellyfish as big as a house comes down over you. its threads hang into your game first, then
// its rim goes past your eyes, and you're inside ----
const float REACH=.205;
float soft(){return .0018;}
float wave(vec3 d){float th=acos(clamp(d.y,-1.,1.)),a=atan(d.x,d.z),s=sin(th);
  return (mix(-1.32,PI+.20,min(V/.95,1.))-th+s*(.095*sqrt(abs(sin(a*7.)))-.05+.05*sin(a*3.+T*1.1)+.03*sin(a*2.-T*.7)))/(2.*PI);}
void lip(float e,vec3 d,inout vec3 c,inout float al){float on=1.-smoothstep(.86,.975,V);if(on<=0.||e>.21)return;float th=acos(clamp(d.y,-1.,1.)),a=atan(d.x,d.z),s=sin(th),px=pix;vec3 l=vec3(0);float g=.8+.5*E+.9*P+.5*D;
  if(e<0.){float o=-e*2.*PI;
    // threads: thin ones all round, and a few thick frilled ones
    float sw=(sin(o*3.1-T*1.3)*.07+sin(o*6.3-T*2.1)*.02)*min(o*2.,1.),dk=0.;
    for(int q=0;q<2;q++){float n=q==0?56.:14.,u=(a+sw)/(2.*PI)*n+(q==0?0.:.5),i0=floor(u);for(int k=-1;k<=1;k++){float i=i0+float(k),h=h1(mod(i,n)*7.7+float(q)*31.+3.),len=q==0?mix(.40,1.18,h*h):mix(.75,1.22,h);float x=(u-i-.5+(h-.5)*.5)*2.*PI/n-(sin(o*5.+h*20.-T*1.7)*.016+sin(o*11.+h*9.-T*2.3)*.006)*min(o*3.,1.);x*=max(s,.05);float f=smoothstep(len,len*.35,o)*on;
        if(q==0){l+=mix(C1,vec3(1),.25)*(strand(x,.0022,px)*1.0*(.75+.25*sin(o*120.+h*9.))+exp(-abs(x)/.011)*.085)*f;dk=max(dk,strand(x,.004,px)*f);}
        else{float wd=mix(.030,.008,o/len)*(1.+.3*sin(o*16.-T*1.5+h*9.)),fo=N(vec2(o*11.+h*40.,sign(x)*1.7+T*.15)).g-.43,ed=1.+fo*1.4,v=x/wd,in_=smoothstep(ed+.08,ed-.08,abs(v)),lace=smoothstep(.36,.62,N(vec2(v*1.5+h*9.,o*10.)).r);float fold=.5+.5*sin(v*5.+sin(o*21.+h*9.)*1.6);l+=(mix(C2,C1,.25)*in_*(.035+.20*lace*(.4+.6*fold))+mix(C2,vec3(1),.35)*exp(-abs(abs(v)-ed)*wd/(.0013+px))*.42)*f;dk=max(dk,in_*(.18+.22*lace)*f);}}}
    float gl=exp(-o*26.)*.55+exp(-o*5.)*.10;l+=mix(C1,vec3(1),.2)*gl*on;l*=g;float shade=.45*exp(-o*2.4)*on;al=max(al,1.-(1.-shade)*(1.-dk*.8));c=coded(film(l*1.4));al=max(al,min(.9,dot(film(l),vec3(.4))));return;}
  // inside: its skin over you, with the light in its veins, going as the rim goes down
  float i_=e*2.*PI,f=on*(1.-smoothstep(.05,1.25,i_)),u=a/(2.*PI)*28.,fk=smoothstep(.75,.1,i_),cw=2.*PI/28.*max(s,.04);float v=strand((fract(u)-.5)*cw,.0026,px)+strand((abs(fract(u)-.5)-.24*fk)*cw,.0022,px)*fk*.8+strand((abs(abs(fract(u)-.5)-.24)-.12*smoothstep(.3,.03,i_))*cw,.0016,px)*smoothstep(.34,.12,i_)*.6;
  vec2 ce=vec2(a/(2.*PI)*84.,th*13.),ci=floor(ce),cf=h22(mod(ci,84.)+5.);float fr=smoothstep(.15,.03,length((fract(ce)-.25-.5*cf)*vec2(max(s,.1),1.)))*step(.66,h2(mod(ci,84.)+2.))*mix(.3,1.,cf.x)*smoothstep(.12,.5,i_);
  float ring=.5+.5*sin(i_*64.+T*1.5);l=mix(C1,C2,.35*smoothstep(0.,.9,i_))*(.085+.014*ring*smoothstep(.1,.4,i_)+.05*N(vec2(a*2.546,th*3.)).g+v*.75)*f+mix(C2,vec3(1),.25)*fr*.20*f+mix(C1,vec3(1),.5)*(exp(-i_/.010)*1.5+exp(-i_/.07)*.40)*on;
  c=coded(lit(c)*(1.-.55*f)+film(l*g*1.2)*al);}
