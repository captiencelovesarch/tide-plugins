// the floor: where it really is, so steamvr works out what each eye sees of it. a few rounds of it,
// finer the nearer, each with a hole where the next one lies
in vec2 uv; out vec4 o;
uniform float size;               // metres across
uniform vec4 ring;                // it comes in between x and y metres from you, and goes out between z and w
void main(){vec2 p=(uv-.5)*size;float r0=length(p);
  // two rounds share the band where they meet, and melt into each other there. handing over at a line, it
  // showed as a circle round you that flickered (2026-12-06, in the headset)
  float ends=clamp((ring.w-r0)/(ring.w-ring.z),0.,1.),m=ends*(ring.y<=0.?1.:clamp((r0-ring.x)/(ring.y-ring.x),0.,1.));
  // (a pixel next to one that was skipped can't tell how fine to look things up, so it's skipped well clear)
  float clear=size*.004;if(r0>ring.w+clear||r0<ring.x-clear){o=vec4(0);return;}
  vec3 d=vec3(p.x,LEVEL,p.y)-eye;float t=length(d);vec3 rd=d/t;float e=V>=1.?1.:wave(rd);if(e<(SOLID?0.:-REACH)){o=vec4(0);return;}
  vec3 c=vec3(0);float al=1.;
  if(e>-soft()-.0005){vec4 s=surface(rd,p,t);if(s.a<0.){o=vec4(0);return;}c=film(s.rgb*GAIN);if(glass<1.)c+=film(mirrored(rd,p,t)*GAIN)*(1.-s.a)*(1.-glass);al=1.-(1.-s.a)*glass;}
  float cover=smoothstep(-soft(),soft(),e);c=coded(c*lamp)*cover;al*=cover;lip(e,rd,c,al);
  c+=(h2(gl_FragCoord.xy+fract(T)*61.)-.5)/200.*al;float g=gone(r0);
  // solid, the finer one fades out over the next, which is whole under it
  o=r0>ring.w||r0<ring.x?vec4(0):share(vec4(max(c,0.),al),m*g,ends*g);}
