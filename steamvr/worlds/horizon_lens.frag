// where light goes round the hole, once for every direction near it. which 0: the bit of sky it sees in the
// end (as a direction, shorter the less of it gets through) and the ring of light round the edge. 1, 2: where
// it crosses the disc the first and the second time (x, z), how fast that comes at you, and whether it does.
// every crossing counts, also far outside the disc: then nothing jumps where there's something to see
in vec2 uv; out vec4 o; uniform float which;
mat2 rot(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
const vec3 HOLE=vec3(0.,11.,40.), FROM=vec3(0.,1.65,0.); const float SC=3.7, WIDE=1.2;
void main(){vec3 f=normalize(HOLE-FROM),x=normalize(cross(vec3(0,1,0),f)),y=cross(f,x);vec2 q=(uv*2.-1.)*WIDE;vec3 rd=normalize(f+q.x*x+q.y*y);
  vec3 p=(FROM-HOLE)/SC,v=rd;p.yz*=rot(.20);v.yz*=rot(.20);p.xy*=rot(.16);v.xy*=rot(.16);float tr=1.,gl=0.;vec3 hh=cross(p,v);float h2v=dot(hh,hh);p+=v*max(dot(-p,v)-16.,0.);
  vec4 a=vec4(0),b=vec4(0);int n=0;
  for(int i=0;i<420;i++){float r2=dot(p,p),r=sqrt(r2);if(r<1.){tr=0.;break;}if(r>24.&&dot(p,v)>0.)break;float dt=clamp(r*.030,.012,.40)*(abs(p.y)<.5?.7:1.);v+=-1.5*h2v*p/(r2*r2*r)*dt;vec3 z=p+v*dt;
    if(p.y*z.y<0.){vec3 c=mix(p,z,p.y/(p.y-z.y));vec4 k=vec4(c.xz,dot(normalize(cross(vec3(0,1,0),c)),-normalize(v)),1.);if(n==0)a=k;else if(n==1)b=k;n++;}
    gl+=exp(-abs(r-1.55)*7.)*dt;p=z;}
  v=normalize(v);v.xy*=rot(-.16);v.yz*=rot(-.20);o=which<.5?vec4(v*tr,gl):which<1.5?a:b;}
