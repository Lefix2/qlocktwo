// navigator.bluetooth tel que Chrome le presente, relie a un telephone virtuel : voir application.py.
// La page d'essai fournit window.pont ; window.lien dit ce que ferait le systeme : « known » s'il connait deja l'horloge,
// « mac » si la lecture echoue pendant l'appairage. window.coupure = true : la liaison se coupe a la prochaine ecriture.
(() => {
  const NAMES = { 1: 'settings', 2: 'state', 3: 'command', 4: 'networks' };
  const fail = (text) => { throw new DOMException(text, 'NetworkError'); };
  let busy = false;
  window.fautes = [];

  async function call(op, name, text) {
    const answer = JSON.parse(await window.pont(JSON.stringify({ op, name, text, bond: window.lien })));
    if ('error' in answer) fail(`GATT operation failed : ${answer.error}`);
    return answer.text;
  }
  async function gatt(...order) {                          // Chrome refuse deux operations a la fois
    if (busy) { window.fautes.push(`deux operations a la fois : ${order[0]}`); fail('GATT operation already in progress.'); }
    busy = true;
    try { return await call(...order); } finally { busy = false; }
  }

  class Characteristic extends EventTarget {
    constructor(name) { super(); this.name = name; }
    changed(text) {
      this.value = new DataView(new TextEncoder().encode(text).buffer);
      this.dispatchEvent(new Event('characteristicvaluechanged'));
    }
    async readValue() { this.changed(await gatt('read', this.name)); return this.value; }
    async writeValueWithResponse(bytes) {
      if (window.coupure) { window.coupure = false; await call('disconnect'); fail('GATT Server is disconnected.'); }
      await gatt('write', this.name, new TextDecoder().decode(bytes));
    }
    async startNotifications() { await gatt('notify'); return this; }
  }

  const values = {}, device = new EventTarget();
  const service = { getCharacteristic: async (id) => (values[NAMES[id[7]]] = new Characteristic(NAMES[id[7]])) };
  device.gatt = {
    connected: false,
    async connect() { await call('connect'); this.connected = true; return { getPrimaryService: async () => service }; },
    disconnect() { if (this.connected) call('disconnect').catch(() => {}); },
  };
  window.evenement = ({ event, text }) => {
    if (event === 'value') values.state?.changed(text);
    if (event === 'gone') { device.gatt.connected = false; device.dispatchEvent(new Event('gattserverdisconnected')); }
  };
  Object.defineProperty(navigator, 'bluetooth', { value: { getAvailability: async () => true, requestDevice: async () => device } });
})();
