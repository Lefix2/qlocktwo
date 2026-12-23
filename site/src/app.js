// Relie la page a la scene 3D : heure, defilement, rotation a la main, reperes de la vue eclatee.
import { litCells } from './heure.js';
import { createScene } from './scene.js';

const base = new URL('./assets/', import.meta.url).href;
const view = document.querySelector('.vue');
const canvas = view.querySelector('canvas');
const legend = view.querySelector('.reperes');
const steps = [...document.querySelectorAll('.pas')];
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const small = matchMedia('(max-width: 900px), (max-aspect-ratio: 1/1)');

// ---------------------------------------------------------------- poses
// az, el : d'ou l'on regarde (degres) ; at : point vise (m) ; view : hauteur visible (m) ; sx, sy : ou tombe
// ce point dans l'image ; room : ce qu'on voit du salon (lacet de la photo) ; open : ecartement des pieces (m).
const OPEN = { fond: 0.1, cale: 0.18, cadre: 0.27, carte: 0.44, bloc: 0.59, vis: 0.68, film: 0.77, facade: 0.95 };
// les pieces deja vues sortent du champ, les autres se resserrent un peu
const past = (gap, ...gone) => Object.fromEntries(Object.entries(OPEN).map(([k, v]) => [k, gone.includes(k) ? v + 1.4 : v * gap]));
const POSES = {
  accueil: { az: 33, el: 3, at: [0, 0, 0.03], view: 0.76, sx: 0.55, sy: 0.5, room: 18, open: {}, spread: 0 },
  eclate: { az: 56, el: 10, at: [0, 0, 0.5], view: 1.2, sx: 0.63, sy: 0.54, room: 88, open: OPEN, spread: 1 },
  facade: { az: 38, el: 4, at: [0, 0, 0.55], view: 0.79, sx: 0.69, sy: 0.5, room: 64, open: past(0.56), spread: 1 },
  bloc: { az: 37, el: 6, at: [0, 0, 0.43], view: 0.77, sx: 0.67, sy: 0.5, room: 62, open: past(0.68, 'facade', 'film'), spread: 1 },
  carte: { az: 36, el: 5, at: [0, 0, 0.42], view: 0.74, sx: 0.65, sy: 0.5, room: 58, open: past(0.88, 'facade', 'film', 'vis', 'bloc'), spread: 1 },
  corps: { az: 44, el: 9, at: [0, 0, 0.17], view: 0.84, sx: 0.62, sy: 0.5, room: 56, open: past(1, 'facade', 'film', 'vis', 'bloc', 'carte'), spread: 1 },
};
// telephone : l'image est plus haute que large, on recentre et on recule
const POSES_SMALL = {
  accueil: { az: 28, view: 0.86, sx: 0.47, sy: 0.53 },
  eclate: { az: 50, el: 14, at: [0, 0, 0.47], view: 1.42, sx: 0.48, sy: 0.5 },
  facade: { view: 0.86, sx: 0.56, sy: 0.53 },
  bloc: { view: 0.86, sx: 0.55, sy: 0.53 },
  carte: { view: 0.86, sx: 0.55, sy: 0.53 },
  corps: { view: 0.96, sx: 0.52, sy: 0.53 },
};
const FRONT_FIRST = ['facade', 'film', 'vis', 'bloc', 'carte', 'cadre', 'cale', 'fond'];

const clamp = (x) => Math.min(1, Math.max(0, x));
const ease = (x) => x * x * (3 - 2 * x);
const mix = (a, b, t) => a + (b - a) * t;

function poseOf(i) {
  const name = steps[i].dataset.pose, pose = small.matches ? { ...POSES[name], ...POSES_SMALL[name] } : POSES[name];
  const back = (small.matches ? 0.82 : 1.6) / (view.clientWidth / view.clientHeight);     // image plus etroite que prevu : on recule
  return back > 1 ? { ...pose, view: pose.view * back } : pose;
}

function poseAt(p) {
  const i = Math.min(steps.length - 2, Math.floor(p)), f = p - i;
  const a = poseOf(i), b = poseOf(i + 1), t = ease(clamp((f - 0.1) / 0.8));
  const open = {};
  FRONT_FIRST.forEach((id, k) => {                         // les pieces partent l'une apres l'autre, de l'avant vers l'arriere
    const tk = ease(clamp(((f - 0.1) / 0.8) * 1.3 - 0.3 * (k / FRONT_FIRST.length)));
    open[id] = mix(a.open[id] || 0, b.open[id] || 0, tk);
  });
  return {
    az: mix(a.az, b.az, t), el: mix(a.el, b.el, t), at: a.at.map((v, k) => mix(v, b.at[k], t)),
    view: Math.exp(mix(Math.log(a.view), Math.log(b.view), t)), sx: mix(a.sx, b.sx, t), sy: mix(a.sy, b.sy, t),
    room: mix(a.room, b.room, t), spread: mix(a.spread, b.spread, t), open,
  };
}

// ---------------------------------------------------------------- page
async function start() {
  const data = await (await fetch(base + 'horloge.json')).json();
  const scene = await createScene(canvas, data, base);
  if (canvas.getContext('webgl2').isContextLost()) throw new Error('contexte WebGL perdu');
  const marks = [...legend.children].map((li) => ({ li, layer: data.layers.find((l) => l.id === li.dataset.piece) }));
  let width = 0, height = 0, now = '', shown = -1, wanted = 0, asked = false, last = 0;
  const turn = { az: 0, el: 0 };

  const draw = () => { if (!asked) { asked = true; requestAnimationFrame(frame); } };

  function tick() {
    const d = new Date(), h = d.getHours(), m = d.getMinutes();
    if (now === `${h}:${m}`) return;
    now = `${h}:${m}`;
    scene.setLit(litCells(data.words, h, m));
    draw();
  }

  function measure() {
    const r = view.getBoundingClientRect();
    if (r.width !== width || r.height !== height) {
      width = r.width;
      height = r.height;
      scene.resize(width, height, devicePixelRatio);
    }
    // position dans l'histoire : i quand le texte de l'etape i est au milieu de la zone de lecture
    const line = small.matches ? height + (innerHeight - height) * 0.35 : innerHeight / 2;
    const mids = steps.map((s) => {
      const b = (small.matches ? s.firstElementChild : s).getBoundingClientRect();
      return b.top + b.height / 2;
    });
    let p = steps.length - 1;
    for (let i = 0; i < steps.length - 1; i++) {
      if (line < mids[i + 1]) { p = i + clamp((line - mids[i]) / (mids[i + 1] - mids[i])); break; }
    }
    wanted = p;
    draw();
  }

  function frame(t) {
    asked = false;
    const dt = Math.min(0.05, (t - last) / 1000 || 0.016);
    last = t;
    if (shown < 0) shown = wanted;
    const gap = wanted - shown;
    const step = calm.matches ? Math.round(wanted) - shown : gap * (1 - Math.exp(-dt * 9));
    shown = Math.abs(gap) < 0.0005 && !calm.matches ? wanted : shown + step;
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
    pose.off = pose.open;
    scene.render(pose);
    legend.classList.toggle('visibles', Math.abs(shown - 1) < 0.14 && place(pose));
    if (Math.abs(wanted - shown) > 0.0005 && !calm.matches) draw();
  }

  // un trait part de l'angle haut de chaque piece ; trois hauteurs, en escalier, pour que rien ne se croise.
  // Renvoie faux si la vue tournee serre trop les pieces : les reperes s'effacent.
  function place(pose) {
    const tops = marks.map(({ layer }) => scene.project(-layer.half, layer.half, (layer.back + layer.front) / 2 + pose.off[layer.id]));
    const level = Math.min(...tops.map((q) => q[1])) - 26;
    marks.forEach(({ li }, k) => {
      const [x, y] = tops[k], top = level - 46 - ((marks.length - 1 - k + 2) % 3) * 48;
      li.style.transform = `translate(${x.toFixed(1)}px, ${top.toFixed(1)}px)`;
      li.style.height = `${(y - top).toFixed(1)}px`;
    });
    return tops.every((q, k) => !k || q[0] - tops[k - 1][0] > 20) && tops[3][0] - tops[2][0] > 60;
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
