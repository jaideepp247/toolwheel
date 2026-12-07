// gjs -m tests/test_tap.js — unit tests for the Shell extension's tap detector.
import {TapDetector, SHIFT, CONTROL, ALT} from '../extensions/gnome-shell/toolwheel@jaideepp247.github.io/tap.js';

let failures = 0;
function check(name, got, want) {
    const ok = JSON.stringify(got) === JSON.stringify(want);
    if (!ok)
        failures++;
    print(`${ok ? 'ok  ' : 'FAIL'} ${name}${ok ? '' : `: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`}`);
}
const run = (seq, initial = 0) => {
    const t = new TapDetector(initial);
    return seq.map(m => t.feed(m)).filter(Boolean);
};
const NUMLOCK = 1 << 4, BUTTON1 = 1 << 8;

check('shift tap', run([0, SHIFT, SHIFT, 0]), ['convert']);
check('ctrl tap', run([0, CONTROL, 0]), ['tool']);
check('alt tap', run([ALT, 0]), ['action']);
check('ignores numlock and buttons', run([NUMLOCK | BUTTON1, SHIFT | NUMLOCK | BUTTON1, NUMLOCK | BUTTON1]), ['convert']);
check('combination is not a tap', run([SHIFT, SHIFT | CONTROL, 0]), []);
check('key held at drag start does not count', run([SHIFT, 0], SHIFT), []);
check('but the next tap does', run([SHIFT, 0, CONTROL, 0], SHIFT), ['tool']);
check('two taps', run([SHIFT, 0, ALT, 0]), ['convert', 'action']);
check('switching keys without release is not a tap', run([SHIFT, CONTROL, 0]), []);
check('no keys, no taps', run([0, 0, BUTTON1]), []);

if (failures)
    imports.system.exit(1);
