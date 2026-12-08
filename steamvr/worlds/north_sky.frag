// the aurora over the whole sky, without its colours: r, g, b say how much of each of the cover's
// three colours is there, a says how far out it hangs (so a kick can run along it without a redraw)
in vec2 uv; out vec4 o; uniform sampler2D noise; uniform sampler2D before; uniform float T, seed, keep;
vec4 N(vec2 p){return textureLod(noise,p/TILE,0.);}
const int STEPS=56;
void main(){vec3 d=hemi_dir(uv);vec4 s=vec4(0);if(d.y<.012){o=s;return;}
  float j=fract(h2(gl_FragCoord.xy)+seed);
  for(int i=0;i<STEPS;i++){float f=(float(i)+j)/float(STEPS),h=.95+f*f*1.7+f*.35;vec2 p=d.xz/(d.y+.10)*h;vec2 w=p*.32+vec2(T*.018,-T*.012);
    w+=vec2(N(w*1.3+3.).g,N(w*1.1+9.+T*.02).g)*1.35;
    float n=N(w*1.25).b*.72+N(w*2.6+4.).a*.28,a=abs(n-.5)*2.,a2=abs(N(w*.9+5.3).a-.5)*2.;
    float sh=pow(max(1.-a,0.),30.)+.7*pow(max(1.-a2,0.),34.);if(sh<.0008)continue;
    float v=N(p*9.+w*3.).b;float st=.35+.95*v*v+.35*N(p*26.).a;float len=length(p);
    float e=sh*st*exp(-f*3.6)*smoothstep(0.,.06,f)*exp(-len*.10);
    float m2=smoothstep(.08,.6,f),m3=smoothstep(.45,1.,f);
    s+=vec4((1.-m3)*(1.-m2),(1.-m3)*m2,m3*1.6,len)*e;}
  float all=s.r+s.g+s.b/1.6;s.a=all>1e-5?s.a/all:0.;s.rgb*=54./float(STEPS)*.34*smoothstep(.015,.12,d.y);
  // it hangs almost still, so each new one leans on the last: the grain of so few steps averages out
  if(keep>0.){vec4 b=textureLod(before,uv,0.);float wa=dot(s.rgb,vec3(1))*(1.-keep),wb=dot(b.rgb,vec3(1))*keep;s=vec4(mix(s.rgb,b.rgb,keep),wa+wb>1e-6?(s.a*wa+b.a*wb)/(wa+wb):s.a);}
  o=s;}
