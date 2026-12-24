// Scene 3D : l'horloge accrochee au mur d'un salon, l'heure en lettres allumees et la vue eclatee.
// Le modele vient de `qlockmech site`. Repere : metres, origine au centre de l'horloge sur le mur,
// X a droite, Y vers le haut, Z vers la piece.
import {
  AdditiveBlending, BufferAttribute, BufferGeometry, CanvasTexture, Color, CustomToneMapping, EquirectangularReflectionMapping,
  GLTFLoader, Group, HDRLoader, LinearFilter, LinearMipmapLinearFilter, Mesh, MeshBasicMaterial, MeshStandardMaterial,
  PerspectiveCamera, PlaneGeometry, PMREMGenerator, Scene, ShaderChunk, ShaderMaterial, SRGBColorSpace, Vector3, Vector4,
  WebGLRenderer,
} from './vendor/three.min.js';

const RAD = Math.PI / 180;
const FOV = 24;
const WALL_END = 0.36;                                     // le mur s'arrete a droite de l'horloge, la piece continue
const LIGHT = { x: -1.5, y: 1.15, z: 4.0, w: 0.55, h: 0.8 };  // fenetre derriere le visiteur : centre et demi-cotes
const STRIP = { yaw0: -150, yaw1: 100, tan: 1.1 };         // cadrage de salon.webp (site/outils/decor.py)
const ROOM_ZOOM = 3;                                       // la photo est "reculee" : trois fois plus de piece dans le cadre
export const WHITE = 'fff8ee';                             // reglage de couleur qui donne a l'heure son blanc chaud, une fois passe par setLight

// Meme courbe que l'arriere-plan (decor.py) : horloge et piece sortent du meme "appareil photo".
ShaderChunk.tonemapping_pars_fragment = ShaderChunk.tonemapping_pars_fragment.replace(
  /vec3 CustomToneMapping\(\s*vec3 color\s*\)\s*\{[^}]*\}/,
  `vec3 CustomToneMapping( vec3 color ) {
    color *= toneMappingExposure;
    return saturate( color * ( 2.51 * color + 0.03 ) / ( color * ( 2.43 * color + 0.59 ) + 0.14 ) );
  }`);

// lumiere de chaque lettre, rangee par rangee, puis de chaque point des minutes
const LAMPS = /* glsl */`
uniform vec4 uGrid;             // centre de la 1re lettre, pas en x et en y
uniform vec3 uLight[114];
vec3 lamp(float id) {
  int i = int(id + .5);
  return i < 114 ? uLight[i] : vec3(0.);
}
float corner(vec2 p) { return p.y > 0. ? 110. + step(0., p.x) : 113. - step(0., p.x); }
`;

// ---------------------------------------------------------------- ombres
// Toutes les pieces sont des plaques carrees, centrees et paralleles : l'ombre ambiante et l'ombre
// douce de la fenetre ont une formule exacte, sans carte d'ombre.
const SHADE = /* glsl */`
#define PLATES 7
uniform vec4 uPlate[PLATES];    // de la facade au mur : z arriere, z avant, demi-cote, demi-cote du vide (cadre)
uniform float uSolid[PLATES];   // 1 = opaque, 0 = effacee
uniform vec4 uRing;             // support mural, toujours contre le mur : centre en y, epaisseur, demi-cote, demi-cote du vide
uniform vec3 uKey;
uniform float uSheen;           // renfort des reflets
uniform float uSpread;          // 0 = fermee, 1 = eclatee
centroid varying vec3 vW, vN;   // au bord d'une piece, valeur prise sur elle et non extrapolee au-dela
varying float vCell;

float quarter(float a, float b) {
  float x = sqrt(1. + a * a), y = sqrt(1. + b * b);
  return a / x * atan(b / x) + b / y * atan(a / y);
}
// part du demi-espace cachee par un carre parallele de demi-cote s, a la distance g
float hides(vec2 p, float s, float g) {
  vec2 a = (s - p) / g, b = (s + p) / g;
  return (quarter(a.x, a.y) + quarter(a.x, b.y) + quarter(b.x, a.y) + quarter(b.x, b.y)) / 6.2831853;
}
float openSky(vec3 p, float side) {
  float left = 1., s = 0., d = 0., ring = 0.;
  for (int k = 0; k < PLATES; k++) {                       // la plaque la plus proche d'abord ; la suivante compte des qu'elle s'efface
    int j = side > 0. ? PLATES - 1 - k : k;
    float g = side > 0. ? uPlate[j].x - p.z : p.z - uPlate[j].y, w = j == CADRE || g < 2e-5 ? 0. : left * uSolid[j];
    s += w * uPlate[j].z;
    d += w * g;
    left -= w;
  }
  vec4 c = uPlate[CADRE];
  float g = side > 0. ? c.x - p.z : p.z - c.y;
  if (g > 2e-5) ring = uSolid[CADRE] * (hides(p.xy, c.z, g) - hides(p.xy, c.w, g));
  float w = 1. - left;
  return (w > .001 ? 1. - w * hides(p.xy, s / w, d / w) : 1.) * (1. - ring);
}
float overlap(float c, float h, float s) { return max(min(c + h, s) - max(c - h, -s), 0.) / (2. * h); }
float window(vec3 p) {
  float v = 1.;
  for (int k = 0; k < PLATES; k++) {
    float g = uPlate[k].x - p.z;
    if (g < 2e-5) continue;
    float t = g / (LZ - p.z);
    vec2 c = mix(p.xy, vec2(LX, LY), t), h = vec2(LW, LH) * t;
    float cover = overlap(c.x, h.x, uPlate[k].z) * overlap(c.y, h.y, uPlate[k].z);
    if (uPlate[k].w > 0.) cover -= overlap(c.x, h.x, uPlate[k].w) * overlap(c.y, h.y, uPlate[k].w);
    v *= 1. - uSolid[k] * cover;
  }
#ifdef WALL
  float t = uRing.y / LZ;
  vec2 c = mix(p.xy, vec2(LX, LY), t) - vec2(0., uRing.x), h = vec2(LW, LH) * t;
  v *= 1. - overlap(c.x, h.x, uRing.z) * overlap(c.y, h.y, uRing.z) + overlap(c.x, h.x, uRing.w) * overlap(c.y, h.y, uRing.w);
#endif
  return v;
}
float nearFilm() { float g = (uPlate[FACADE].x - uPlate[FILM].y) / .0125; return 1. / (1. + g * g); }   // lumiere du film recue par la facade
float wellView(float d, float r) { float q = max(d, 0.) / r; return (q * q + 2.) / sqrt(q * q + 4.) - q; }
float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f *= f * (3. - 2. * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
`;

const LIGHT_AND_SHADE = /* glsl */`
{
#ifdef WELLS                      // paroi d'un puits : la lumiere entre par ses deux bouts
  float r = vCell < 109.5 ? .0125 : .006;
  float ao = wellView(uPlate[BLOC].y - vW.z, r) * openSky(vec3(vW.xy, uPlate[BLOC].y), 1.)
    + wellView(vW.z - uPlate[BLOC].x, r) * openSky(vec3(vW.xy, uPlate[BLOC].x), -1.) * .5;
#else
  float side = vN.z, ao = openSky(vW, side) * (side < 0. ? .55 : 1.);
  if (abs(side) < .5) ao = dot(vW.xy, vN.xy) > 0. ? .9 - .45 * exp(-vW.z / .02) : .4;
#ifdef WALL
  vec2 q = vW.xy - vec2(0., uRing.x);
  ao *= 1. - hides(q, uRing.z, uRing.y) + hides(q, uRing.w, uRing.y);
#endif
#ifdef DIFFUSER                   // le film au fond des lettres : ce que leur trait laisse voir du ciel
  float g = uPlate[FACADE].y - vW.z;
  ao = max(ao, uSolid[FACADE] * SLOT / sqrt(SLOT * SLOT + g * g));
#endif
#endif
  reflectedLight.indirectDiffuse *= ao;
  reflectedLight.indirectSpecular *= mix(ao, 1., .15) * uSheen;
  vec3 toLight = vec3(LX, LY, LZ) - vW;
  float facing = dot(vN, normalize(toLight));
  if (facing > 0.) reflectedLight.directDiffuse += material.diffuseColor * uKey * facing * window(vW) * LZ * LZ / dot(toLight, toLight);
}
`;

const V_COMMON = `#include <common>
#ifdef CELLS
attribute float _cell;
#endif
centroid varying vec3 vW, vN;
varying float vCell;`;
const V_BEGIN = `#include <begin_vertex>
vW = (modelMatrix * vec4(position, 1.)).xyz;
vN = normal;
#ifdef CELLS
vCell = _cell;
#else
vCell = 255.;
#endif`;

// ---------------------------------------------------------------- matieres
// `hook` corrige la teinte (diffuseColor), `glow` la lumiere emise (totalEmissiveRadiance, qui vaut `shine`
// au depart). Deux matieres au meme code partagent le meme programme : a la premiere visite,
// c'est la compilation des programmes qui fait attendre. MDF : bois brut, chants brunis par le laser.
const MDF = /* glsl */`
  float cut = 1. - smoothstep(.5, .8, abs(vN.z));
  float fib = noise(vW.xy * 900.) * .5 + noise(vW.yx * vec2(260., 330.)) * .5;
  diffuseColor.rgb *= mix(.93 + .14 * fib, .42, cut);`;
const WELL = /* glsl */`
  float r = vCell < 109.5 ? .0125 : .006, h = (vW.z - uPlate[BLOC].x) / r + .12, q = 1. + h * h;
  totalEmissiveRadiance *= diffuseColor.rgb * lamp(vCell) * (.3 + 5.5 * h / (q * q)) * mix(1., .55, uSpread);`;
const LIT = 'totalEmissiveRadiance *= lamp(vCell);';
// Les lettres sont des trous : on voit le film au fond et, de cote, leur tranche. Elle s'assombrit en profondeur, et le
// film l'eclaire tant que la facade est pres de lui.
const RISE = '(vW.z - uPlate[FACADE].x) / (uPlate[FACADE].y - uPlate[FACADE].x)';
const EDGE = `diffuseColor.rgb *= mix(.4, 1., ${RISE});`;
const EDGE_LIT = `totalEmissiveRadiance *= lamp(vCell) * nearFilm() * mix(.3, .05, ${RISE});`;
// support mural : l'ombre au fond des allegements et du passage de cable
const RECESS = /* glsl */`
  float h = uRing.y - vW.z, x = abs(vW.x);
  if (vN.z > .5 && h > 1e-4) {
    vec2 d = x < RECESS ? vec2(NOTCH - x, NOTCH + x) : vec2(x - RECESS, uRing.w - x);
    d = .5 + .5 * d / sqrt(d * d + h * h);
    diffuseColor.rgb *= d.x * d.y;
  }`;
// turn, tilt : la partie du salon qui s'y reflete (degres) ; sheen : la photo ecrete les fenetres, bien plus vives en vrai.
const LOOKS = {
  pmma: { color: 0x050505, rough: 0.05, turn: 90 },
  lettres: { color: 0x6a6966, rough: 0.9, hook: EDGE, shine: 5, glow: EDGE_LIT },
  film: { color: 0xe9e8e4, rough: 0.55, diffuser: true, shine: 5, glow: /* glsl */`
    vec2 g = (vW.xy - uGrid.xy) / uGrid.zw, n = clamp(floor(g + .5), vec2(0.), vec2(10., 9.));
    float d = length((g - n) * uGrid.zw), id = n.y * 11. + n.x, m = length(abs(vW.xy) - MINUTE) * 2.1;   // puits des minutes, 2,1 fois plus petits
    if (m < .03) { d = m; id = corner(vW.xy); }
    totalEmissiveRadiance *= lamp(id) * mix(1., .3, uSpread) * (1. - smoothstep(mix(.011, .003, uSpread), .0135, d));` },
  mdf: { color: 0xb79d7d, rough: 0.85, hook: MDF },
  laque: { color: 0xefefed, rough: 0.1, turn: 35, tilt: 18, sheen: 4 },
  puits: { color: 0xefefed, rough: 0.5, wells: true, shine: 1, glow: WELL },
  carte: { color: 0xffffff, rough: 0.32, board: true },
  led: { color: 0xf2f1ec, rough: 0.5 },
  fenetres: { color: 0xc9bf9a, rough: 0.3, shine: 14, glow: LIT },
  acier: { color: 0xb9bcc0, rough: 0.32, metal: 1 },
  nickel: { color: 0xc9c7c2, rough: 0.2, metal: 1 },
  laiton: { color: 0xb9bcc0, rough: 0.35, metal: 1 },
  noir: { color: 0x17181a, rough: 0.5 },
  blanc: { color: 0xe6e5e1, rough: 0.6, hook: RECESS },
};

export async function createScene(canvas, data, base) {
  const renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
  renderer.toneMapping = CustomToneMapping;
  renderer.toneMappingExposure = 0.74;
  const scene = new Scene();
  const camera = new PerspectiveCamera(FOV, 1, 0.05, 30);

  // images decodees hors du fil principal ; la premiere ligne est le haut (v vers le bas)
  const texture = async (name) => {
    const t = new CanvasTexture(await createImageBitmap(await (await fetch(base + name)).blob()));
    t.colorSpace = SRGBColorSpace;
    t.flipY = false;
    return t;
  };
  const [gltf, hdr, room, face, back] = await Promise.all([
    new GLTFLoader().loadAsync(base + 'horloge.glb'), new HDRLoader().loadAsync(base + 'salon.hdr'),
    texture('salon.webp'), texture('carte_face.webp'), texture('carte_dos.webp'),
  ]);
  hdr.mapping = EquirectangularReflectionMapping;
  const pmrem = new PMREMGenerator(renderer);
  scene.environment = pmrem.fromEquirectangular(hdr).texture;
  hdr.dispose();
  pmrem.dispose();
  const maxAniso = renderer.capabilities.getMaxAnisotropy();
  for (const t of [face, back]) {
    t.anisotropy = Math.min(8, maxAniso);
    t.minFilter = LinearMipmapLinearFilter;
  }
  room.generateMipmaps = false;
  room.minFilter = LinearFilter;

  // -------------------------------------------------------------- valeurs partagees par les matieres
  const order = data.layers.map((l) => l.id);
  const plates = data.layers.filter((l) => l.half && l.id !== 'support'), support = data.layers.find((l) => l.id === 'support');
  const U = {
    uPlate: { value: plates.map((l) => new Vector4(l.back, l.front, l.half, l.hole || 0)) },
    uSolid: { value: plates.map(() => 1) },
    uRing: { value: new Vector4(support.y, support.front, support.half, support.hole) },
    uGrid: { value: new Vector4(data.cells[0][0], data.cells[0][1], data.cells[1][0] - data.cells[0][0], data.cells[11][1] - data.cells[0][1]) },
    uLight: { value: new Float32Array(342) },
    uKey: { value: new Color(1.0, 0.99, 0.97).multiplyScalar(0.7) },
    uSpread: { value: 0 },
    uFace: { value: face },
    uBack: { value: back },
  };
  const plate = (id) => plates.findIndex((l) => l.id === id);
  const defines = { FACADE: plate('facade'), FILM: plate('film'), BLOC: plate('bloc'), CADRE: plate('cadre'), CARTE: plate('carte'), MINUTE: Math.abs(data.cells[110][0]).toFixed(5), SLOT: '.001', RECESS: support.recess.toFixed(5), NOTCH: support.notch.toFixed(5), LX: LIGHT.x.toFixed(4), LY: LIGHT.y.toFixed(4), LZ: LIGHT.z.toFixed(4), LW: LIGHT.w.toFixed(4), LH: LIGHT.h.toFixed(4) };

  // Les pieces de l'horloge (`cells`) sont toujours dessinees par transparence : un fondu ne change pas de programme.
  function material(look, cells) {
    const m = new MeshStandardMaterial({ color: look.color, roughness: look.rough, metalness: look.metal || 0, dithering: !!look.dither, transparent: cells });
    if (look.turn !== undefined) {
      m.envMap = scene.environment;
      m.envMapRotation.set((look.tilt || 0) * RAD, look.turn * RAD, 0);
    }
    Object.assign(m.defines, defines, cells ? { CELLS: 1 } : { WALL: 1 }, look.wells ? { WELLS: 1 } : {}, look.diffuser ? { DIFFUSER: 1 } : {});
    if (look.shine) m.emissive.setScalar(look.shine);
    m.customProgramCacheKey = () => [look.hook, look.glow, look.wells, look.board, cells].join();
    m.onBeforeCompile = (s) => {
      Object.assign(s.uniforms, U, { uSheen: { value: look.sheen || 1 } });
      s.vertexShader = s.vertexShader.replace('#include <common>', V_COMMON).replace('#include <begin_vertex>', V_BEGIN);
      const swap = (what, by) => {
        s.fragmentShader = s.fragmentShader.replace(what, by);
      };
      swap('#include <common>', '#include <common>\n' + LAMPS + SHADE + (look.board ? 'uniform sampler2D uFace, uBack;' : ''));
      let hook = look.hook || '';
      if (look.board) hook = `
        vec2 uv = vec2(vW.x, -vW.y) / (2. * uPlate[CARTE].z) + .5;
        vec3 fr4 = vec3(.32, .30, .16);
        diffuseColor.rgb = vN.z > .5 ? texture2D(uFace, uv).rgb : vN.z < -.5 ? texture2D(uBack, vec2(1. - uv.x, uv.y)).rgb : fr4;`;
      swap('#include <color_fragment>', '#include <color_fragment>\n{' + hook + '}');
      if (look.glow) swap('#include <emissivemap_fragment>', '#include <emissivemap_fragment>\n{' + look.glow + '}');
      // dans un puits, la lumiere entre par l'ouverture : on eclaire la paroi comme une face avant
      if (look.wells) swap('#include <lights_fragment_maps>', ShaderChunk.lights_fragment_maps.replace(
        'getIBLIrradiance( geometryNormal )', 'getIBLIrradiance( normalize((viewMatrix * vec4(0., 0., 1., 0.)).xyz) )'));
      swap('#include <aomap_fragment>', LIGHT_AND_SHADE);
    };
    return m;
  }

  // -------------------------------------------------------------- horloge
  // Une piece qui s'efface est d'abord dessinee sans couleur (`veil`) : seule sa surface visible se fond avec ce
  // qui est derriere, pas ses faces cachees. Les pieces se dessinent du mur vers la facade.
  const pieces = Object.fromEntries(order.map((id, k) => [id, { group: new Group(), rank: 100 + 10 * (order.length - k), looks: {}, veils: [] }]));
  const veil = new MeshBasicMaterial({ transparent: true, colorWrite: false, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 });
  for (const node of [...gltf.scene.children]) {
    const { layer, mat } = node.userData, { group, rank, looks, veils } = pieces[layer], first = node.clone();
    node.material = looks[mat] ||= material(LOOKS[mat], true);
    node.renderOrder = rank + 1;
    first.material = veil;
    first.renderOrder = rank;
    veils.push(first);
    group.add(first, node);
  }
  for (const { group } of Object.values(pieces)) scene.add(group);

  // -------------------------------------------------------------- mur : plan et angle arrondi
  {
    const pos = [], nor = [], idx = [], R = 0.006, far = -7, H = 3;
    const column = (x, z, nx, nz) => {
      pos.push(x, -H, z, x, H, z);
      nor.push(nx, 0, nz, nx, 0, nz);
    };
    column(far, 0, 0, 1);
    for (let i = 0; i <= 8; i++) {
      const a = (i / 8) * (Math.PI / 2);
      column(WALL_END - R + R * Math.sin(a), R * Math.cos(a) - R, Math.sin(a), Math.cos(a));
    }
    column(WALL_END, -0.2, 1, 0);
    for (let i = 0; i < pos.length / 6 - 1; i++) idx.push(2 * i, 2 * i + 2, 2 * i + 1, 2 * i + 1, 2 * i + 2, 2 * i + 3);
    const g = new BufferGeometry();
    g.setAttribute('position', new BufferAttribute(new Float32Array(pos), 3));
    g.setAttribute('normal', new BufferAttribute(new Float32Array(nor), 3));
    g.setIndex(idx);
    const look = { color: 0xc5beb4, rough: 0.95, dither: true, hook: 'diffuseColor.rgb *= .985 + .012 * noise(vW.xy * 7.) + .012 * noise(vW.xy * 210.);' };
    const wall = new Mesh(g, material(look, false));
    scene.add(wall);
  }

  // -------------------------------------------------------------- piece floue, derriere tout le reste
  const backdrop = new ShaderMaterial({
    depthWrite: false, dithering: true, toneMapped: false,
    uniforms: { map: { value: room }, view: { value: new Vector3() } },   // lacet de la photo au centre, lacet et pente de la camera
    vertexShader: `varying vec3 dir;
      void main() {
        vec4 p = inverse(projectionMatrix) * vec4(position.xy, 1., 1.);
        dir = inverse(mat3(viewMatrix)) * (p.xyz / p.w);
        gl_Position = vec4(position.xy, 1., 1.);
      }`,
    fragmentShader: `#include <common>
      #include <dithering_pars_fragment>
      uniform sampler2D map;
      uniform vec3 view;
      varying vec3 dir;
      void main() {
        float yaw = degrees(atan(dir.x, -dir.z)), up = dir.y / length(dir.xz);
        float u = (view.x + (yaw - view.y) * ${ROOM_ZOOM.toFixed(2)} - (${STRIP.yaw0.toFixed(1)})) / ${(STRIP.yaw1 - STRIP.yaw0).toFixed(1)};
        float v = .5 - .5 * tanh((view.z + (up - view.z) * ${ROOM_ZOOM.toFixed(2)}) / ${STRIP.tan.toFixed(2)});   // se tasse vers les bords au lieu d'en sortir
        gl_FragColor = vec4(texture2D(map, vec2(u, v)).rgb, 1.);
        #include <colorspace_fragment>
        #include <dithering_fragment>
      }`,
  });
  const sky = new Mesh(new PlaneGeometry(2, 2), backdrop);
  sky.frustumCulled = false;
  sky.renderOrder = 10;
  scene.add(sky);

  // -------------------------------------------------------------- halo des lettres et des LED allumees
  const halos = [['facade', data.frontZ + 0.0006, 0.29], ['carte', data.ledZ + 0.001, 0.33]].map(([layer, z, gain]) => {
    const m = new ShaderMaterial({
      blending: AdditiveBlending, transparent: true, depthWrite: false, toneMapped: false, defines: { MINUTE: defines.MINUTE },
      uniforms: { uLight: U.uLight, uGrid: U.uGrid, gain: { value: gain } },
      vertexShader: 'varying vec2 p; void main() { p = position.xy; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.); }',
      fragmentShader: `${LAMPS}
        uniform float gain;
        varying vec2 p;
        vec3 halo(vec2 d, float id, float r) {
          float q = min(length(d) / r, 1.);
          return lamp(id) * exp(-5. * q * q) * (1. - q);
        }
        void main() {
          vec3 sum = halo(abs(p) - MINUTE, corner(p), .012);
          vec2 g = (p - uGrid.xy) / uGrid.zw, n = floor(g + .5);
          for (int k = 0; k < 9; k++) {                    // la lettre la plus proche et ses voisines
            vec2 c = n + vec2(k % 3 - 1, k / 3 - 1);
            if (c == clamp(c, vec2(0.), vec2(10., 9.))) sum += halo((g - c) * uGrid.zw, c.y * 11. + c.x, .034);
          }
          gl_FragColor = vec4(gain * sum, 1.);
        }`,
    });
    const plane = new Mesh(new PlaneGeometry(2 * data.half, 2 * data.half), m);
    plane.position.z = z;
    plane.renderOrder = pieces[layer].rank + 2;
    pieces[layer].group.add(plane);
    return (strength) => { m.uniforms.gain.value = gain * strength; };
  });

  // `light` : rouge, vert, bleu lineaires de chaque lettre puis de chaque point, 1 etant une lettre de l'heure. La courbe
  // de l'appareil photo delave les couleurs vives : elles sont renforcees d'abord.
  function setLight(light) {
    for (let i = 0; i < light.length; i += 3) {
      const top = Math.max(light[i], light[i + 1], light[i + 2]);
      for (let c = i; c < i + 3; c++) U.uLight.value[c] = top && light[c] ** 1.8 / top;
    }
  }

  // -------------------------------------------------------------- pose : camera et ecartement des pieces
  const target = new Vector3(), tmp = new Vector3();
  let width = 1, height = 1;

  function resize(w, h, dpr) {
    width = w;
    height = h;
    renderer.setPixelRatio(Math.min(dpr, 2, Math.sqrt(6e6 / (w * h))));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
  }

  // pose = { az, el (degres), at: [x, y, z] vise, view: hauteur visible (m), sx, sy: ou tombe la cible (0 a 1),
  //          room: lacet de la photo dans l'axe, off: {piece: ecart en m}, fade: {piece: 0 (effacee) a 1}, spread }
  function render(pose) {
    const off = (id) => pose.off[id] || 0, fade = (id) => pose.fade?.[id] ?? 1;
    for (const [id, { group, looks, veils }] of Object.entries(pieces)) {
      const f = fade(id);
      group.position.z = off(id);
      group.visible = f > 0.004;
      for (const m of Object.values(looks)) m.opacity = f;
      for (const v of veils) v.visible = f < 1;
    }
    halos[0](fade('facade') / (1 + ((off('facade') - off('film')) / 0.0125) ** 2));   // les lettres s'eteignent loin du film
    halos[1](fade('carte'));
    plates.forEach((l, i) => {
      U.uPlate.value[i].set(l.back + off(l.id), l.front + off(l.id), l.half, l.hole || 0);
      U.uSolid.value[i] = (l.id === 'film' ? 0.6 : 1) * fade(l.id);
    });
    U.uSpread.value = pose.spread;
    const d = pose.view / (2 * Math.tan((FOV / 2) * RAD)), az = pose.az * RAD, el = pose.el * RAD;
    target.set(...pose.at);
    camera.position.set(-Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el)).multiplyScalar(d).add(target);
    camera.lookAt(target);
    camera.setViewOffset(width, height, (0.5 - pose.sx) * width, (0.5 - pose.sy) * height, width, height);
    camera.updateMatrixWorld();
    backdrop.uniforms.view.value.set(pose.room, pose.az, -Math.tan(el));
    renderer.render(scene, camera);
  }

  function project(x, y, z) {
    tmp.set(x, y, z).project(camera);
    return [(tmp.x * 0.5 + 0.5) * width, (0.5 - tmp.y * 0.5) * height];
  }

  await renderer.compileAsync(scene, camera);             // tous les programmes de front, sans figer la page
  return { resize, render, setLight, project };
}
