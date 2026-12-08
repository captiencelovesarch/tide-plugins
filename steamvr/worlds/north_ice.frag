// the ice, drawn once: all of it round you, and once more, finer, for what's at your feet. r, g, b: how far the nearest crack is, in three
// depths (a distance stays sharp however close you get). a: air bubbles
in vec2 uv; out vec4 o; uniform sampler2D noise; uniform float SPAN;
float crk(vec2 p){p+=vec2(texture(noise,p*.7/TILE).g,texture(noise,(p*.7+7.)/TILE).g)*1.1;vec2 g=floor(p),f=fract(p);float a=9.,b=9.;
  for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 c=vec2(x,y),r=c+h22(g+c)-f;float d=dot(r,r);if(d<a){b=a;a=d;}else if(d<b)b=d;}return sqrt(b)-sqrt(a);}
void main(){vec2 p=(uv-.5)*SPAN;vec3 k;for(int i=0;i<3;i++)k[i]=crk(p*(.42+.22*float(i))+float(i)*13.);
  vec2 g=p*2.6,gi=floor(g),c=h22(gi);float b=length(fract(g)-.25-.5*c),r=.05+.14*c.x;
  o=vec4(k,(smoothstep(r,r-.03,b)*.35+smoothstep(.03,0.,abs(b-r))*.5)*step(.6,h2(gi+3.)));}
