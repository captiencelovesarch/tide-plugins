// something that glows in the water and lets light through, where it really is. steamvr lays it on what's behind it
// as light, so what this says is added, and a is how much it hides
in vec2 uv; out vec4 o;
uniform vec3 org, along, up, face;   // a corner of its window, the window's width and height from there
uniform int kind;                    // what it is (the world's file says)
void main(){vec3 P=org+uv.x*along+uv.y*up,d=P-eye;float t=length(d);vec3 rd=d/t;float on=V>=1.?1.:smoothstep(-.004,.05,wave(rd));if(on<=0.){o=vec4(0);return;}
  vec4 s=glow(kind,P,face,rd,t,uv)*on;vec3 l=1.-exp(-max(s.rgb,0.)*1.3*lamp);if(max(l.r,max(l.g,l.b))<.0002&&s.a<.004){o=vec4(0);return;}
  vec3 c=coded(l);c=max(c+(h2(gl_FragCoord.xy+fract(T)*61.)-.5)/170.*min(1.,30.*max(c.r,max(c.g,c.b))),0.);o=share(vec4(c,clamp(s.a,0.,.95)),1.,1.);}
