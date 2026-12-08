// the noise everything else reads, tiling every 16 cells.
// r: five octaves, g: three octaves, b and a: single octaves
in vec2 uv; out vec4 o;
float hp(vec2 i,float n,float s){return h2(mod(i,n)+s);}
float vn(vec2 p,float n,float s){vec2 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
  return mix(mix(hp(i,n,s),hp(i+vec2(1,0),n,s),f.x),mix(hp(i+vec2(0,1),n,s),hp(i+1.,n,s),f.x),f.y);}
float oct(vec2 p,int k,float s){float a=.5,v=0.,n=TILE;for(int i=0;i<k;i++){v+=a*vn(p,n,s+float(i)*17.3);p*=2.;n*=2.;a*=.5;}return v;}
void main(){vec2 p=uv*TILE;o=vec4(oct(p,5,0.),oct(p,3,71.),vn(p,TILE,131.),vn(p,TILE,197.));}
