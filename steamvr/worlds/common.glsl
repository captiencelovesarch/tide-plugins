#version 330
#ifdef GL_ES
precision highp float;
#endif
const float PI = 3.14159265;
const float TILE = 16.;            // noise cells across the noise textures
float h1(float p){p=fract(p*.1031);p*=p+33.33;p*=p+p;return fract(p);}
float h2(vec2 p){vec3 q=fract(vec3(p.xyx)*.1031);q+=dot(q,q.yzx+33.33);return fract((q.x+q.y)*q.z);}
vec2 h22(vec2 p){vec3 q=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973));q+=dot(q,q.yzx+33.33);return fract((q.xx+q.yz)*q.zy);}
// half of all directions on one square, no seam and no pinched pole
vec3 hemi_dir(vec2 uv){vec2 q=uv*2.-1.;vec2 p=vec2(q.x+q.y,q.x-q.y)*.5;return normalize(vec3(p.x,1.-abs(p.x)-abs(p.y),p.y));}
vec2 hemi_uv(vec3 d){vec2 p=d.xz/(abs(d.x)+abs(d.y)+abs(d.z));return vec2(p.x+p.y,p.x-p.y)*.5+.5;}
