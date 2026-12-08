// a far wall: the sky, the floor where it's too far off to be a floor, and under you what's mirrored in
// it. it hangs so far out that both eyes share it
in vec2 uv; out vec4 o;
uniform mat3 look;                // the wall's own frame to the world
uniform float lap;                // how far a wall runs on past its edge, over the next one
void main(){vec2 q=uv*2.-1.;vec3 rd=normalize(look*vec3(q*lap,-1.));float e=V>=1.?1.:wave(rd);if(e<-REACH){o=vec4(0);return;}
  vec3 c=vec3(0);float mine=1.;bool sees=e>-soft()-.0005;
  float t=rd.y<-.0004?eye.y/-rd.y:4000.;vec2 p=eye.xz+rd.xz*t;float r=length(p);
  if(open(rd,r)){if(sees)c=film(above(rd));}
  else{if(V<.96){if(r<HOLD){o=vec4(0);return;}mine=1.-gone(r);}      // the floor has the rest, and the wave on it
    if(sees)c=low(rd,p,t,r);}
  float al=SOLID&&e>=0.?1.:smoothstep(-soft(),soft(),e);c=coded(c*lamp)*al;lip(e,rd,c,al);
  c+=(h2(gl_FragCoord.xy+fract(T)*61.)-.5)/200.*al;
  // a wall runs on behind the next. steamvr doesn't show it there, unless it's the first of the two it draws and
  // see-through: so then it ends where they meet, half a pixel on
  float h=max(fwidth(q.x),fwidth(q.y))*lap*.5;if(al<.998&&max(abs(q.x),abs(q.y))*lap>1.+h){o=vec4(0);return;}
  o=share(vec4(max(c,0.),al),mine,1.);}
