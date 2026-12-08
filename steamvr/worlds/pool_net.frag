// the net of light that water throws on what's under it, drawn once and tiling: two of them, which slide over
// each other later. bright where no cell's middle is near
in vec2 uv; out vec4 o; const float CELLS=8.;
float net(vec2 p,float s){float m=9.;vec2 g=floor(p),f=fract(p);for(int y=-1;y<=1;y++)for(int x=-1;x<=1;x++){vec2 c=vec2(x,y),i=mod(g+c,CELLS);vec2 r=c+.12+.76*h22(i+s)-f;m=min(m,dot(r,r));}return pow(clamp(m*1.25,0.,1.),2.2);}
// bent a little, so its lines aren't straight
void main(){vec2 p=uv*CELLS;vec2 w=vec2(sin(p.y*PI*.5)+.5*sin(p.y*PI*1.25+p.x*PI*.5),cos(p.x*PI*.5)+.5*cos(p.x*PI*1.25-p.y*PI*.5))*.16;o=vec4(net(p+w,0.),net(p-w.yx+3.7,41.),0.,1.);}
