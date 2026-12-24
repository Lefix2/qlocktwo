// Reglages de l'horloge depuis le telephone. Chaque reglage agit sur l'apercu, et sur l'horloge quand elle est reliee ;
// les noms des champs du formulaire sont ceux du protocole (firmware/README.md).
import { createApercu } from './apercu.js';
import { Horloge, cut, lines, parse, possible } from './horloge.js';
import { loadMoteur } from './moteur.js';

const $ = (selector) => document.querySelector(selector), $$ = (selector) => [...document.querySelectorAll(selector)];
const [moteur, fuseaux] = await Promise.all([loadMoteur(), fetch('fuseaux.json').then((r) => r.json()), document.fonts.load('1em "D-DIN"')]);
const form = $('#reglages'), fields = form.elements;
const horloge = new Horloge(), apercu = createApercu($('#apercu'));
const rules = { ...fuseaux.anciens, ...fuseaux.zones };
const here = Intl.DateTimeFormat().resolvedOptions().timeZone;                 // fuseau du telephone
const number = (value, digits = 0) => Number(value).toLocaleString('fr', { minimumFractionDigits: digits, maximumFractionDigits: digits });

let settings = parse(moteur.settings());                    // ceux de l'horloge des qu'elle est reliee
let state = {};                                             // dernier etat lu, vide sans horloge
let ahead = 0;                                              // avance de l'horloge sur le telephone, en millisecondes

// ---------------------------------------------------------------- reglages
const MINUTES = ['from', 'to'];
const clockTime = (m) => `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;

function fill() {                                           // reglages -> formulaire
  for (const [key, value] of Object.entries(settings)) {
    const field = fields[key], shown = MINUTES.includes(key) ? clockTime(value) : key === 'color' ? `#${value}` : String(value);
    if (!field || field.value === shown || field === document.activeElement && field.type === 'text') continue;
    if (key === 'zone' && !field.querySelector(`[value="${CSS.escape(value)}"]`)) field.prepend(new Option(value, value));
    field.value = shown;
  }
  fields.mode.value = Number(settings.bright) ? 'fixe' : 'auto';
  for (const radio of $$('[name="teinte"]')) radio.checked = radio.value === settings.color;
  for (const part of $$('[data-mode]')) part.hidden = part.dataset.mode !== fields.mode.value;
  for (const range of $$('.curseur input')) range.nextElementSibling.value = `${range.value} %`;
  const language = moteur.languages.find((l) => l.code === settings.lang);
  if (language && language !== fill.language) {
    apercu.lettres(language.letters);
    $('#intro').textContent = language.intro;
    fill.language = language;
  }
  const located = Number(settings.lat) || Number(settings.lon);
  $('#lieu').textContent = settings.place || (located ? `Ma position : ${number(settings.lat, 2)} ; ${number(settings.lon, 2)}` : 'Aucun lieu choisi');
  $('#nulle-part').hidden = !located;
  $('#nom').textContent = horloge.etat === 'seule' ? 'Horloge' : settings.name;
}

function adopt(text) {                                      // reglages lus sur l'horloge
  settings = parse(text);
  if (!moteur.apply(text)) for (const line of text.split('\n')) moteur.apply(line);      // horloge plus recente que l'application
  fill();
}

let waiting = {}, sending = false;

function change(values) {                                   // formulaire -> reglages
  if (moteur.apply(lines(values))) {
    Object.assign(settings, values);
    if (horloge.etat !== 'seule') Object.assign(waiting, values);                       // liaison perdue : partiront a la reprise
    if (horloge.reliee) send();
  }
  fill();
}

async function send() {                                     // au rythme de la liaison : un curseur ne laisse que sa derniere valeur
  if (sending) return;
  sending = true;
  while (horloge.reliee && Object.keys(waiting).length) {
    const values = waiting;
    waiting = {};
    try {
      await horloge.ecrire('settings', lines(values));
    } catch (e) {
      if (e.name !== 'NetworkError') continue;              // refuse : l'horloge garde l'ancien
      waiting = { ...values, ...waiting };                  // liaison coupee : partira a la reprise
      break;
    }
  }
  sending = false;
}

form.addEventListener('input', ({ target: { name, value, type } }) => {
  if (type === 'text' || !name) return;
  if (name === 'teinte') change({ color: value });
  else if (name === 'color') change({ color: value.slice(1) });
  else if (name === 'mode') change({ bright: value === 'auto' ? 0 : Math.max(1, Math.round(state.level || 60)) });
  else if (name === 'low') change({ low: value, high: Math.max(value, settings.high) });
  else if (name === 'high') change({ high: value, low: Math.min(value, settings.low) });
  else if (name === 'zone') change({ zone: value, tz: rules[value] });
  else if (MINUTES.includes(name)) { if (value) change({ [name]: Number(value.slice(0, 2)) * 60 + Number(value.slice(3)) }); }
  else if (name in settings) change({ [name]: value });
});
form.addEventListener('submit', (e) => { e.preventDefault(); document.activeElement.blur(); });
fields.name.addEventListener('change', ({ target }) => {
  const name = cut(target.value.trim(), 24);
  if (name) change({ name });
  target.value = settings.name;
});

// ---------------------------------------------------------------- liaison
const LINK = { seule: 'Non reliée', contact: 'Connexion', appairage: 'Appairage', reliee: 'Reliée', perdue: 'Liaison perdue' };
const ADVICE = {
  eteint: 'Le Bluetooth est éteint. Allumez-le, puis recommencez.',
  absente: 'L’horloge ne répond pas. Approchez-vous et recommencez.',
  refus: 'L’horloge n’a pas accepté ce téléphone. Maintenez ses boutons 5 et 60 pendant trois secondes, puis recommencez. Si le téléphone la connaissait déjà, oubliez-la d’abord dans ses réglages Bluetooth.',
  contact: 'Connexion à l’horloge.',
  appairage: 'Quand l’horloge affiche un code à six chiffres, recopiez-le sur le téléphone.',
  perdue: 'L’horloge s’est éloignée. La liaison reprendra d’elle-même.',
  impossible: 'Ce navigateur n’a pas accès au Bluetooth. Ouvrez cette page avec Chrome ou Edge sur Android ou sur ordinateur, avec Bluefy sur iPhone. Les réglages s’essaient tout de même sur l’aperçu.',
  seule: 'La première fois, l’horloge affiche un code à recopier sur le téléphone. En attendant, les réglages s’essaient sur l’aperçu.',
};

function showLink() {
  const { etat, motif, reliee } = horloge;
  $('#etat').textContent = LINK[etat];
  $('#liaison').hidden = reliee;
  $('#conseil').textContent = ADVICE[possible() ? motif || etat : 'impossible'];
  $('#relier').hidden = !possible() || etat === 'contact' || etat === 'appairage';
  $('#relier').textContent = etat === 'perdue' ? 'Choisir une horloge' : 'Relier l’horloge';
  for (const part of $$('[data-reliee]')) part.hidden = !reliee;
  if (etat === 'seule') { state = {}; ahead = 0; waiting = {}; }
  fill();
  showState();
}

const order = (values) => horloge.ecrire('command', lines(values)).catch(() => {});

async function read(topic) {
  let text;
  try { text = await horloge.lire(topic); } catch { return; }
  if (topic === 'settings') { if (!sending) adopt(text); }
  else if (topic === 'networks') showNetworks(text);
  else {
    state = parse(text);
    ahead = Number(state.time) ? Number(state.time) * 1000 + 500 - Date.now() : 0;
    showState();
  }
}

horloge.addEventListener('nouveau', (e) => read(e.detail));
horloge.addEventListener('etat', async () => {
  showLink();
  if (!horloge.reliee) return;
  await send();
  await read('settings');
  await read('state');
  if (state.source === 'none') {                            // horloge neuve : le fuseau du telephone, puis le Wi-Fi
    if (rules[here]) change({ zone: here, tz: rules[here] });
    if (state.wifi === 'none') { show('horloge'); order({ scan: 1 }); }
  }
  if (state.source !== 'internet') { await order({ time: Date.now() }); await read('state'); }
});
setInterval(() => { if (horloge.reliee && !document.hidden) read('state'); }, 5000);
$('#relier').addEventListener('click', () => horloge.choisir());

// ---------------------------------------------------------------- etat de l'horloge
const SOURCES = { none: 'L’horloge n’a pas encore l’heure.', buttons: 'Heure réglée avec les boutons.', phone: 'Heure donnée par le téléphone.', chip: 'Heure gardée par la pile.', internet: 'Heure réglée par Internet.' };
const WIFI = { none: 'Aucun réseau choisi.', joining: 'Connexion à « § »…', on: 'Reliée à « § ».', refused: 'Mot de passe refusé par « § ».', absent: '« § » est introuvable.' };
const SUPPLY = { none: 'non reconnue', usb: 'port USB ordinaire', medium: 'chargeur 1,5 A', high: 'chargeur 3 A' };
const SKY = [[0, 'ciel dégagé'], [1, 'ciel peu nuageux'], [2, 'éclaircies'], [3, 'ciel couvert'], [48, 'brouillard'], [57, 'bruine'], [67, 'pluie'], [77, 'neige'], [82, 'averses'], [86, 'averses de neige'], [99, 'orage']];

function showState() {
  $('#source').textContent = SOURCES[state.source] || '';
  $('#mettre-a-l-heure').hidden = state.source === 'internet';
  $('#temps').textContent = 'code' in state ? `Temps actuel : ${SKY.find(([top]) => state.code <= top)[1]}, ${number(state.temp)} °C, vent ${number(state.wind)} km/h.`
    : !horloge.reliee ? 'L’horloge montre le temps qu’il fait dehors : reflets au soleil, gouttes, flocons, éclairs.'
    : state.wifi !== 'on' ? 'L’horloge a besoin du Wi-Fi pour connaître la météo.'
    : settings.show === 'off' ? 'Animations arrêtées.' : Number(settings.lat) || Number(settings.lon) ? 'Météo pas encore reçue.' : 'Choisissez le lieu de l’horloge pour recevoir la météo.';
  $('#wifi').textContent = (WIFI[state.wifi] || '').replace('§', state.ssid);
  $('#oublier-wifi').hidden = !state.ssid;
  $('#telephones').textContent = `${state.phones} téléphone${state.phones > 1 ? 's' : ''} appairé${state.phones > 1 ? 's' : ''}, huit au plus.`;
  $('#mesures').replaceChildren(...Object.entries({
    'Programme': `révision ${state.version}`,
    'Alimentation': `${number(state.volts, 2)} V, ${SUPPLY[state.supply]}`,
    'Courant des LED': `${number(state.ma)} mA`,
    'Luminosité': `${number(state.level)} %`,
    'Lumière mesurée': state.lux < 0 ? 'capteur muet' : `${number(state.lux, state.lux < 10 ? 1 : 0)} lux`,
    'Chaîne de LED': state.leds === '1' ? 'en état' : 'interrompue',
    'Horloge interne': state.chip === '1' ? 'en état' : 'muette',
  }).map(([name, value]) => {
    const row = document.createElement('div');
    row.append(Object.assign(document.createElement('dt'), { textContent: name }), Object.assign(document.createElement('dd'), { textContent: value }));
    return row;
  }));
}

function choice(label, detail, action) {                    // ligne d'une liste : un bouton
  const row = document.createElement('li'), button = document.createElement('button');
  button.type = 'button';
  button.append(label, Object.assign(document.createElement('span'), { textContent: detail }));
  button.addEventListener('click', action);
  row.append(button);
  return row;
}

let chosen = '';
function showNetworks(text) {
  $('#reseaux').replaceChildren(...text.split('\n').filter(Boolean).map((line) => {
    const [, power, locked, ssid] = line.match(/^(-?\d+),(\d),(.*)$/);
    return choice(ssid, `signal ${power > -60 ? 'fort' : power > -75 ? 'moyen' : 'faible'}`, () => {
      chosen = ssid;
      $('#reseau').textContent = ssid;
      $('#acces').hidden = locked !== '1';
      if (locked === '1') $('#cle').focus(); else order({ wifi: ssid, pass: '' });
    });
  }));
}

function join() {
  if (!$('#cle').value || !$('#cle').reportValidity()) return;
  order({ wifi: chosen, pass: $('#cle').value });
  $('#cle').value = '';
  $('#acces').hidden = true;
  $('#reseaux').replaceChildren();
}

const actions = {
  jour: () => { if (state.lux > 0.5) change({ day: Math.min(20000, Number(state.lux)).toFixed(1) }); },
  'mettre-a-l-heure': async () => { await order({ time: Date.now() }); read('state'); },
  chercher: () => order({ scan: 1 }),
  rejoindre: join,
  'oublier-wifi': () => order({ forget: 'wifi' }),
  'essai-led': () => order({ test: 'leds' }),
  'oublier-telephones': () => { if (confirm('Oublier tous les téléphones, celui-ci compris ?')) order({ forget: 'phones' }); },
  'tout-effacer': () => { if (confirm('Effacer les réglages, le Wi-Fi et les téléphones ? L’horloge redevient neuve.')) order({ forget: 'all' }); },
};
for (const [id, action] of Object.entries(actions)) $(`#${id}`).addEventListener('click', action);
$('#cle').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); join(); } });

// ---------------------------------------------------------------- lieu
const settle = (lat, lon, place, zone) => change({
  lat: Number(lat).toFixed(2), lon: Number(lon).toFixed(2), place, ...(rules[zone] && { zone, tz: rules[zone] }),
});

$('#ici').addEventListener('click', () => navigator.geolocation.getCurrentPosition(
  ({ coords }) => settle(coords.latitude, coords.longitude, '', here),
  () => { $('#lieu').textContent = 'Position indisponible. Cherchez plutôt une ville.'; },
  { maximumAge: 3600000, timeout: 20000 },
));
$('#nulle-part').addEventListener('click', () => change({ lat: 0, lon: 0, place: '' }));

let typing = 0;
$('#ville').addEventListener('input', () => {
  clearTimeout(typing);
  typing = setTimeout(async () => {
    const name = $('#ville').value.trim(), list = $('#villes');
    if (name.length < 2) return list.replaceChildren();
    try {
      const { results = [] } = await (await fetch(`https://geocoding-api.open-meteo.com/v1/search?${new URLSearchParams({ name, count: 6, language: 'fr' })}`)).json();
      if (name !== $('#ville').value.trim()) return;
      list.replaceChildren(...results.map((city) => choice(city.name, [city.admin1, city.country].filter(Boolean).join(', '), () => {
        settle(city.latitude, city.longitude, cut(city.name, 40), city.timezone);
        $('#ville').value = '';
        list.replaceChildren();
      })));
      if (!results.length) list.replaceChildren('Aucune ville de ce nom.');
    } catch {
      list.replaceChildren('Recherche impossible sans Internet.');
    }
  }, 350);
});

// ---------------------------------------------------------------- apercu
const still = matchMedia('(prefers-reduced-motion: reduce)');
let last = 0, second = -1, format;

function tick() {                                           // une fois par seconde : l'heure et la meteo de l'horloge
  let parts = [-1, 0, 0];
  if (!horloge.reliee || Number(state.time)) {
    if (format?.zone !== settings.zone) {
      const options = { hour: 'numeric', minute: 'numeric', second: 'numeric', hourCycle: 'h23' };
      try { format = new Intl.DateTimeFormat('fr', { ...options, timeZone: settings.zone }); } catch { format = new Intl.DateTimeFormat('fr', options); }
      format.zone = settings.zone;
    }
    parts = format.formatToParts(Date.now() + ahead).filter((p) => p.type !== 'literal').map((p) => Number(p.value));
  }
  moteur.time(...parts);
  if ('code' in state && !still.matches) moteur.report({ code: Number(state.code), wind: Number(state.wind), day: Number(state.day) });
  else moteur.weather({});
}

function frame(t) {
  requestAnimationFrame(frame);
  if (t - last < 30) return;                                // trente images par seconde suffisent
  const dt = Math.min(0.1, (t - last) / 1000), now = Math.floor((Date.now() + ahead) / 1000);
  last = t;
  if (now !== second) { second = now; tick(); }
  const level = horloge.reliee && state.level ? state.level / 100 : Number(settings.bright) / 100 || 1;
  apercu.dessiner(moteur.render(dt), Math.sqrt(level));      // adouci : l'ecran, lui, ne s'assombrit pas avec la piece
}

for (const button of $$('[data-essai]')) {
  button.addEventListener('click', () => {
    const [sky, strength, wind, night, ice] = button.dataset.essai.split(',');
    moteur.essai({ sky, strength: strength / 100, wind: wind / 100, night: Number(night), ice: Number(ice) }, 20);
    if (horloge.reliee) order({ try: `${button.dataset.essai},20` });
  });
}

// ---------------------------------------------------------------- page
function show(name) {
  for (const panel of $$('.volet')) panel.hidden = panel.id !== name;
  for (const tab of $$('nav button')) tab.ariaCurrent = tab.dataset.volet === name ? 'page' : null;
}
for (const tab of $$('nav button')) tab.addEventListener('click', () => { show(tab.dataset.volet); scrollTo(0, 0); });

for (const { code, name } of moteur.languages) {
  const label = document.createElement('label');
  label.append(Object.assign(document.createElement('input'), { type: 'radio', name: 'lang', value: code }), name);
  $('#langues').append(label);
}
const continents = new Map();
for (const zone of Object.keys(fuseaux.zones)) {
  const [area, ...city] = zone.split('/');
  if (!continents.has(area)) continents.set(area, Object.assign(document.createElement('optgroup'), { label: area }));
  continents.get(area).append(new Option(city.join(', ').replaceAll('_', ' '), zone));
}
fields.zone.append(...continents.values());

addEventListener('beforeinstallprompt', (e) => {
  e.preventDefault();
  $('#installation').hidden = false;
  $('#installer').onclick = () => { e.prompt(); $('#installation').hidden = true; };
});
navigator.serviceWorker?.register('service.js');

if (rules[here]) change({ zone: here, tz: rules[here] });
showLink();
requestAnimationFrame(frame);
if (possible()) horloge.retrouver();
