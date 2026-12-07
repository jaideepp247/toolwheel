// Toolwheel Shell extension: while any file drag is in progress, tap Shift / Ctrl / Alt
// and the Toolwheel wheel pops up under the cursor, ready for the drop.
//
// Apps can't see drags in other apps or place their own windows on Wayland; the
// shell can, so this extension only detects the gesture and positions the window.
// Everything else (the wheel, conversions) lives in the Toolwheel app.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {TapDetector} from './tap.js';

const APP_ID = 'io.github.jaideepp247.Toolwheel';
const OBJECT_PATH = '/io/github/jaideepp247/Toolwheel';
const WHEEL_TITLE = 'Toolwheel Drag Wheel';
const POLL_MS = 40;
const HIDE_GRACE_MS = 350;
const DEBUG_FLAG = GLib.build_filenamev([GLib.get_user_config_dir(), 'toolwheel', 'debug']);
// TOOLWHEEL_DEBUG in the shell's environment, or `touch ~/.config/toolwheel/debug` at any time.
const debugging = () => GLib.getenv('TOOLWHEEL_DEBUG') !== null ||
    GLib.file_test(DEBUG_FLAG, GLib.FileTest.EXISTS);
const debug = msg => debugging() && console.log(`Toolwheel: ${msg}`);

export default class ToolwheelExtension extends Extension {
    enable() {
        this._dnd = global.backend.get_dnd();
        this._dndIds = [
            this._dnd.connect('dnd-enter', () => this._onDragBegin()),
            this._dnd.connect('dnd-position-change', (_dnd, x, y) => {
                this._x = x;
                this._y = y;
            }),
            this._dnd.connect('dnd-leave', () => this._onDragEnd()),
        ];
        this._windowCreatedId = global.display.connect('window-created',
            (_display, win) => this._onWindowCreated(win));
        this._pollId = 0;
        this._hideId = 0;
        this._timeouts = new Set(); // one-shot sources, all removed in disable()
        this._windows = new Set(); // windows we hold signal connections on
        this._summoned = false;
        this._target = null;
        this._x = this._y = 0;
    }

    disable() {
        for (const id of this._dndIds ?? [])
            this._dnd.disconnect(id);
        this._dndIds = null;
        this._dnd = null;
        if (this._windowCreatedId)
            global.display.disconnect(this._windowCreatedId);
        this._windowCreatedId = 0;
        this._stopPolling();
        if (this._hideId)
            GLib.source_remove(this._hideId);
        this._hideId = 0;
        for (const id of this._timeouts)
            GLib.source_remove(id);
        this._timeouts = null;
        for (const win of this._windows)
            win.disconnectObject(this);
        this._windows = null;
        this._target = null;
        this._pointer = null;
        this._launched = false;
    }

    // Run fn once after ms; tracked so disable() can cancel it.
    _later(ms, fn) {
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, ms, () => {
            this._timeouts.delete(id);
            fn();
            return GLib.SOURCE_REMOVE;
        });
        this._timeouts.add(id);
    }

    // drag lifecycle ---------------------------------------------------------------

    _onDragBegin() {
        if (this._hideId) {
            GLib.source_remove(this._hideId);
            this._hideId = 0;
        }
        const [x, y, mods] = global.get_pointer();
        debug(`drag begin at ${x},${y} mods=${mods}`);
        this._x = x;
        this._y = y;
        this._summoned = false;
        this._taps = new TapDetector(mods);
        this._ping(); // wake the app now so the wheel opens instantly on the tap
        this._stopPolling();
        this._pollId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_MS, () => {
            const [px, py, m] = global.get_pointer();
            const ring = this._taps.feed(m);
            if (ring)
                debug(`tap ${ring}`);
            if (ring)
                this._summon(ring, this._summoned ? this._target.x : px, this._summoned ? this._target.y : py);
            return GLib.SOURCE_CONTINUE;
        });
    }

    _onDragEnd() {
        debug('drag end');
        this._stopPolling();
        if (!this._summoned)
            return;
        this._summoned = false;
        // The drop onto the wheel also ends the drag; the app ignores "hide" while busy.
        this._hideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, HIDE_GRACE_MS, () => {
            this._hideId = 0;
            this._activate('hide', null);
            return GLib.SOURCE_REMOVE;
        });
    }

    _stopPolling() {
        if (this._pollId)
            GLib.source_remove(this._pollId);
        this._pollId = 0;
    }

    // talking to the app ------------------------------------------------------------

    _summon(ring, x, y) {
        this._summoned = true;
        this._target = {x, y};
        this._activate('summon', new GLib.Variant('(sdd)', [ring, x, y]));
    }

    _activate(action, param) {
        const params = param ? [param] : [];
        Gio.DBus.session.call(APP_ID, OBJECT_PATH, 'org.gtk.Actions', 'Activate',
            new GLib.Variant('(sava{sv})', [action, params, {}]),
            null, Gio.DBusCallFlags.NONE, 5000, null,
            (conn, res) => {
                try {
                    conn.call_finish(res);
                    debug(`${action} ok`);
                } catch (e) {
                    debug(`${action} failed: ${e.message}`);
                    if (!this._timeouts)
                        return; // disabled meanwhile
                    if (action === 'summon' && this._launch())
                        this._later(600, () => this._activate(action, param));
                    else
                        console.warn(`Toolwheel: ${action} failed: ${e.message}`);
                }
            });
    }

    _ping() {
        // D-Bus activation starts the app if its .service file is installed.
        Gio.DBus.session.call(APP_ID, OBJECT_PATH, 'org.freedesktop.DBus.Peer', 'Ping',
            null, null, Gio.DBusCallFlags.NONE, 3000, null,
            (conn, res) => {
                try {
                    conn.call_finish(res);
                } catch {
                    // not installed as a D-Bus service; _launch() covers it on summon
                }
            });
    }

    _launch() {
        if (this._launched)
            return false;
        this._launched = true;
        const candidates = [
            GLib.find_program_in_path('toolwheel'),
            GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'toolwheel']),
            '/snap/bin/toolwheel',
        ];
        const exe = candidates.find(p => p && GLib.file_test(p, GLib.FileTest.IS_EXECUTABLE));
        const argv = exe
            ? [exe, '--gapplication-service']
            : ['flatpak', 'run', APP_ID, '--gapplication-service'];
        try {
            GLib.spawn_async(null, argv, null, GLib.SpawnFlags.SEARCH_PATH, null);
            this._later(30000, () => {
                this._launched = false;
            });
            return true;
        } catch (e) {
            console.warn(`Toolwheel: could not start the app: ${e.message}`);
            return false;
        }
    }

    _nudgePointer() {
        if (!this._pointer) {
            const seat = Clutter.get_default_backend().get_default_seat();
            this._pointer = seat.create_virtual_device(Clutter.InputDeviceType.POINTER_DEVICE);
        }
        // Two separate events a frame apart: a there-and-back in one go can be coalesced.
        this._pointer.notify_relative_motion(GLib.get_monotonic_time(), 1, 0);
        this._later(20, () => this._pointer?.notify_relative_motion(GLib.get_monotonic_time(), -1, 0));
        debug('nudged pointer');
    }

    // placing the wheel ------------------------------------------------------------

    _onWindowCreated(win) {
        debug(`window-created title=${win.get_title()} class=${win.get_wm_class()} target=${!!this._target}`);
        if (!this._target)
            return;
        // The title arrives first; the app id can lag behind, so only reject a wrong one.
        const isWheel = () => win.get_title() === WHEEL_TITLE &&
            [win.get_wm_class(), win.get_gtk_application_id()].every(id => !id || id === APP_ID);
        let placed = false;
        const place = () => {
            if (placed || !this._target)
                return;
            if (!isWheel()) {
                debug(`not the wheel yet: title=${win.get_title()} class=${win.get_wm_class()} ` +
                    `app=${win.get_gtk_application_id()}`);
                return;
            }
            const rect = win.get_frame_rect();
            if (rect.width === 0 || rect.height === 0)
                return; // not sized yet; size-changed will call again
            const area = global.workspace_manager.get_active_workspace()
                .get_work_area_for_monitor(global.display.get_current_monitor());
            const x = Math.round(Math.min(Math.max(this._target.x - rect.width / 2, area.x),
                area.x + area.width - rect.width));
            const y = Math.round(Math.min(Math.max(this._target.y - rect.height / 2, area.y),
                area.y + area.height - rect.height));
            placed = true; // set first: move_frame re-enters via size-changed
            debug(`placing wheel ${rect.width}x${rect.height} at ${x},${y}`);
            win.move_frame(true, x, y);
            win.make_above();
            // A window that appears under a still pointer only learns about the drag on
            // the next motion; wiggle the pointer so the wheel fills in at once.
            for (const ms of [40, 120, 250, 450, 800])
                this._later(ms, () => this._nudgePointer());
        };
        this._windows.add(win);
        win.connectObject(
            'notify::title', place,
            'notify::wm-class', place,
            'size-changed', place,
            'shown', place,
            'unmanaged', () => {
                win.disconnectObject(this);
                this._windows?.delete(win);
            },
            this);
        for (const ms of [30, 120, 300, 700, 1500, 3000])
            this._later(ms, place);
    }
}
