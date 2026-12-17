import { describe, it, expect } from 'vitest';
import { evaluate, LED_BURN_A } from '../src/simulator/circuit/engine.js';
import { BoardModel } from '../src/simulator/circuit/boardModel.js';
import {
  PRESETS, emptyCircuit, normalizeCircuit, addPart, addWire, removePart, movePart, setProp, WORLD,
} from '../src/simulator/circuit/circuitState.js';

const W = (id, a, ap, b, bp) => ({ id, from: { part: a, pin: ap }, to: { part: b, pin: bp }, color: '#000' });
const uno = { id: 'uno', type: 'arduino', x: 250, y: 330, props: {} };
const ledCircuit = ({ resistor = 220, color = 'red', reversed = false } = {}) => {
  const parts = [uno, { id: 'led1', type: 'led', x: 260, y: 130, props: { color } }];
  const wires = [];
  const a = reversed ? 'cathode' : 'anode';
  const k = reversed ? 'anode' : 'cathode';
  if (resistor) {
    parts.push({ id: 'r1', type: 'resistor', x: 140, y: 150, props: { ohms: resistor } });
    wires.push(W('w1', 'uno', '13', 'r1', 'a'), W('w2', 'r1', 'b', 'led1', a));
  } else {
    wires.push(W('w1', 'uno', '13', 'led1', a));
  }
  wires.push(W('w3', 'led1', k, 'uno', 'GND_T'));
  return { parts, wires };
};
const board = (c) => new BoardModel(c);

describe('Pengujian engine rangkaian dan BoardModel', () => {
  it('S01 LED + resistor 220 ohm, pin 13 HIGH: menyala, arus aman', () => {
    const b = board(ledCircuit()); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    const led = b.result.leds.led1;
    expect(led.on).toBe(true); expect(led.burned).toBe(false);
    // hitung manual: (5 - 1.9) / (25 + 220 + 15) = 11,9 mA
    expect(led.current).toBeGreaterThan(0.0114); expect(led.current).toBeLessThan(0.0124);
    expect(b.result.warnings).toEqual([]);
  });
  it('S02 LED pin 13 LOW: padam', () => {
    const b = board(ledCircuit()); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'LOW');
    expect(b.result.leds.led1.on).toBe(false);
  });
  it('S03 LED tanpa resistor: terbakar dan muncul peringatan', () => {
    const b = board(ledCircuit({ resistor: 0 })); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    expect(b.result.leds.led1.current).toBeGreaterThan(LED_BURN_A);
    expect(b.result.leds.led1.burned).toBe(true);
    expect(b.result.warnings.join(' ')).toMatch(/terbakar/);
  });
  it('S04 LED terpasang terbalik (polaritas salah): tidak menyala dan tidak terbakar', () => {
    const b = board(ledCircuit({ reversed: true })); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    expect(b.result.leds.led1.on).toBe(false); expect(b.result.leds.led1.burned).toBe(false);
  });
  it('S05 LED yang sudah terbakar tetap rusak sampai board di-reset', () => {
    const b = board(ledCircuit({ resistor: 0 })); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH'); b.digitalWrite(13, 'LOW');
    expect(b.result.leds.led1.burned).toBe(true);
    b.reset();
    expect(b.result.leds.led1.burned).toBe(false);
  });
  it('S06 resistor 10 kohm: LED sangat redup (kurang dari 10 persen)', () => {
    const b = board(ledCircuit({ resistor: 10000 })); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    expect(b.result.leds.led1.brightness).toBeLessThan(0.1);
  });
  it('S07 analogWrite 128 (PWM): kecerahan sekitar setengah dari penuh', () => {
    const b = board(ledCircuit()); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    const full = b.result.leds.led1.brightness;
    b.analogWrite(13, 128);
    expect(b.result.leds.led1.brightness / full).toBeGreaterThan(0.45);
    expect(b.result.leds.led1.brightness / full).toBeLessThan(0.55);
  });
  it('S08 warna LED mempengaruhi tegangan maju: biru (3 V) tetap menyala dengan 220 ohm', () => {
    const b = board(ledCircuit({ color: 'blue' })); b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    expect(b.result.leds.led1.on).toBe(true);
    // hitung manual: (5 - 3.0) / (25 + 220 + 15) = 7,7 mA
    expect(b.result.leds.led1.current).toBeGreaterThan(0.0072); expect(b.result.leds.led1.current).toBeLessThan(0.0082);
  });
  it('S09 tombol + INPUT_PULLUP: dibaca 1 saat dilepas, 0 saat ditekan', () => {
    const b = board(PRESETS.button.circuit()); b.pinMode(2, 'INPUT_PULLUP');
    expect(b.digitalRead(2)).toBe(1);
    b.setPartProp('btn1', 'pressed', true);
    expect(b.digitalRead(2)).toBe(0);
    b.setPartProp('btn1', 'pressed', false);
    expect(b.digitalRead(2)).toBe(1);
  });
  it('S10 watchPin FALLING terpanggil saat tombol ditekan, tidak saat dilepas', () => {
    const b = board(PRESETS.button.circuit()); b.pinMode(2, 'INPUT_PULLUP');
    let n = 0; b.watchPin(2, 'FALLING', () => n++);
    b.setPartProp('btn1', 'pressed', true); expect(n).toBe(1);
    b.setPartProp('btn1', 'pressed', false); expect(n).toBe(1);
  });
  it('S11 potensiometer pada A0: 0 / 0.5 / 1 menghasilkan sekitar 0 / 512 / 1023', () => {
    const c = {
      parts: [uno, { id: 'pot1', type: 'pot', x: 400, y: 100, props: { value: 0, ohms: 10000 } }],
      wires: [W('w1', 'pot1', 'one', 'uno', '5V'), W('w2', 'pot1', 'two', 'uno', 'GND_1'), W('w3', 'pot1', 'wiper', 'uno', 'A0')],
    };
    const b = board(c);
    const read = (v) => { b.setPartProp('pot1', 'value', v); return b.analogRead('A0'); };
    const lo = read(0), mid = read(0.5), hi = read(1);
    const swapped = lo > hi; // arah putaran tergantung pemasangan kaki 1 dan 2
    const [a0, a1] = swapped ? [hi, lo] : [lo, hi];
    expect(a0).toBeLessThan(40); expect(a1).toBeGreaterThan(980);
    expect(Math.abs(mid - 512)).toBeLessThan(40);
  });
  it('S11b ambang digitalRead 2,5 V: wiper 1,5 V terbaca 0, wiper 4 V terbaca 1', () => {
    const c = {
      parts: [uno, { id: 'pot1', type: 'pot', x: 400, y: 100, props: { value: 0.3, ohms: 10000 } }],
      wires: [W('w1', 'pot1', 'one', 'uno', '5V'), W('w2', 'pot1', 'two', 'uno', 'GND_1'), W('w3', 'pot1', 'wiper', 'uno', '2')],
    };
    const b = board(c); b.pinMode(2, 'INPUT');
    const r = [0.3, 0.8].map((v) => { b.setPartProp('pot1', 'value', v); return b.digitalRead(2); });
    expect(new Set(r)).toEqual(new Set([0, 1]));
    expect(r[0]).not.toBe(r[1]);
  });
  it('S12 buzzer: berbunyi saat tone() pada pin 8, diam setelah noTone()', () => {
    const b = board(PRESETS.sensor.circuit()); b.pinMode(8, 'OUTPUT'); b.digitalWrite(8, 'HIGH');
    b.tonePin(8, 440);
    expect(b.result.buzzers.buz1).toMatchObject({ sounding: true, freq: 440, pin: '8' });
    b.noTone(8);
    expect(b.result.buzzers.buz1.sounding).toBe(false);
  });
  it('S13 servo: sudut mengikuti servoWrite saat daya 5V terpasang', () => {
    const b = board(PRESETS.sensor.circuit()); b.servoWrite(9, 90);
    expect(b.result.servos.servo1).toMatchObject({ powered: true, angle: 90 });
    b.servoWrite(9, 400); // di luar rentang dibatasi ke 180
    expect(b.result.servos.servo1.angle).toBe(180);
  });
  it('S14 servo tanpa kabel daya: tidak aktif (angle null)', () => {
    const c = PRESETS.sensor.circuit();
    c.wires = c.wires.filter((w) => !(w.from.part === 'servo1' && w.from.pin === 'vcc'));
    const b = board(c); b.servoWrite(9, 90);
    expect(b.result.servos.servo1.powered).toBe(false); expect(b.result.servos.servo1.angle).toBeNull();
  });
  it('S15 ultrasonik: membaca jarak 100 (bawaan), 25 setelah diubah, 0 jika pin salah atau tanpa daya', () => {
    const b = board(PRESETS.sensor.circuit());
    expect(b.readUltrasonic(7, 6)).toBe(100);
    b.setPartProp('us1', 'distance', 25); expect(b.readUltrasonic(7, 6)).toBe(25);
    expect(b.readUltrasonic(7, 5)).toBe(0);
    const c = PRESETS.sensor.circuit();
    c.wires = c.wires.filter((w) => !(w.from.part === 'us1' && w.from.pin === 'vcc'));
    expect(board(c).readUltrasonic(7, 6)).toBe(0);
  });
  it('S16 korsleting 5V ke GND: peringatan muncul', () => {
    const b = board({ parts: [uno], wires: [W('w1', 'uno', '5V', 'uno', 'GND_1')] });
    expect(b.result.warnings.join(' ')).toMatch(/Korsleting/);
  });
  it('S17 pin OUTPUT dihubungkan langsung ke GND: arus berlebih dilaporkan', () => {
    const b = board({ parts: [uno], wires: [W('w1', 'uno', '13', 'uno', 'GND_T')] });
    b.pinMode(13, 'OUTPUT'); b.digitalWrite(13, 'HIGH');
    expect(b.result.warnings.join(' ')).toMatch(/arus berlebih/);
  });
  it('S18 ketiga preset menghasilkan hasil evaluasi tanpa peringatan', () => {
    for (const key of Object.keys(PRESETS)) {
      const b = board(PRESETS[key].circuit());
      expect(b.result.warnings, key).toEqual([]);
    }
  });
});

describe('Pengujian state rangkaian (circuitState)', () => {
  it('C01 rangkaian kosong hanya berisi Arduino Uno', () => {
    expect(emptyCircuit().parts.map((p) => p.id)).toEqual(['uno']);
  });
  it('C02 normalizeCircuit memulihkan data tanpa Uno menjadi rangkaian kosong', () => {
    expect(normalizeCircuit({ parts: [], wires: [] }).parts[0].id).toBe('uno');
    expect(normalizeCircuit(null).parts[0].id).toBe('uno');
  });
  it('C03 addPart menempel ke grid 5 px dan berada di dalam area kerja', () => {
    const c = addPart(emptyCircuit(), 'led', { x: 123, y: 98 });
    const p = c.parts.find((x) => x.type === 'led');
    expect(p.x % 5).toBe(0); expect(p.y % 5).toBe(0);
    const far = addPart(emptyCircuit(), 'led', { x: 99999, y: 99999 }).parts.find((x) => x.type === 'led');
    expect(far.x).toBeLessThanOrEqual(WORLD.w); expect(far.y).toBeLessThanOrEqual(WORLD.h);
  });
  it('C04 addWire menolak kabel duplikat, ujung yang sama, dan pin yang tidak ada', () => {
    let c = addPart(emptyCircuit(), 'led', { x: 100, y: 100 });
    const id = c.parts.find((p) => p.type === 'led').id;
    const from = { part: 'uno', pin: '13' }, to = { part: id, pin: 'anode' };
    const c1 = addWire(c, from, to);
    expect(c1.wires.length).toBe(1);
    expect(addWire(c1, from, to).wires.length).toBe(1);
    expect(addWire(c1, to, from).wires.length).toBe(1);
    expect(addWire(c1, from, from).wires.length).toBe(1);
    expect(addWire(c1, from, { part: id, pin: 'tidakada' }).wires.length).toBe(1);
  });
  it('C05 removePart menghapus komponen beserta kabelnya, dan Uno tidak bisa dihapus', () => {
    let c = addPart(emptyCircuit(), 'led', { x: 100, y: 100 });
    const id = c.parts.find((p) => p.type === 'led').id;
    c = addWire(c, { part: 'uno', pin: '13' }, { part: id, pin: 'anode' });
    c = removePart(c, id);
    expect(c.parts.some((p) => p.id === id)).toBe(false); expect(c.wires.length).toBe(0);
    expect(removePart(c, 'uno').parts.some((p) => p.id === 'uno')).toBe(true);
  });
  it('C06 setProp dan movePart mengubah komponen yang dituju saja', () => {
    let c = addPart(emptyCircuit(), 'resistor', { x: 100, y: 100 });
    const id = c.parts.find((p) => p.type === 'resistor').id;
    c = setProp(c, id, 'ohms', 1000); c = movePart(c, id, 200, 200);
    const r = c.parts.find((p) => p.id === id);
    expect(r.props.ohms).toBe(1000); expect(r.x).toBe(200);
    expect(c.parts.find((p) => p.id === 'uno').x).toBe(emptyCircuit().parts[0].x);
  });
  it('C07 rangkaian dapat disimpan sebagai JSON (workspace_json.__circuit) dan dimuat kembali dengan hasil sama', () => {
    const c = PRESETS.sensor.circuit();
    const restored = normalizeCircuit(JSON.parse(JSON.stringify({ blocks: {}, __circuit: c })).__circuit);
    expect(restored).toEqual(c);
    const a = board(c).result, b = board(restored).result;
    expect(b.pinVoltage).toEqual(a.pinVoltage);
  });
});
