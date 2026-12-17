import { describe, it, expect } from 'vitest';
import { num, chain, generate, pythonSyntaxErrors } from './helpers.js';

const codes = [];
function check(id, blocks, vars) {
  const r = generate(blocks, vars);
  codes.push({ id, code: r.full });
  return r;
}
const pin = (type, fields, extra = {}) => ({ type, fields, ...extra });

describe('Pengujian generator blok ke Python', () => {
  it('G01 set pin mode OUTPUT', () => {
    expect(check('G01', pin('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' })).program).toBe("pinMode(13, 'OUTPUT')\n");
  });
  it('G02 set pin mode INPUT_PULLUP', () => {
    expect(check('G02', pin('arduino_pin_mode', { PIN: '2', MODE: 'INPUT_PULLUP' })).program).toBe("pinMode(2, 'INPUT_PULLUP')\n");
  });
  it('G03 digital write HIGH', () => {
    expect(check('G03', pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })).program).toBe("digitalWrite(13, 'HIGH')\n");
  });
  it('G04 digital write LOW', () => {
    expect(check('G04', pin('arduino_digital_write', { PIN: '13', STATE: 'LOW' })).program).toBe("digitalWrite(13, 'LOW')\n");
  });
  it('G05 digital read (nilai)', () => {
    const r = check('G05', { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: pin('arduino_digital_read', { PIN: '2' }) } } }, ['nilai']);
    expect(r.program).toContain('nilai = digitalRead(2)');
  });
  it('G06 analog read A0', () => {
    const r = check('G06', { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: pin('arduino_analog_read', { PIN: 'A0' }) } } }, ['nilai']);
    expect(r.program).toContain("nilai = analogRead('A0')");
  });
  it('G07 analog write (PWM) pin 9 nilai 128', () => {
    expect(check('G07', pin('arduino_analog_write', { PIN: '9' }, { inputs: { VALUE: num(128) } })).program).toBe('analogWrite(9, 128)\n');
  });
  it('G08 wait 1000 ms', () => {
    expect(check('G08', { type: 'arduino_delay', inputs: { MS: num(1000) } }).program).toBe('delay(1000)\n');
  });
  it('G09 play tone pin 8 440 Hz', () => {
    expect(check('G09', pin('arduino_tone', { PIN: '8' }, { inputs: { FREQUENCY: num(440) } })).program).toBe('tone(8, 440)\n');
  });
  it('G10 play tone dengan durasi 500 ms', () => {
    expect(check('G10', pin('arduino_tone_duration', { PIN: '8' }, { inputs: { FREQUENCY: num(440), DURATION: num(500) } })).program).toBe('tone(8, 440, 500)\n');
  });
  it('G11 stop tone', () => {
    expect(check('G11', pin('arduino_no_tone', { PIN: '8' })).program).toBe('noTone(8)\n');
  });
  it('G12 baca sensor ultrasonik trig 7 echo 6', () => {
    const r = check('G12', { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: pin('arduino_ultrasonic_read', { TRIG_PIN: '7', ECHO_PIN: '6' }) } } }, ['jarak']);
    expect(r.program).toContain('jarak = readUltrasonic(7, 6)');
  });
  it('G13 servo pin 9 ke 90 derajat', () => {
    expect(check('G13', pin('arduino_servo_write', { PIN: '9' }, { inputs: { ANGLE: num(90) } })).program).toBe('servoWrite(9, 90)\n');
  });
  it('G14 tombol ditekan (INPUT_PULLUP) pada kondisi if', () => {
    const r = check('G14', { type: 'controls_if', inputs: { IF0: { block: pin('arduino_button_pressed', { PIN: '2' }) }, DO0: { block: pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }) } } });
    expect(r.program).toBe("if digitalRead(2) == 0:\n  digitalWrite(13, 'HIGH')\n");
  });
  it('G15 timer millis', () => {
    const r = check('G15', { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: { type: 'arduino_millis' } } } }, ['t']);
    expect(r.program).toContain('t = millis()');
  });
  it('G16 map 512 dari 0-1023 ke 0-255', () => {
    const r = check('G16', { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: { type: 'arduino_map', inputs: { VALUE: num(512), FROM_LOW: num(0), FROM_HIGH: num(1023), TO_LOW: num(0), TO_HIGH: num(255) } } } } }, ['x']);
    expect(r.program).toContain('x = ((512 - 0) * (255 - 0) / (1023 - 0) + 0)');
  });
  it('G17 when program starts membungkus blok di dalam fungsi dan memanggil start_events()', () => {
    const r = check('G17', chain({ type: 'event_when_start' }, pin('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' })));
    expect(r.program).toContain("def on_start():\n  pinMode(13, 'OUTPUT')\nwhen_start(on_start)");
    expect(r.program.trim().endsWith('start_events()')).toBe(true);
  });
  it('G18 when key pressed (space)', () => {
    const r = check('G18', chain(pin('event_when_key', { KEY: 'space' }), pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })));
    expect(r.program).toContain('def on_key_space():');
    expect(r.program).toContain("when_key_pressed('space', on_key_space)");
  });
  it('G19 when pin goes LOW (FALLING)', () => {
    const r = check('G19', chain(pin('event_when_pin', { PIN: '2', EDGE: 'FALLING' }), pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })));
    expect(r.program).toContain("when_pin(2, 'FALLING', on_pin_2)");
  });
  it('G20 when I receive + broadcast + broadcast and wait', () => {
    const r = check('G20', [
      chain(pin('event_when_message', { MESSAGE: 'halo' }), pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' })),
      chain({ type: 'event_when_start' }, pin('event_broadcast', { MESSAGE: 'halo' }), pin('event_broadcast_wait', { MESSAGE: 'halo' })),
    ]);
    expect(r.program).toContain("when_message('halo', on_message)");
    expect(r.program).toContain("broadcast('halo')");
    expect(r.program).toContain("broadcast_and_wait('halo')");
  });
  it('G21 variabel yang dipakai di dalam event dideklarasikan global', () => {
    const r = check('G21', chain({ type: 'event_when_start' }, { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: num(5) } }), ['skor']);
    expect(r.program).toContain('global skor');
    expect(r.program).toContain('skor = 5');
  });
  it('G22 forever menjadi while True dengan _tick()', () => {
    const r = check('G22', { type: 'control_forever', inputs: { DO: { block: pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }) } } });
    expect(r.program).toBe("while True:\n  digitalWrite(13, 'HIGH')\n  _tick()\n");
  });
  it('G23 wait 2 seconds menjadi delay(2 * 1000)', () => {
    expect(check('G23', { type: 'control_wait_seconds', inputs: { SECONDS: num(2) } }).program).toBe('delay(2 * 1000)\n');
  });
  it('G24 wait until tombol ditekan', () => {
    const r = check('G24', { type: 'control_wait_until', inputs: { CONDITION: { block: pin('arduino_button_pressed', { PIN: '2' }) } } });
    expect(r.program).toBe('while not (digitalRead(2) == 0):\n  _tick()\n');
  });
  it('G25 stop all', () => {
    expect(check('G25', { type: 'control_stop_all' }).program).toBe('stop_all()\n');
  });
  it('G26 if-else dengan perbandingan jarak < 20', () => {
    const r = check('G26', {
      type: 'controls_if', extraState: { hasElse: true },
      inputs: {
        IF0: { block: { type: 'logic_compare', fields: { OP: 'LT' }, inputs: { A: { block: { type: 'variables_get', fields: { VAR: { id: 'v1' } } } }, B: num(20) } } },
        DO0: { block: pin('arduino_servo_write', { PIN: '9' }, { inputs: { ANGLE: num(90) } }) },
        ELSE: { block: pin('arduino_servo_write', { PIN: '9' }, { inputs: { ANGLE: num(0) } }) },
      },
    }, ['jarak']);
    expect(r.program).toContain('if jarak < 20:\n  servoWrite(9, 90)\nelse:\n  servoWrite(9, 0)');
  });
  it('G27 repeat 10 kali', () => {
    const r = check('G27', { type: 'controls_repeat_ext', inputs: { TIMES: num(10), DO: { block: pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }) } } });
    expect(r.program).toContain('for count in range(10):');
  });
  it('G28 operasi aritmetika 3 + 4', () => {
    const r = check('G28', { type: 'variables_set', fields: { VAR: { id: 'v1' } }, inputs: { VALUE: { block: { type: 'math_arithmetic', fields: { OP: 'ADD' }, inputs: { A: num(3), B: num(4) } } } } }, ['x']);
    expect(r.program).toContain('x = 3 + 4');
  });
  it('G29 program kedip LED (contoh Gambar 3.7) menghasilkan lima baris berurutan', () => {
    const r = check('G29', chain(
      pin('arduino_pin_mode', { PIN: '13', MODE: 'OUTPUT' }),
      { type: 'arduino_delay', inputs: { MS: num(1000) } },
      pin('arduino_digital_write', { PIN: '13', STATE: 'HIGH' }),
      { type: 'arduino_delay', inputs: { MS: num(1000) } },
      pin('arduino_digital_write', { PIN: '13', STATE: 'LOW' }),
    ));
    expect(r.program).toBe("pinMode(13, 'OUTPUT')\ndelay(1000)\ndigitalWrite(13, 'HIGH')\ndelay(1000)\ndigitalWrite(13, 'LOW')\n");
  });
  it('G30 hasil generate dapat dikompilasi sebagai kode Python yang valid', () => {
    const bad = pythonSyntaxErrors(codes);
    if (bad === null) { console.warn('Python tidak ditemukan, pemeriksaan sintaks dilewati'); return; }
    expect(bad).toEqual([]);
  });
});
