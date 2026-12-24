// L'afficheur de l'horloge dans une page : le programme de l'ESP32, compile en WebAssembly (firmware/tools/moteur.py).
export const COLS = 11, ROWS = 10, LETTERS = 110, PIXELS = 114;
export const SKIES = ['none', 'clear', 'scattered', 'clouds', 'fog', 'rain', 'snow', 'storm'];    // ordre de weather.hpp

const encoder = new TextEncoder(), decoder = new TextDecoder();

export async function loadMoteur() {
  const response = await fetch(new URL('./moteur.wasm', import.meta.url));
  const { instance } = await WebAssembly.instantiate(await response.arrayBuffer(), {});
  const c = instance.exports;
  c._initialize();
  const buffer = () => new Uint8Array(c.memory.buffer, c.text_at(), 512);
  const read = (size) => decoder.decode(buffer().slice(0, size));
  const languages = [];
  for (let i = 0, size; (size = c.language_text(i)); i++) {
    const [code, name, all] = read(size).split('\n'), letters = all.match(/.'?/gu);      // une apostrophe partage la case du O
    const intro = [0, 1].map((k) => c.intro_word(i, k)).map((w) => letters.slice(w >> 8, (w >> 8) + (w & 255)).join('')).join(' ');
    languages.push({ code, name, letters, intro });
  }
  return {
    languages,
    // memes lignes « cle=valeur » que par Bluetooth ; faux si l'horloge les refuserait
    apply(text) {
      const bytes = encoder.encode(text);
      if (bytes.length > 512) return false;
      buffer().set(bytes);
      return !!c.settings_apply(bytes.length);
    },
    settings: () => read(c.settings_text()),
    time: (h, m, s) => c.set_time(h, m, s),
    weather: ({ sky = 'none', strength = 0.6, wind = 0.2, night = false, ice = false }) => c.set_weather(SKIES.indexOf(sky), strength, wind, night ? 1 : 0, ice ? 1 : 0),
    report: ({ code, wind, day }) => c.set_report(code, wind, day),                       // releve d'Open-Meteo, classe comme par l'horloge
    essai: ({ sky, strength, wind, night, ice }, seconds) => c.try_weather(SKIES.indexOf(sky), strength, wind, night ? 1 : 0, ice ? 1 : 0, seconds),
    code: (n) => c.show_code(n),
    // image suivante, `dt` secondes plus tard : rouge, vert, bleu lineaires de chaque lettre puis de chaque point
    render: (dt) => new Float32Array(c.memory.buffer, c.render(dt), PIXELS * 3),
  };
}
