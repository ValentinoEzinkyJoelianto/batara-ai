import { describe, it, expect, beforeAll } from 'vitest';
import { num, chain, generate, loadSkulpt, sleep } from './helpers.js';
import { BoardModel } from '../src/simulator/circuit/boardModel.js';
import { createRuntime } from '../src/simulator/pythonRuntime.js';
import { spawnSync } from 'node:child_process';
import { PRESETS } from '../src/simulator/circuit/circuitState.js';

beforeAll(() => loadSkulpt());

const f = (type, fields, extra = {}) => ({ type, fields, ...extra });
const setVar = (value) => ({ type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: value } } });
const setup = (preset) => {
  const events = [], errors = [];
  const b = new BoardModel(PRESETS[preset].circuit());
  const rt = createRuntime({ board: b, onError: (e) => errors.push(e) });
  return { b, rt, events, errors };
};
const led = (b) => b.result.leds.led1;

describe('Pengujian alur lengkap: blok, Python, runtime Skulpt, board virtual', () => {
  it('E01 program kedip LED (blok lengkap) menyalakan lalu mematikan LED sesuai urutan', async () => {
    const { b, rt, errors } = setup('blink');
    const seq = [];
    const orig = b.onChange; b.onChange = (r) => { const on = r.leds.led1.on; if (seq[seq.length - 1] !== on) seq.push(on); orig(r); };
    const { program } = generate(chain(
      f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }),
      f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }),
      { type: 'arduino_delay', inputs: { MS: num(80) } },
      f('arduino_digital_write', { PIN: '13', STATE: 'LOW' }),
      { type: 'arduino_delay', inputs: { MS: num(80) } },
    ));
    await rt.run(program);
    expect(errors).toEqual([]);
    expect(seq).toEqual([false, true, false]);
  });

  it('E02 forever + if: LED mengikuti tombol (ditekan menyala, dilepas padam)', async () => {
    const { b, rt, errors } = setup('button');
    const { program } = generate(chain(
      f('arduino_pin_mode', { PIN: '2', MODE: 'INPUT_PULLUP' }),
      f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }),
      { type: 'control_forever', inputs: { DO: { block: {
        type: 'controls_if', extraState: { hasElse: true },
        inputs: {
          IF0: { block: f('arduino_button_pressed', { PIN: '2' }) },
          DO0: { block: f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }) },
          ELSE: { block: f('arduino_digital_write', { PIN: '13', STATE: 'LOW' }) },
        } } } } },
    ));
    const p = rt.run(program);
    await sleep(100); expect(led(b).on).toBe(false);
    b.setPartProp('btn1', 'pressed', true); await sleep(100); expect(led(b).on).toBe(true);
    b.setPartProp('btn1', 'pressed', false); await sleep(100); expect(led(b).on).toBe(false);
    rt.stop(); await p;
    expect(errors).toEqual([]);
  });

  it('E03 sensor jarak mengendalikan servo: jarak 10 membuat servo 90, jarak 50 membuat servo 0', async () => {
    const { b, rt, errors } = setup('sensor');
    const { program } = generate(chain(
      { type: 'control_forever', inputs: { DO: { block: chain(
        setVar(f('arduino_ultrasonic_read', { TRIG_PIN: '7', ECHO_PIN: '6' })),
        {
          type: 'controls_if', extraState: { hasElse: true },
          inputs: {
            IF0: { block: { type: 'logic_compare', fields: { OP: 'LT' }, inputs: { A: { block: { type: 'variables_get', fields: { VAR: { id: 'v1' } } } }, B: num(20) } } },
            DO0: { block: f('arduino_servo_write', { PIN: '9' }, { inputs: { ANGLE: num(90) } }) },
            ELSE: { block: f('arduino_servo_write', { PIN: '9' }, { inputs: { ANGLE: num(0) } }) },
          },
        }) } } },
    ), ['jarak']);
    const p = rt.run(program);
    b.setPartProp('us1', 'distance', 10); await sleep(120);
    expect(b.result.servos.servo1.angle).toBe(90);
    b.setPartProp('us1', 'distance', 50); await sleep(120);
    expect(b.result.servos.servo1.angle).toBe(0);
    rt.stop(); await p;
    expect(errors).toEqual([]);
  });

  it('E04 tone dengan durasi: buzzer berbunyi lalu berhenti setelah durasi habis', async () => {
    const { b, rt, errors } = setup('sensor');
    const { program } = generate(chain(
      f('arduino_pin_mode', { PIN: '8', MODE: 'OUTPUT' }),
      f('arduino_digital_write', { PIN: '8', STATE: 'HIGH' }),
      f('arduino_tone_duration', { PIN: '8' }, { inputs: { FREQUENCY: num(440), DURATION: num(150) } }),
    ));
    const p = rt.run(program);
    await sleep(60); expect(b.result.buzzers.buz1.sounding).toBe(true);
    await p; await sleep(20);
    expect(b.result.buzzers.buz1.sounding).toBe(false);
    expect(errors).toEqual([]);
  });

  it('E05 event when key pressed (space): LED menyala hanya setelah tombol keyboard ditekan', async () => {
    const { b, rt, errors } = setup('blink');
    const { program } = generate([
      chain(f('event_when_start', {}), f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' })),
      chain(f('event_when_key', { KEY: 'space' }), f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })),
    ]);
    const p = rt.run(program);
    await sleep(80); expect(led(b).on).toBe(false);
    rt.sendKey(' '); await sleep(80); expect(led(b).on).toBe(true);
    rt.stop(); await p;
    expect(errors).toEqual([]);
  });

  it('E06 broadcast: pesan dari satu skrip memicu skrip penerima', async () => {
    const { b, rt, errors } = setup('blink');
    const { program } = generate([
      chain(f('event_when_start', {}), f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }), f('event_broadcast', { MESSAGE: 'nyala' })),
      chain(f('event_when_message', { MESSAGE: 'nyala' }), f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })),
    ]);
    const p = rt.run(program);
    await sleep(100); expect(led(b).on).toBe(true);
    rt.stop(); await p;
    expect(errors).toEqual([]);
  });

  it('E07 when pin goes LOW (FALLING): LED menyala saat tombol ditekan', async () => {
    const { b, rt, errors } = setup('button');
    const { program } = generate([
      chain(f('event_when_start', {}), f('arduino_pin_mode', { PIN: '2', MODE: 'INPUT_PULLUP' }), f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' })),
      chain(f('event_when_pin', { PIN: '2', EDGE: 'FALLING' }), f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })),
    ]);
    const p = rt.run(program);
    await sleep(80); expect(led(b).on).toBe(false);
    b.setPartProp('btn1', 'pressed', true); await sleep(80); expect(led(b).on).toBe(true);
    rt.stop(); await p;
    expect(errors).toEqual([]);
  });

  it('E08 tombol Stop menghentikan loop forever: tidak ada perubahan keadaan lagi dan runtime berhenti', async () => {
    const { b, rt, errors } = setup('blink');
    let changes = 0;
    const { program } = generate(chain(
      f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }),
      { type: 'control_forever', inputs: { DO: { block: chain(
        f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }), { type: 'arduino_delay', inputs: { MS: num(20) } },
        f('arduino_digital_write', { PIN: '13', STATE: 'LOW' }), { type: 'arduino_delay', inputs: { MS: num(20) } }) } } },
    ));
    const p = rt.run(program);
    await sleep(100);
    rt.stop(); await p;
    const orig = b.onChange; b.onChange = (r) => { changes++; orig(r); };
    await sleep(150);
    expect(changes).toBe(0); expect(rt.isRunning()).toBe(false);
    expect(errors).toEqual([]);
  });

  it('E09 blok stop all di akhir program menghentikan eksekusi dan keadaan pin terakhir dipertahankan', async () => {
    const { b, rt, errors } = setup('blink');
    const { program } = generate(chain(
      f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }),
      f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }),
      { type: 'arduino_delay', inputs: { MS: num(30) } },
      { type: 'control_stop_all' },
    ));
    await rt.run(program);
    expect(rt.isRunning()).toBe(false);
    expect(led(b).on).toBe(true);
    expect(errors).toEqual([]);
  });

  it('E10 kesalahan Python dilaporkan lewat onError (variabel belum didefinisikan)', async () => {
    const { rt, errors } = setup('blink');
    await rt.run('digitalWrite(13, tidak_ada)\n');
    expect(errors.length).toBe(1); expect(errors[0]).toMatch(/NameError|not defined/i);
  });

  it('E11 LED tanpa resistor dari program blok: LED terbakar dan peringatan tampil di hasil', async () => {
    const { b, rt, errors } = setup('blink');
    b.setCircuit({ ...b.circuit, parts: b.circuit.parts.filter((p) => p.id !== 'r1'), wires: [
      { id: 'a', from: { part: 'uno', pin: '13' }, to: { part: 'led1', pin: 'anode' }, color: '#000' },
      { id: 'c', from: { part: 'led1', pin: 'cathode' }, to: { part: 'uno', pin: 'GND_T' }, color: '#000' } ] });
    const { program } = generate(chain(f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }), f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })));
    await rt.run(program);
    expect(led(b).burned).toBe(true);
    expect(b.result.warnings.join(' ')).toMatch(/terbakar/);
    expect(errors).toEqual([]);
  });

  it('E12 menjalankan ulang (Run kedua) mereset board: LED yang terbakar pulih', async () => {
    const { b, rt } = setup('blink');
    b.dead.add('led1'); b.recompute();
    await rt.run('pass\n');
    expect(b.dead.size).toBe(0);
  });

  it('E13 kode lengkap (dengan shim) berjalan di simulator dan shim dilewati karena fungsi simulator sudah ada', async () => {
    const { b, rt, errors } = setup('blink');
    const { full } = generate(chain(f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }), f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })));
    expect(full).toMatch(/# batara:start[\s\S]*# batara:end/);
    await rt.run(full);
    expect(errors).toEqual([]);
    expect(led(b).on).toBe(true);
  });

  it('E14 kode lengkap yang sama berjalan di Python biasa (shim aktif) dan mencetak log pin', () => {
    const { full } = generate(chain(f('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }), f('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })));
    let out = null;
    for (const exe of ['python3', 'python']) {
      const r = spawnSync(exe, ['-c', full], { encoding: 'utf8' });
      if (r.status === 0) { out = r.stdout; break; }
    }
    expect(out).not.toBeNull();
    expect(out).toContain('[pinMode] pin 13 = OUTPUT');
    expect(out).toContain('[digitalWrite] pin 13 -> HIGH');
  });
});
