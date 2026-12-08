// event horizon: a glass ledge in front of a black hole. light goes round it, and the kick goes round with it
uniform sampler2D lens0, lens1, lens2;
const float LEVEL=0., EDGE=7.45, HOLD=5.6, GAIN=1.; const vec3 HOLE=vec3(0.,11.,40.), FROM=vec3(0.,1.65,0.); const float WIDE=1.2;
// what the disc looks like at a spot. it turns, the inside faster than the outside, so left alone it would
// wind itself up into nothing but rings: two of it, each starting over while the other shows
float swirl(vec2 x,float r,float t){float an=t*5.1/pow(r,1.5);float c=cos(an),s=sin(an);vec2 p=mat2(c,-s,s,c)*x,u=p/r;
  float n=N(p*1.1+vec2(r*1.9,3.)).r*.6+N(u*2.6+r*4.2).r*.5;float band=.55+.45*sin(r*9.+N(u*2.+7.).r*5.);return pow(clamp(n*1.25,0.,1.6),2.6)*mix(1.,band,.6);}
vec3 disc(vec4 hit){vec2 x=hit.xy/max(hit.w,.01);float r=length(x),d=smoothstep(2.55,3.2,r)*smoothstep(11.5,5.,r)*smoothstep(.6,.95,hit.w);if(d<=0.)return vec3(0);
  float u=fract(T/36.),w=abs(u*2.-1.);float em=mix(swirl(x,r,(u+.4)*36.),swirl(x,r,(fract(u+.5)+.4)*36.),w)*d*pow(3./r,1.9);
  float fr=0.;for(int j=0;j<2;j++){vec4 q=r-(2.6+K[j]*5.2);fr+=dot(KS[j],exp(-q*q*2.2-K[j]*.55));}
  float be=pow(clamp(1.+.52*hit.z/max(hit.w,.01)*pow(3./r,.5),.2,2.),3.2);      // brighter on the side that comes at you
  vec3 h=mix(mix(vec3(1.,.96,.9),C2,smoothstep(2.6,4.4,r)),C1,smoothstep(3.6,7.,r));h=mix(h,C3*1.3,smoothstep(7.,11.,r));return h*em*be*(1.6+1.4*E+3.4*fr+2.4*D);}
// the sky behind it all: stars, and a band of dust
vec3 dust(vec3 d,float st){vec3 c=st>0.?stars(d)*st:vec3(0);float b=N(d.xy*2.2+d.z*1.7+4.).r,b2=N(d.zx*2.8-d.y*2.+1.).r;float s=dot(d,vec3(.3672,.8918,-.2623))*2.6,m=exp(-s*s);
  c+=mix(C3,C1,b2)*pow(b,3.)*m*.20+C2*pow(b2,5.)*.10*m;return c*(1.-.6*smoothstep(.5,.75,b2)*m);}
vec3 seen(vec3 rd,float st){vec3 f=normalize(HOLE-FROM),x=normalize(cross(vec3(0,1,0),f)),y=cross(f,x);float z=dot(rd,f);if(z<.2)return dust(rd,st);
  vec2 q=vec2(dot(rd,x),dot(rd,y))/z/WIDE;float in1=smoothstep(1.,.72,length(q));if(in1<=0.)return dust(rd,st);
  q=q*.5+.5;vec4 a=texture(lens0,q);float tr=length(a.xyz);
  vec3 one=disc(texture(lens1,q)),two=disc(texture(lens2,q));float k=1.-clamp(dot(one,vec3(.30)),0.,.82);vec3 c=one+two*k;k*=1.-clamp(dot(two,vec3(.30)),0.,.82);
  c=(c+mix(C1,vec3(1.,.9,.8),.5)*a.w*.020*(1.+E+1.5*P))*in1;
  // into the hole nothing comes back, not even a direction
  float out1=mix(1.,smoothstep(.35,.98,tr),in1);return out1<=0.?c:c+dust(normalize(mix(rd,a.xyz/max(tr,.1),in1)),st)*out1*k;}
const bool SOLID=false;
bool open(vec3 rd,float r){return rd.y>-.0004||r>EDGE;}         // over the edge it goes on as far down as up
vec3 above(vec3 rd){return seen(rd,.8);}
// the ledge: how near a spot is to the lines between its panes
float panes(vec2 p){vec2 g=p*.62;const vec2 s=vec2(1.,1.7320508);vec2 a=mod(g,s)-s*.5,b=mod(g-s*.5,s)-s*.5,h=abs(dot(a,a)<dot(b,b)?a:b);return .5-max(dot(h,vec2(.5,.8660254)),h.x);}
float shine(vec3 rd){return .05+.95*pow(1.-clamp(-rd.y,0.,1.),5.);}
// in the glass and through it
vec3 mirrored(vec3 rd,vec2 p,float t){vec3 n=normalize(vec3((N(p*1.5).g-.43)*.012,1.,(N(p*1.5+4.).g-.43)*.012)),r=reflect(rd,n);r.y=abs(r.y)+.001;float f=shine(rd);
  return seen(normalize(r),.5)*mix(f,1.,.16)+dust(rd,.5)*.35*(1.-f);}
vec4 surface(vec3 rd,vec2 p,float t){float r=length(p),e=panes(p),w=max(fwidth(p.x),fwidth(p.y))*.62,fr=front(r,6.,.5);
  float line=smoothstep(.016+w,.010-min(w,.008),e)*min(1.,.016/(.5*w+.008)),glow=exp(-max(e,0.)*26.);
  vec3 c=mix(C1,C2,.3)*(line*(.030+.02*E+.62*fr)+glow*(.004+.085*fr))+C1*fr*.012;
  c+=mix(C1,vec3(1),.4)*exp(-abs(r-7.40)/max(.030,w*1.6))*(.28+.5*E+1.1*P);
  return vec4(c,clamp(line*.55,0.,1.));}
float gone(float r){float w=max(fwidth(r),.003);return smoothstep(EDGE+w,EDGE-w,r);}
vec3 low(vec3 rd,vec2 p,float t,float r){return film(mirrored(rd,p,t)*GAIN);}
// ---- how it comes: the hole opens ahead of you and winds itself round you, two glowing arms dragging what they
// pass over with them ----
const float REACH=.30;
float soft(){return .0022;}
// how far off its middle, how far round (as a direction, turned with the arms), and that round as an angle
void wound(vec3 d,out float r,out vec2 a,out float an,out float l){vec3 f=normalize(HOLE-FROM),x=normalize(cross(vec3(0,1,0),f)),y=cross(f,x);r=acos(clamp(dot(d,f),-1.,1.));l=log(r+.10);an=atan(dot(d,y),dot(d,x)+1e-6)+2.1*l-(V*4.2+T*.45);a=vec2(cos(an),sin(an));}
float wave(vec3 d){float r,an,l;vec2 a;wound(d,r,a,an,l);float g=V/.94,R=-.16+(PI+.95)*pow(g,1.7);
  return (R-r)/(2.*PI)+.092*sin(2.*an)*smoothstep(0.,.14,g)*smoothstep(PI,PI*.70,r)*smoothstep(0.,.55,r)+.020*(N(a*2.4+l*3.).r-.48)*smoothstep(0.,.2,g)*smoothstep(PI,PI*.8,r);}
void lip(float e,vec3 d,inout vec3 c,inout float al){if(VG<=0.||e>=.4)return;float r,an,l;vec2 a;wound(d,r,a,an,l);float o=max(-e,0.)*2.*PI,in_=max(e,0.)*2.*PI,st=N(a*3.1+l*vec2(5.5,2.)).r,fine=N(a*9.+l*vec2(16.,5.)).r;
  // what it drags along, as streaks of dark that lean the way it turns
  float dk=VG*(.20*exp(-o*1.6)+.62*exp(-o*2.1)*smoothstep(.42,.66,st*.7+fine*.3));al+=dk*(1.-al);
  // and its hot edge, like the disc itself
  float k=smoothstep(.34,.72,st*.65+fine*.35),em=exp(-o*mix(30.,6.5,k))*(.25+1.9*k*k)*exp(-in_*mix(24.,10.,k));vec3 h=mix(mix(vec3(1.,.96,.9),C2,smoothstep(0.,.05,o+in_)),C1,smoothstep(.03,.22,o+in_));
  vec3 q=film((h*em*1.25+mix(C1,vec3(1),.8)*exp(-(o+in_)*85.)*1.4)*VG*(.85+.5*P+.5*D));c=coded(lit(c)+q);al=max(al,min(.95,dot(q,vec3(.55))));}
