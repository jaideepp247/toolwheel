// Modifier-tap detection during a drag. Pure logic, no GNOME imports, so it can be
// unit-tested with plain gjs (see tests/test_tap.js).
//
// A tap is: exactly one ring key goes down alone and comes back up with no other
// modifier joining in. Keys already held when the drag starts never count.

export const SHIFT = 1 << 0;   // Clutter.ModifierType.SHIFT_MASK
export const CONTROL = 1 << 2; // CONTROL_MASK
export const ALT = 1 << 3;     // MOD1_MASK
export const SUPER = 1 << 26;  // SUPER_MASK
export const META = 1 << 28;   // META_MASK

const KEYS = SHIFT | CONTROL | ALT | SUPER | META;

export const DEFAULT_RINGS = [
    [SHIFT, 'convert'],
    [CONTROL, 'tool'],
    [ALT, 'action'],
];

export class TapDetector {
    constructor(initialMods = 0, rings = DEFAULT_RINGS) {
        this._rings = rings;
        this._pending = null;
        // Something already held at drag start: wait until everything is released.
        this._dirty = (initialMods & KEYS) !== 0;
    }

    // Feed the current modifier mask; returns a ring name when a tap completes.
    feed(mods) {
        const keys = mods & KEYS;
        if (keys === 0) {
            const tapped = !this._dirty ? this._pending : null;
            this._pending = null;
            this._dirty = false;
            return tapped;
        }
        if (this._dirty)
            return null;
        const ring = this._rings.find(([mask]) => keys === mask);
        if (!ring)
            this._dirty = true; // a combination, or a key that maps to no ring
        else if (this._pending === null)
            this._pending = ring[1];
        else if (this._pending !== ring[1])
            this._dirty = true;
        return null;
    }
}
