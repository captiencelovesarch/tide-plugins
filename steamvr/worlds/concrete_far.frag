// what's beyond a far end of the hall, or above its beams: from where you stand, how far each thing is, which way
// it faces, and how shut in it is. traced once; the light on it changes, it doesn't
in vec2 uv; out vec4 o; uniform vec3 org, along, up;
const float W=13., Q=11.; const vec3 FROM=vec3(0.,1.7,0.);
float box(vec3 p,vec3 b){vec3 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.);}
float map(vec3 p){float d=p.y;vec3 q=p;float k=floor(q.z/Q+.5);q.z-=k*Q;q.x=abs(q.x);
  d=min(d,box(q-vec3(W,16.,0),vec3(2.3,18.,1.55)));d=min(d,box(q-vec3(W+6.5,16.,0),vec3(4.4,18.,.55)));d=min(d,(W+11.)-q.x);
  d=min(d,box(q-vec3(0,26.7,0),vec3(40.,2.6,1.0)));d=min(d,33.7-p.y);
  return min(d,max(abs(length(vec2(p.x,p.y-13.7))-8.6)-1.25,abs(p.z-58.)-2.2));}
vec3 nor(vec3 p){vec2 e=vec2(.004,-.004);return normalize(e.xyy*map(p+e.xyy)+e.yyx*map(p+e.yyx)+e.yxy*map(p+e.yxy)+e.xxx*map(p+e.xxx));}
float ao(vec3 p,vec3 n){float s=0.,w=1.;for(int i=1;i<6;i++){float h=.16*float(i*i)*.6;s+=(h-map(p+n*h))*w;w*=.55;}return clamp(1.-.62*s,0.,1.);}
void main(){vec3 P=org+uv.x*along+uv.y*up,rd=normalize(P-FROM);float t=length(P-FROM)-.02;for(int i=0;i<260;i++){float h=map(FROM+rd*t);if(h<.0010*t*.2||t>230.)break;t+=h*.9;}
  if(t>225.){o=vec4(230.,0.,0.,1.);return;}vec3 p=FROM+rd*t,n=nor(p);vec3 m=n/(abs(n.x)+abs(n.y)+abs(n.z));vec2 q=m.z>=0.?m.xy:(1.-abs(m.yx))*vec2(m.x<0.?-1.:1.,m.y<0.?-1.:1.);o=vec4(t,q,ao(p,n));}
