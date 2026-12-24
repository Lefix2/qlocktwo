// Liaison Bluetooth avec l'horloge : appairage, lectures et ecritures l'une apres l'autre, reprise apres une coupure.
// Le protocole est decrit dans firmware/README.md.
const uuid = (n) => `56060f4${n}-29e1-4b59-b899-4340dd451354`;
const VALUES = { settings: 1, state: 2, command: 3, networks: 4 };
const encoder = new TextEncoder(), decoder = new TextDecoder();
const wait = (ms) => new Promise((done) => setTimeout(done, ms));

export const possible = () => 'bluetooth' in navigator;
export const cut = (text, size) => {                        // au plus `size` octets, sans couper un caractere
  const list = [...text];
  while (encoder.encode(list.join('')).length > size) list.pop();
  return list.join('');
};
export const lines = (values) => Object.entries(values).map(([key, value]) => `${key}=${value}`).join('\n');
export const parse = (text) => Object.fromEntries(text.split('\n').filter(Boolean).map((line) => {
  const i = line.indexOf('=');
  return [line.slice(0, i), line.slice(i + 1)];
}));

// Etats : seule, contact, appairage, reliee, perdue. Evenements : « etat », et « nouveau » avec le nom de ce qu'il faut relire.
export class Horloge extends EventTarget {
  etat = 'seule';
  motif = '';                                               // apres un echec : eteint, absente ou refus
  #device = null;
  #known = new WeakSet();                                   // horloges dont on suit deja les coupures
  #values = {};
  #queue = Promise.resolve();

  get reliee() { return this.etat === 'reliee'; }

  async choisir() {
    if (await navigator.bluetooth.getAvailability?.() === false) return this.#dire('seule', 'eteint');
    try {
      await this.#relier(await navigator.bluetooth.requestDevice({ filters: [{ services: [uuid(0)] }] }));
    } catch { /* fenetre de choix refermee */ }
  }

  async retrouver() {                                       // sans rien demander, si le navigateur garde les autorisations
    try {
      const [device] = await navigator.bluetooth.getDevices();
      if (device) await this.#relier(device);
    } catch { /* la plupart ne savent pas encore le faire */ }
  }

  async #relier(device) {
    if (this.#device && this.#device !== device) this.#device.gatt.disconnect();
    this.#device = device;
    if (!this.#known.has(device)) {
      this.#known.add(device);
      device.addEventListener('gattserverdisconnected', () => { if (device === this.#device && this.reliee) this.#reprendre(device); });
    }
    this.#dire('contact');
    try {
      await this.#ouvrir(device);
    } catch (e) {
      this.#renoncer(device, e.message === 'refus' ? 'refus' : 'absente');
    }
  }

  lire(name) {
    return this.#tour(async () => decoder.decode(await this.#values[name].readValue()));
  }

  ecrire(name, text) {
    return this.#tour(() => {
      const value = this.#values[name], bytes = encoder.encode(text);
      return value.writeValueWithResponse ? value.writeValueWithResponse(bytes) : value.writeValue(bytes);
    });
  }

  #dire(etat, motif = '') {
    this.etat = etat;
    this.motif = motif;
    this.dispatchEvent(new Event('etat'));
  }

  #tour(action) {                                           // une operation a la fois, le navigateur refuse les suivantes
    const result = this.#queue.then(action);
    this.#queue = result.catch(() => {});
    return result;
  }

  async #ouvrir(device) {
    const server = await Promise.race([device.gatt.connect(), wait(20000).then(() => { throw new Error('absente'); })]);
    const service = await server.getPrimaryService(uuid(0)), values = {};
    for (const [name, n] of Object.entries(VALUES)) values[name] = await service.getCharacteristic(uuid(n));
    this.#values = values;
    await this.#entrer(device);
    values.state.addEventListener('characteristicvaluechanged', () => {                 // aussi a chaque lecture : seuls les noms comptent
      const topic = decoder.decode(values.state.value);
      if (topic in VALUES) this.dispatchEvent(new CustomEvent('nouveau', { detail: topic }));
    });
    await this.#tour(() => values.state.startNotifications());
    this.#dire('reliee');
  }

  // Tout est chiffre : la premiere lecture fait demander le code par le telephone. Selon le systeme elle attend la fin de
  // l'appairage, ou echoue et il faut la refaire.
  async #entrer(device) {
    const first = this.etat === 'contact', end = Date.now() + 90000;
    const slow = setTimeout(() => first && this.#dire('appairage'), 2000);
    try {
      for (;;) {
        try {
          return await this.lire('settings');
        } catch {
          if (!device.gatt.connected || Date.now() > end) throw new Error('refus');
          if (first && this.etat === 'contact') this.#dire('appairage');
          await wait(1000);
        }
      }
    } finally {
      clearTimeout(slow);
    }
  }

  async #reprendre(device) {
    this.#dire('perdue');
    for (let delay = 500; device === this.#device && !this.reliee; delay = Math.min(delay * 2, 30000)) {
      await wait(delay);
      if (document.hidden) await new Promise((done) => document.addEventListener('visibilitychange', done, { once: true }));
      try {
        if (device === this.#device) await this.#ouvrir(device);
      } catch (e) {
        if (e.message === 'refus') return this.#renoncer(device, 'refus');            // l'horloge ne connait plus ce telephone
      }
    }
  }

  #renoncer(device, motif) {
    if (device !== this.#device) return;
    this.#device = null;
    device.gatt.disconnect();
    this.#dire('seule', motif);
  }
}
