// totality: a black, still sea, and the sun just covered. every kick is a ring that starts at your feet and
// rolls to the horizon, and on the drop the corona opens
const float LEVEL=0., END=57., HOLD=END*.42, GAIN=1.;
const vec3 SUN=vec3(0.,.30,.95394); const float DISC=.215;
// far: how blurred (0 sharp). stars only where it's sharp
vec3 sky(vec3 d,float far){vec3 x=vec3(1,0,0),y=vec3(0.,.95394,-.30);vec2 q=vec2(dot(d,x),dot(d,y));float r=acos(clamp(dot(d,SUN),-1.,1.));vec2 n=normalize(q+1e-5);q=n*r;
  float k=max(r-DISC,0.);
  // the corona's streamers: noise read round a circle, so it runs outward and has no seam
  float s=N(n*2.1+vec2(T*.03,5.)).r*.6+N(n*6.5+vec2(-T*.05,k*1.5+9.)).r*.4;s=smoothstep(.40,.74,s);float low=smoothstep(-.01,.17,d.y);
  float b=.5+.4*E+.5*P+1.1*D;
  vec3 c=mix(C3*.045,vec3(.0015,.002,.005),pow(clamp(d.y*1.6,0.,1.),.5));
  float hz=exp(-abs(d.y)*7.)*(.35+.65*exp(-abs(d.x)*1.6)*smoothstep(-.35,.35,d.z));c+=mix(C2,C1,.75)*hz*.075*(.6+.6*E+.5*D);
  float cor=exp(-k*mix(26.,7.5,s))*(.16+1.1*s)*mix(.12,1.,low);
  c+=mix(C1,C2,smoothstep(0.,.5,k+.15*s))*cor*b*.95;
  c+=mix(C1,vec3(1),.65)*exp(-k*95.)*b*1.5;
  c+=C1*exp(-k*3.2)*.045*b;
  // the last bead of sun on the rim
  vec2 at=q-DISC*vec2(.64,.77);float bead=exp(-dot(at,at)*16000.)*(1.+2.2*P+3.*D)+exp(-length(at)*26.)*.10*(1.+3.*P+4.*D);
  float w=max(pix*.8,.0008)+far*.004,disc=smoothstep(DISC-w,DISC+w,r);
  if(far<.5)c+=stars(d)*(.75-far)*smoothstep(.02,.3,d.y)*(1.-smoothstep(.0,.9,cor*1.5));
  c=c*disc+vec3(1.,.93,.86)*bead*3.*smoothstep(DISC-.012,DISC+.002,r)+C1*.0025*(1.-disc);
  // a few thin clouds, low down
  if(d.y>.004){vec2 p=d.xz/(d.y+.05);float u=N(p*vec2(.27,.8)+vec2(T*.012,3.)).r;u=disc*smoothstep(.5,.86,u)*exp(-d.y*5.)*smoothstep(.0,.05,d.y);c=mix(c,mix(C3*.02,C1,.35*exp(-r*2.6))*(.3+.35*b),u*.75);}
  return c;}
const bool SOLID=false;
bool open(vec3 rd,float r){return rd.y>-.0004;}
vec3 above(vec3 rd){return sky(rd,0.);}
// the sea's own small swell, without the kicks. q: how much of it is left this far off
float swell(vec2 p,float q){return (N(p*1.7+T*.22).g-.43)*.018*q+(N(p*.28-T*.12).b-.5)*.11*q;}
vec3 lean(float h,float hx,float hy,float e,float t){vec3 n=normalize(vec3(h-hx,e,h-hy));return normalize(mix(vec3(0,1,0),n,exp(-t*.006)));}
vec3 still(vec2 p,float t,float e){float q=exp(-t*.012),h=swell(p,q);return lean(h,swell(p+vec2(e,0),q),swell(p+vec2(0,e),q),e,t);}
float gloss(vec3 rd,vec3 n){return mix(.035+.965*pow(1.-clamp(dot(-rd,n),0.,1.),5.),1.,.22);}
vec3 seen(vec3 rd,vec3 n,float far){vec3 r=reflect(rd,n);r.y=abs(r.y)+.002;return sky(normalize(r),far)*gloss(rd,n);}
vec3 mirrored(vec3 rd,vec2 p,float t){return seen(rd,still(p,t,.03+t*.0035),.35);}
// on the water itself: where a ring leans, it mirrors another bit of sky than the still sea does. that
// difference lies on the water, so the rings are where they roll
vec4 surface(vec3 rd,vec2 p,float t){float r=length(p),e=.03+t*.0035,A=.085*exp(-r*.018);vec3 c=C1*front(r,8.5,.5)*.018*exp(-r*.05);float a=0.;
  vec2 w=rings(r,8.5,1.5)*A;float g=w.x,steep=abs(w.y);vec2 up=w.y*e*p/max(r,.001);float gx=g+up.x,gy=g+up.y;
  if(steep>.002){float q=exp(-t*.012),h=swell(p,q)+g;vec3 n=lean(h,swell(p+vec2(e,0),q)+gx,swell(p+vec2(0,e),q)+gy,e,t);
    vec3 was=seen(rd,still(p,t,e),.35),is=seen(rd,n,.35);float k=smoothstep(.002,.012,steep);
    c+=max(is-was,0.)*k;a=k*clamp(dot(max(was-is,0.),vec3(1.))/(dot(was,vec3(1.))+.002),0.,.96);}
  float m=1.-exp(-t*.0035);m*=m;return vec4(mix(c,sky(normalize(vec3(rd.x,.004,rd.z)),1.),m),1.-(1.-a)*(1.-m));}
float gone(float r){return smoothstep(END*.96,END*.70,r);}
vec3 low(vec3 rd,vec2 p,float t,float r){float there=mix(smoothstep(END*.36,END*.42,r),1.-gone(r),glass);vec3 c=film(mirrored(rd,p,t)*GAIN);
  if(there>0.){vec4 s=surface(rd,p,t);c=mix(c,film(s.rgb*GAIN)+c*(1.-s.a),there);}return c;}
// ---- how it comes: an eclipse. a black sun stands in your game's sky, its corona streams out over it, and the
// night spreads from there till it's all round you ----
const float REACH=.30;
float soft(){return mix(.0016,.034,smoothstep(.27,.45,V));}       // the moon's rim is sharp, nightfall isn't
float streams(vec2 n){return smoothstep(.36,.74,N(n*2.1+vec2(T*.03,5.)).r*.6+N(n*6.5+vec2(-T*.05,9.)).r*.4);}
void round_(vec3 d,out float r,out vec2 n){r=acos(clamp(dot(d,SUN),-1.,1.));n=normalize(vec2(d.x,dot(d,vec3(0.,.95394,-.30)))+1e-5);}
float wave(vec3 d){float r;vec2 n;round_(d,r,n);float g=max(V-.27,0.)/.68,R=mix(-.20,DISC*1.015,smoothstep(0.,.20,V))+(PI+.55)*pow(g,1.55);
  // it runs ahead along the longest streamers, gently: only the widest of the noise
  return (R-r)/(2.*PI)+(smoothstep(.30,.70,textureLod(noise,(n*1.5+vec2(T*.03,5.))/TILE,4.5).r)-.4)*.075*smoothstep(0.,.3,g)*smoothstep(PI,PI*.8,r);}
void lip(float e,vec3 d,inout vec3 c,inout float al){if(VG<=0.||e>=.4)return;float r;vec2 n;round_(d,r,n);float s=streams(n),o=max(-e,0.)*2.*PI,in_=max(e,0.)*2.*PI,early=1.-smoothstep(.30,.60,V);
  // it gets dark before it
  float dk=(.30+.40*smoothstep(.22,.45,V))*exp(-o*mix(5.,2.2,smoothstep(.25,.6,V)))*smoothstep(.04,.22,V)*VG;al+=dk*(1.-al);
  float cor=exp(-o*mix(19.,3.6,s))*(.14+1.15*s)*exp(-in_*mix(3.2,9.,early))*mix(.62,1.,early),b=VG*(.75+.45*P+.4*D)*mix(.55,1.,early);
  vec3 l=mix(C1,C2,smoothstep(0.,.5,o+.15*s))*cor*.9+mix(C1,vec3(1),.65)*exp(-(o+in_)*mix(6.,75.,early))*1.3*early*early;l*=b*smoothstep(DISC-.004,DISC+.006,r+(e<0.?9.:0.));
  // as light: on top of whatever's there, and hiding hardly any of it
  c=coded(lit(c)+film(l));al=max(al,min(.85,dot(film(l),vec3(.45))));}
