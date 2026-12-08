// something solid, where it really is: a pillar, a wall. what each eye sees of it is steamvr's business
in vec2 uv; out vec4 o;
uniform vec3 org, along, up, face;   // a corner of it, its width and its height from there, and which way it faces
uniform int kind;                    // what it is (the world's file says)
uniform sampler2D own;               // a picture only this one has
void main(){vec3 P=org+uv.x*along+uv.y*up,d=P-eye;float t=length(d);vec3 rd=d/t;float e=V>=1.?1.:wave(rd);if(e<0.){o=vec4(0);return;}
  vec4 s=solid(kind,P,face,rd,t,uv,own);if(s.a<=0.){o=vec4(0);return;}float al=1.;vec3 c=coded(s.rgb*lamp);lip(e,rd,c,al);
  c=max(c+(h2(gl_FragCoord.xy+fract(T)*61.)-.5)/200.,0.);o=s.a>=1.?vec4(c,1.):vec4(coded(lit(c)*s.a),s.a);}
