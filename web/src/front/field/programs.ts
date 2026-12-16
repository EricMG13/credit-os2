// The two programs: the 17,000 dots as points, then the symbol as dots of its own over one triangle.
// Both hash with unsigned integers (hash.ts), never `fract(sin(x))`.
// Colours as numbers: vec3(.45,.68,1.) is --dot, vec3(.016,.027,.075) is --navy and
// vec3(.961,.969,.984) is the Workspace's ground, which the sweep ends on.
export const DOT_VERTEX = `#version 300 es
precision highp float;
layout(location=0) in vec4 a;
layout(location=1) in float r;
layout(location=2) in vec4 b;
uniform vec2 R; uniform vec2 P; uniform float t, c, dpr, m; uniform vec4 A, B;
out float L;
out float W;
// A dot's light under a figure's settings k = (head, waves, speed, crest): beyond the head it is dim, and a
// wave of extra light runs along the phase. A phase below zero stands still.
vec2 light(vec4 p, vec4 k){
  if (p.w < 0.) return vec2(p.z*(.86 + .14*sin(t*.9 + r*40.)), 0.);
  float lit = mix(.2, 1., 1. - smoothstep(k.x, k.x + .02, p.w));
  float away = (fract(p.w*k.y - t*k.z) - .5)*7.;
  float crest = exp(-(away*away))*k.w*step(p.w, k.x + .02);
  return vec2(p.z*lit*(1. + crest*.5), crest);
}
void main(){
  // Each dot leaves for its place in the next figure a little after its neighbours, by its own hash r.
  float e = clamp(m*1.6 - .6*r, 0., 1.);
  e = e*e*(3. - 2.*e);
  vec2 p = mix(a.xy, b.xy, e);
  p += sin(e*3.14159)*vec2(sin(a.y*.011 + r*5. + t*.4), cos(a.x*.009 + r*4. - t*.3))*c*13.*(.35 + r);
  vec2 q = mix(light(a, A), light(b, B), e);
  L = q.x;
  W = q.y;
  vec2 d = p - P;
  L *= 1. + exp(-dot(d, d)/(c*c*240.))*.55;
  // A dot with no light is sent out of the clip volume; a point size of 0 is undefined.
  if (L < .004) { gl_Position = vec4(2., 2., 2., 1.); gl_PointSize = 1.; return; }
  gl_Position = vec4(p.x/R.x*2. - 1., 1. - p.y/R.y*2., 0., 1.);
  gl_PointSize = c*sqrt(clamp(L, 0., 1.25))*1.06*dpr;
}`;

export const DOT_FRAGMENT = `#version 300 es
precision mediump float;
in float L;
in float W;
out vec4 o;
void main(){
  float d = length(gl_PointCoord - .5);
  float a = 1. - smoothstep(.40, .5, d);
  vec3 k = mix(vec3(.45,.68,1.), vec3(.90,.96,1.), clamp(W*.8*smoothstep(.25,.8,L) + max(L - 1., 0.)*1.2, 0., 1.));
  o = vec4(k, 1.)*a*clamp(.35 + L*.75, 0., 1.);
}`;

// One triangle that covers the window.
export const SYMBOL_VERTEX = `#version 300 es
void main(){
  vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
  gl_Position = vec4(p*2. - 1., 0., 1.);
}`;

// Noise from a hash of whole numbers. A cell's two integer coordinates, negative ones included, are moved up
// by 2^30 so the unsigned value is the same on every card, then multiplied by two different odd numbers and
// combined with xor before the mix. `precision highp int` keeps the integers at 32 bits.
export const SYMBOL_FRAGMENT = `#version 300 es
precision highp float;
precision highp int;
uniform vec2 u_resolution; uniform vec2 u_mouse; uniform vec3 u_box;
uniform float u_settle, u_t, u_sweep, u_hero;
out vec4 o;
uint mix32(uint x){ x ^= x >> 16; x *= 0x7feb352du; x ^= x >> 15; x *= 0x846ca68bu; x ^= x >> 16; return x; }
float h(ivec2 cell){ uvec2 u = uvec2(cell + 1073741824); return float(mix32((u.x*73856093u) ^ (u.y*19349663u)) >> 8)/16777216.; }
float n(vec2 p){ vec2 f = fract(p); ivec2 i = ivec2(floor(p)); f = f*f*(3. - 2.*f);
  return mix(mix(h(i), h(i + ivec2(1,0)), f.x), mix(h(i + ivec2(0,1)), h(i + ivec2(1,1)), f.x), f.y); }
void main(){
  vec2 r = u_resolution; vec2 fc = gl_FragCoord.xy;
  float cell = r.y/150.; vec2 q = (floor(fc/cell) + .5)*cell;
  vec2 uv = vec2(q.x, r.y - q.y)/r.y; float s = u_box.z; vec2 p = (uv - u_box.xy)/s;
  float t = u_t;
  float d = max(max(-p.x, p.x - 1.), 0.); float away = smoothstep(0., 1.7, d);
  float S = smoothstep(0., 1., clamp(p.x, 0., 1.));
  vec3 bg = vec3(.016,.027,.075);
  float loose = away + u_settle*.9;
  float w = .0695*(1. + loose*2.1); w *= 1. + u_sweep*u_sweep*5.;
  float front = smoothstep(0., .22, u_sweep*(r.x/r.y + .5) - abs(uv.x - (u_box.x + s*.5))*.9);
  float aa = 1.5/(r.y*s*w);
  vec2 m = (u_mouse - u_box.xy)/s; float dx = (p.x - m.x)*1.7; float g = exp(-(dx*dx));
  float e = 2./(r.y*s); float ins = smoothstep(-e, e, p.x)*(1. - smoothstep(1. - e, 1. + e, p.x));
  float outside = mix(.42, .3, away)*(1. - smoothstep(r.x/r.y*.50, r.x/r.y*.66, uv.x)*.85);
  float tint = mix(outside, 1., max(ins, 0.));
  vec2 cc = fract(fc/cell) - .5; float dd = length(cc);
  float spread = 1. + u_sweep*.6;
  // Below this light, the fragment is outside even the softened edge of the dot.
  float edge = max(0., dd - .07)*2./spread;
  float minLight = max(.02, edge*edge);
  float lum = 0.;
  for(int i = 0; i < 3; i++){
    float fi = float(i);
    float c = i == 0 ? mix(.289,.070,S) : i == 1 ? .498 : mix(.927,.707,S);
    c += loose*(.20*sin(p.x*1.15 - t*.42 + fi*1.1) + .13*sin(p.x*2.3 + t*.31 + fi*2.2));
    c += away*g*(m.y - c)*.22;
    float v = (p.y - c)/w;
    float body = 1. - smoothstep(1. - aa - away*.45, 1. + aa, abs(v));
    // Filament and sheen can only reduce the band. Skip both noise calls when
    // even the brightest possible band could not change the fragment.
    float limit = mix(body*tint, body, front);
    if (limit < minLight || limit <= lum) continue;
    float flow = n(vec2(p.x*1.5 - t*.55, v*1.6 + fi*7.));
    float fil = .5 + .5*sin(v*(9. + 3.*fi) + flow*5. + p.x*.7);
    float a = body*mix(1., mix(.16, 1., pow(max(fil, 0.), 2.2)), clamp(loose*1.25, 0., 1.));
    a = mix(a*tint, body, front);
    if (a < minLight || a <= lum) continue;
    float sheen = smoothstep(.35, .95, n(vec2(p.x*.9 - t*.5 + fi*3., v*.35)));
    lum = max(lum, a*mix(.45 + .55*sheen, .72 + .28*sheen, ins));
  }
  float rad = .5*sqrt(clamp(lum, 0., 1.))*spread;
  float b = 1. - smoothstep(rad - .07, rad + .07, dd); float idle = 1. - smoothstep(.05, .12, dd);
  vec3 col = mix(bg, vec3(.45,.68,1.), max(b*step(.02, lum), idle*.16));
  col = mix(col, vec3(.961,.969,.984), smoothstep(.72, 1., u_sweep));
  col += (h(ivec2(fc)) - .5)*.012; o = vec4(col, 1.)*u_hero;
}`;
