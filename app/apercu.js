// L'horloge vue de face, eclairee par le programme lui-meme (moteur.js).
import { COLS, LETTERS, PIXELS, ROWS } from './moteur.js';

const COTE = 450, X = [84, 366], Y = [86, 364], COIN = 25, POINT = 3.6;        // mm, valeurs de common/design.toml
const CORPS = 22.6;                                        // taille de police qui donne des lettres de 15,6 mm
const FACADE = '#0b0b0b', ETEINTE = 0.012;                 // une lettre eteinte se devine a peine

const srgb = Uint8Array.from({ length: 1025 }, (_, i) => 255 * (i < 3.2 ? 12.92 * i / 1024 : 1.055 * (i / 1024) ** (1 / 2.4) - 0.055));
const channel = (light) => srgb[Math.min(1024, Math.round(light * 1024))];

export function createApercu(canvas) {
  const ctx = canvas.getContext('2d'), drawn = new Int32Array(PIXELS);
  let letters = [], unit = 0;                              // pixels par mm
  const mix = (range, k, n) => range[0] + (range[1] - range[0]) * k / (n - 1);

  function resize() {
    const side = Math.round(canvas.clientWidth * devicePixelRatio);
    if (side === canvas.width || !side) return;
    canvas.width = canvas.height = side;
    unit = side / COTE;
    drawn.fill(-1);
    ctx.fillStyle = FACADE;
    ctx.fillRect(0, 0, side, side);
    ctx.textAlign = 'center';
    ctx.textBaseline = 'alphabetic';
    ctx.font = `${CORPS * unit}px "D-DIN"`;
  }

  function square(x, y, half) {                            // efface une case, au pixel pres pour ne pas en marquer le bord
    const side = Math.round(2 * half * unit);
    ctx.fillStyle = FACADE;
    ctx.fillRect(Math.round((x - half) * unit), Math.round((y - half) * unit), side, side);
  }

  return {
    lettres(list) { letters = list; drawn.fill(-1); },
    // `light` : rouge, vert, bleu lineaires de chaque case ; `level` : luminosite, de 0 a 1. Seules les cases changees sont redessinees.
    dessiner(light, level) {
      resize();
      for (let i = 0; i < PIXELS; i++) {
        const [r, g, b] = [0, 1, 2].map((k) => channel(ETEINTE + light[3 * i + k] * level)), color = r << 16 | g << 8 | b;
        if (color === drawn[i]) continue;
        drawn[i] = color;
        if (i < LETTERS) {
          const x = mix(X, i % COLS, COLS), y = mix(Y, Math.floor(i / COLS), ROWS), text = letters[i] || '';
          square(x, y, 14);
          ctx.fillStyle = `rgb(${r} ${g} ${b})`;
          ctx.fillText(text[0], x * unit, (y + 7.8) * unit);
          if (text[1]) ctx.fillText('’', (x + 7.4) * unit, (y + 7.8) * unit);                  // O'CLOCK
        } else {
          const k = i - LETTERS, x = k === 1 || k === 2 ? COTE - COIN : COIN, y = k < 2 ? COIN : COTE - COIN;
          square(x, y, 3);
          ctx.fillStyle = `rgb(${r} ${g} ${b})`;
          ctx.beginPath();
          ctx.arc(x * unit, y * unit, POINT / 2 * unit, 0, 7);
          ctx.fill();
        }
      }
    },
  };
}
