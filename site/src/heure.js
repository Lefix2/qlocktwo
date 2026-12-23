// L'heure en francais, comme sur l'originale : quels caracteres et quels points allumer.
// places : {mot: [premiere cellule, longueur]}, tire de firmware/generated/ledmap.json.
const HOURS = ['MINUIT', 'H_UNE', 'H_DEUX', 'H_TROIS', 'H_QUATRE', 'H_CINQ', 'H_SIX', 'H_SEPT', 'H_HUIT', 'H_NEUF', 'H_DIX', 'H_ONZE', 'MIDI'];
const FIVES = [[], ['M_CINQ'], ['M_DIX'], ['ET_QUART', 'QUART'], ['VINGT'], ['VINGT', 'TIRET', 'M_CINQ'], ['ET_DEMIE', 'DEMIE'],
  ['MOINS', 'VINGT', 'TIRET', 'M_CINQ'], ['MOINS', 'VINGT'], ['MOINS', 'LE', 'QUART'], ['MOINS', 'M_DIX'], ['MOINS', 'M_CINQ']];

export function litCells(places, hour, minute) {
  const five = Math.floor(minute / 5), h = (hour + (five > 6 ? 1 : 0)) % 24, name = h > 12 ? h - 12 : h;
  const words = ['IL', 'EST', HOURS[name], ...FIVES[five]];
  if (name !== 0 && name !== 12) words.push(name === 1 ? 'HEURE' : 'HEURES');
  const cells = words.flatMap((w) => {
    const [first, n] = places[w];
    const count = w === 'DEMIE' && (name === 0 || name === 12) ? n - 1 : n;      // "midi et demi"
    return Array.from({ length: count }, (_, k) => first + k);
  });
  for (let k = 0; k < minute % 5; k++) cells.push(110 + k);
  return cells;
}
