// the mountains all the way round, drawn once. x: direction, y: height above the horizon.
// r, g: the far range and its snow. b, a: the near one
in vec2 uv; out vec4 o; const float TOP=.24;
float vn(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);return mix(mix(h2(i),h2(i+vec2(1,0)),f.x),mix(h2(i+vec2(0,1)),h2(i+1.),f.x),f.y);}
float ridge(float a,float s){float h=0.,w=.5;a*=s;for(int i=0;i<6;i++){float n=abs(vn(vec2(a,s*3.+float(i)*7.))-.5)*2.;h+=w*(1.-n);a*=2.07;w*=.48;}return h;}
// the ridge is a line of noise, so its two ends don't meet: the last stretch fades over to the start's
float ring(float az,float off,float s){float w=smoothstep(PI-.5,PI,az);return mix(ridge(az+off,s),ridge(az-2.*PI+off,s),w);}
vec4 at(vec2 q){float az=(q.x*2.-1.)*PI,el=q.y*TOP;
  float m2=.035+.15*pow(ring(az,11.,3.),2.4)*(.6+.4*sin(az*2.+1.)),m1=.01+.10*pow(ring(az,4.,5.),2.2)*(.55+.45*sin(az*3.+4.));
  float s2=ring(az,el*2.3,17.)*.6+ring(az,-el*3.1,31.)*.4;float sn2=smoothstep(.62,.9,s2+.6*(el/m2)-.15);
  float s1=ring(az,el*3.,23.);float sn1=smoothstep(.75,1.,s1)*el/m1;
  return vec4(el<m2?1.:0.,el<m2?sn2:0.,el<m1?1.:0.,el<m1?sn1:0.);}
void main(){vec4 s=vec4(0);vec2 px=fwidth(uv);for(int y=0;y<4;y++)for(int x=0;x<4;x++)s+=at(uv+(vec2(x,y)-1.5)*.25*px);o=s/16.;}
