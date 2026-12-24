// Relie la page a la scene 3D : heure, defilement, rotation a la main, reperes de la vue eclatee, temps qu'il fait. Les
// lettres sont eclairees par le programme de l'horloge lui-meme.
import { loadMoteur } from './app/moteur.js';
import { createScene, WHITE } from './scene.js';

const base = new URL('./assets/', import.meta.url).href;
const view = document.querySelector('.vue');
const canvas = view.querySelector('canvas');
const legend = view.querySelector('.reperes');
const steps = [...document.querySelectorAll('.pas')];
const small = matchMedia('(max-width: 900px), (max-aspect-ratio: 1/1)');
const weather = document.querySelector('.temps'), slider = weather.querySelector('input'), caption = weather.querySelector('b');

// les temps du curseur, un par graduation (voir .temps dans style.css)
const SKIES = [
  ['Beau temps', { sky: 'clear', strength: 1, wind: 0.2 }],
  ['Nuages', { sky: 'clouds', strength: 0.8, wind: 0.4 }],
  ['Brouillard', { sky: 'fog', strength: 0.8, wind: 0.1 }],
  ['Pluie', { sky: 'rain', strength: 0.7, wind: 0.3 }],
  ['Orage', { sky: 'storm', strength: 0.9, wind: 0.5 }],
  ['Neige', { sky: 'snow', strength: 0.65, wind: 0.2 }],
  ['Nuit claire', { sky: 'clear', strength: 1, wind: 0.2, night: true }],
];

// ---------------------------------------------------------------- poses
// az, el : d'ou l'on regarde (degres) ; at : point vise (m) ; view : hauteur visible (m) ; sx, sy : ou tombe
// ce point dans l'image ; room : ce qu'on voit du salon (lacet de la photo) ; open : pieces ecartees (m) ;
// gone : pieces deja retirees. L'horloge se demonte au fil des titres : seules les pieces du titre s'ecartent.
const OPEN = { facade: 1.02, film: 0.84, vis: 0.76, aimants: 0.71, bloc: 0.66, carte: 0.51, cadre: 0.34, ecrou: 0.29, cale: 0.24, fond: 0.16 };   // de l'avant vers l'arriere
const FRONT = ['facade', 'film'], BLOCK = [...FRONT, 'vis', 'aimants', 'bloc'];
const POSES = {
  accueil: { az: 33, el: 3, at: [0, 0, 0.03], view: 0.76, sx: 0.55, sy: 0.5, room: -97, open: {}, spread: 0 },
  facade: { az: 38, el: 4, at: [0, 0, 0.2], view: 0.79, sx: 0.66, sy: 0.5, room: -110, open: { facade: 0.4, film: 0.2 }, spread: 1 },
  bloc: { az: 40, el: 6, at: [0, 0, 0.16], view: 0.79, sx: 0.66, sy: 0.5, room: -105, open: { vis: 0.36, aimants: 0.29, bloc: 0.22 }, gone: FRONT, spread: 1 },
  carte: { az: 36, el: 5, at: [0, 0, 0.15], view: 0.77, sx: 0.65, sy: 0.5, room: -110, open: { carte: 0.28 }, gone: BLOCK, spread: 1 },
  corps: { az: 46, el: 9, at: [0, 0, 0.16], view: 0.82, sx: 0.64, sy: 0.5, room: -100, open: { cadre: 0.3, ecrou: 0.23, cale: 0.17, fond: 0.07 }, gone: [...BLOCK, 'carte'], spread: 1 },
  support: { az: 40, el: 11, at: [0, -0.006, 0.01], view: 0.46, sx: 0.64, sy: 0.5, room: -104, open: {}, gone: Object.keys(OPEN), spread: 1 },
  eclate: { az: 56, el: 10, at: [0, 0, 0.54], view: 1.26, sx: 0.63, sy: 0.55, room: -90, open: OPEN, spread: 1 },
  meteo: { az: 16, el: 2, at: [0, 0, 0.02], view: 0.64, sx: 0.62, sy: 0.5, room: -92, open: {}, spread: 0 },
};
// telephone : l'image est plus haute que large, on recentre et on recule
const POSES_SMALL = {
  accueil: { az: 28, view: 0.86, sx: 0.47, sy: 0.53 },
  facade: { view: 0.94, sx: 0.47, sy: 0.53 },
  bloc: { view: 0.86, sx: 0.53, sy: 0.53 },
  carte: { view: 0.86, sx: 0.53, sy: 0.53 },
  corps: { view: 0.94, sx: 0.52, sy: 0.53 },
  support: { view: 0.58, sx: 0.5, sy: 0.53 },
  eclate: { az: 50, el: 14, at: [0, 0, 0.51], view: 1.48, sx: 0.48, sy: 0.5 },
  meteo: { az: 14, view: 0.63, sx: 0.5, sy: 0.53 },
};

const clamp = (x) => Math.min(1, Math.max(0, x));
const ease = (x) => x * x * (3 - 2 * x);
const mix = (a, b, t) => a + (b - a) * t;

function poseOf(i) {
  const name = steps[i].dataset.pose, pose = small.matches ? { ...POSES[name], ...POSES_SMALL[name] } : POSES[name];
  const back = (small.matches ? 0.82 : 1.6) / (view.clientWidth / view.clientHeight);     // image plus etroite que prevu : on recule
  return back > 1 ? { ...pose, view: pose.view * back } : pose;
}

// une piece retiree attend, invisible, a sa place dans la vue eclatee
const stand = (pose, id) => (pose.gone?.includes(id) ? [OPEN[id], 0] : [pose.open[id] || 0, 1]);

function poseAt(p) {
  const i = Math.min(steps.length - 2, Math.floor(p)), a = poseOf(i), b = poseOf(i + 1);
  const u = clamp((p - i - 0.1) / 0.8), t = ease(u), off = {}, fade = {};
  const ids = Object.keys(OPEN), shut = !Object.keys(b.open).length;
  const leaving = ids.some((id) => stand(a, id)[1] > stand(b, id)[1]);
  ids.forEach((id, k) => {
    const [from, seen] = stand(a, id), [to, kept] = stand(b, id), rank = k / ids.length;
    // l'une apres l'autre : l'horloge s'ouvre par l'avant et se referme par l'arriere ; une piece ne sort qu'une fois
    // la precedente en train de s'effacer
    const wait = leaving ? (kept ? 0.3 : 0) : 0.25 * (shut ? 1 - rank : rank);
    off[id] = mix(from, to, ease(clamp((u - wait) / 0.7)));
    fade[id] = mix(seen, kept, ease(clamp(kept ? (u - 0.3 * (0.9 - rank)) / 0.45 : u / 0.55)));
  });
  return {
    az: mix(a.az, b.az, t), el: mix(a.el, b.el, t), at: a.at.map((v, k) => mix(v, b.at[k], t)),
    view: Math.exp(mix(Math.log(a.view), Math.log(b.view), t)), sx: mix(a.sx, b.sx, t), sy: mix(a.sy, b.sy, t),
    room: mix(a.room, b.room, t), spread: mix(a.spread, b.spread, t), off, fade,
  };
}

// ---------------------------------------------------------------- page
async function start() {
  const [data, moteur] = await Promise.all([fetch(base + 'horloge.json').then((r) => r.json()), loadMoteur()]);
  const scene = await createScene(canvas, data, base);
  if (canvas.getContext('webgl2').isContextLost()) throw new Error('contexte WebGL perdu');
  const full = steps.findIndex((s) => s.dataset.pose === 'eclate');
  const marks = [...legend.children].map((li) => ({ li, layer: data.layers.find((l) => l.id === li.dataset.piece) }));
  let width = 0, height = 0, minute = 0, shown = -1, wanted = 0, speed = 0, asked = false, last = 0;
  let playing = false, still = false, away = false, lit = 0, fading = 0, hurry = 0;    // les trois derniers : heures, en ms
  const turn = { az: 0, el: 0 };

  const draw = () => { if (!asked) { asked = true; requestAnimationFrame(frame); } };

  function light(dt) {
    const d = new Date();
    moteur.time(d.getHours(), d.getMinutes(), d.getSeconds());
    scene.setLight(moteur.render(dt));
  }

  function tick() {                                          // a chaque minute, le temps de passer d'une heure a l'autre
    const now = Math.floor(Date.now() / 60000);
    if (now === minute) return;
    minute = now;
    fading = performance.now() + 1500;
    draw();
  }

  function choose() {
    const [name, sky] = SKIES[slider.value];
    caption.textContent = name;
    slider.setAttribute('aria-valuetext', name);
    moteur.weather(playing ? sky : {});
    hurry = performance.now() + 1200;                        // une animation efface l'autre deux fois plus vite que sur l'horloge
    fading = performance.now() + 1500;
    draw();
  }

  function measure() {
    const r = view.getBoundingClientRect();
    if (r.width !== width || r.height !== height) {
      width = r.width;
      height = r.height;
      scene.resize(width, height, devicePixelRatio);
      still = false;
    }
    // position dans l'histoire : i quand le texte de l'etape i est au milieu de la zone de lecture
    const line = small.matches ? height + (innerHeight - height) * 0.35 : innerHeight / 2;
    const mids = steps.map((s) => {
      const b = ((small.matches && s.firstElementChild) || s).getBoundingClientRect();
      return b.top + b.height / 2;
    });
    let p = steps.length - 1;
    for (let i = 0; i < steps.length - 1; i++) {
      if (line < mids[i + 1]) { p = i + clamp((line - mids[i]) / (mids[i + 1] - mids[i])); break; }
    }
    wanted = p;
    away = r.bottom <= 0;
    if (away) { shown = wanted; speed = 0; }                 // scene hors de l'ecran : rien a montrer
    else draw();
  }

  function frame(t) {
    asked = false;
    if (still && !grip && shown === wanted && t - lit < 30) { draw(); return; }    // seules les lettres changent : 30 images par seconde
    light(Math.min(0.1, (t - lit) / 1000) * (t < hurry ? 2 : 1));
    lit = t;
    const dt = last ? Math.min(0.25, (t - last) / 1000) : 0.016;   // le mouvement dure autant sur une machine lente
    if (shown < 0) shown = wanted;
    // la scene suit le defilement comme un ressort amorti, a une etape par seconde au plus (davantage si elle est loin
    // derriere) : meme apres un saut, molette ou lien du menu, on voit les pieces bouger
    const before = shown, lag = 0.11, top = 2 * lag * Math.max(1.1, 2.4 * (Math.abs(wanted - shown) - 0.5));
    const gap = Math.max(-top, Math.min(top, shown - wanted)), pull = (speed + gap / lag) * dt, decay = Math.exp(-dt / lag);
    speed = (speed - pull / lag) * decay;
    shown += (gap + pull) * decay - gap;
    if (Math.abs(shown - wanted) < 0.0005 && Math.abs(speed) < 0.005) { shown = wanted; speed = 0; }
    const step = shown - before;
    if (!grip) {                                             // la main lachee, la vue revient des que l'on defile
      const back = Math.exp(-Math.abs(step) * 14);
      turn.az *= back;
      turn.el *= back;
    }
    const pose = poseAt(Math.min(shown, steps.length - 1));
    const az = Math.max(-35, Math.min(84, pose.az + turn.az));     // sans passer derriere le mur
    pose.room += az - pose.az;
    pose.az = az;
    pose.el = Math.max(-14, Math.min(42, pose.el + turn.el));
    scene.render(pose);
    legend.classList.toggle('visibles', Math.abs(shown - full) < 0.14 && place(pose));
    if (playing !== (shown > steps.length - 1.1)) {          // l'horloge vient de se refermer, ou se rouvre
      playing = !playing;
      weather.classList.toggle('visible', playing);
      choose();
    }
    still = shown === wanted;
    last = still ? 0 : t;
    if (!still || (playing && !away) || t < fading) draw();
  }

  // un trait part de l'angle haut de chaque piece ; les hauteurs font des escaliers, pour que rien ne se croise.
  // Renvoie faux si la vue tournee serre trop les pieces : les reperes s'effacent.
  function place(pose) {
    const tops = marks.map(({ layer }) => scene.project(-layer.half, layer.half + (layer.y || 0), (layer.back + layer.front) / 2 + (pose.off[layer.id] || 0)));
    const level = Math.min(...tops.map((q) => q[1])) - 26;
    marks.forEach(({ li }, k) => {
      const [x, y] = tops[k], top = level - 46 - (k ? (marks.length + 1 - k) % 3 : 3) * 48;
      li.style.transform = `translate(${x.toFixed(1)}px, ${top.toFixed(1)}px)`;
      li.style.height = `${(y - top).toFixed(1)}px`;
    });
    return tops.every((q, k) => !k || q[0] - tops[k - 1][0] > 20) && tops[4][0] - tops[3][0] > 60;
  }

  let grip = null;
  canvas.addEventListener('pointerdown', (e) => {
    grip = { x: e.clientX, y: e.clientY, ...turn };
    canvas.setPointerCapture(e.pointerId);
    view.classList.add('prise');
  });
  canvas.addEventListener('pointermove', (e) => {
    if (!grip) return;
    turn.az = Math.max(-55, Math.min(38, grip.az - (e.clientX - grip.x) * 0.18));
    if (e.pointerType === 'mouse') turn.el = Math.max(-25, Math.min(35, grip.el + (e.clientY - grip.y) * 0.15));
    draw();
  });
  for (const type of ['pointerup', 'pointercancel']) canvas.addEventListener(type, () => { grip = null; view.classList.remove('prise'); });

  canvas.addEventListener('webglcontextlost', () => view.classList.replace('prete', 'fixe'));

  slider.addEventListener('input', choose);
  moteur.apply(`color=${WHITE}\nlevel=100\nnight=same`);     // animations a leur force maximale, la nuit aussi
  for (let k = 0; k < 20; k++) light(0.1);                   // l'heure est deja allumee
  choose();
  tick();
  measure();
  setInterval(tick, 1000);
  addEventListener('scroll', measure, { passive: true });
  addEventListener('resize', measure);
  document.fonts?.ready.then(measure);
  view.classList.add('prete');
}

start().catch((e) => {
  console.error(e);
  view.classList.add('fixe');                                // pas de WebGL : une image de la scene la remplace
});
