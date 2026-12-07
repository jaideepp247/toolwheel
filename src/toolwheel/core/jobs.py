"""Asynchronous job runner on the GLib main loop (Gio.Subprocess). Uses GLib/Gio only,
no GTK, so the same code drives both the UI and the headless CLI.

Every job writes into a fresh hidden work dir next to its output, then moves the
results to their final, never-overwriting names. Failures leave nothing behind."""

from __future__ import annotations

import enum
import os
import shutil
import tempfile
import threading
from collections import deque
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, GObject  # noqa: E402

from .capabilities import Capabilities  # noqa: E402
from .config import Options  # noqa: E402
from .formats import kind_of, split_name, stem_of  # noqa: E402
from .naming import output_dir_for, output_name, unique_path  # noqa: E402
from .progress import is_progress_line, parse_ffmpeg_line  # noqa: E402
from .registry import Context, Operation, make_jobs_inputs  # noqa: E402


class State(enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Job(GObject.Object):
    __gsignals__ = {
        "progress": (GObject.SignalFlags.RUN_FIRST, None, (float,)),
        "finished": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, op: Operation, inputs: list[Path], caps: Capabilities, options: Options):
        super().__init__()
        self.op = op
        self.inputs = inputs
        self.caps = caps
        self.options = options
        self.state = State.PENDING
        self.fraction = -1.0  # < 0 means indeterminate
        self.outputs: list[Path] = []
        self.error = ""
        self.outdir = output_dir_for(inputs[0], options.output_dir)
        self._log: deque[str] = deque(maxlen=40)
        self._commands: list[list[str]] = []
        self._buffer = b""
        self._step = 0
        self._steps = 1
        self._duration = 0.0
        self._proc: Gio.Subprocess | None = None
        self._cancellable = Gio.Cancellable()
        self.workdir: Path | None = None

    # lifecycle -----------------------------------------------------------------

    def start(self) -> None:
        self.state = State.RUNNING
        try:
            self.workdir = self._make_workdir()
            ctx = Context(self.inputs, self.workdir, self.caps, self.options)
            if self.op.func:
                threading.Thread(target=self._run_func, args=(ctx,), daemon=True).start()
                return
            assert self.op.build is not None, f"{self.op.id} has neither build nor func"
            self._commands = [list(c) for c in self.op.build(ctx)]
        except Exception as exc:  # builder bugs or missing tools must not crash the UI
            self._fail(str(exc) or type(exc).__name__)
            return
        self._steps = max(1, len(self._commands))
        if self.op.progress == "ffmpeg" and self.caps.has("ffprobe"):
            self._probe_duration()
        else:
            self._run_next()

    def cancel(self) -> None:
        if self.state not in (State.PENDING, State.RUNNING):
            return
        self.state = State.CANCELLED
        self._cancellable.cancel()
        if self._proc:
            self._proc.force_exit()
        self._cleanup()
        self.emit("finished")

    def _make_workdir(self) -> Path:
        try:
            return Path(tempfile.mkdtemp(prefix=".toolwheel-", dir=self.outdir))
        except OSError:
            return Path(tempfile.mkdtemp(prefix="toolwheel-"))

    # in-process work -------------------------------------------------------------

    def _run_func(self, ctx: Context) -> None:
        try:
            self.op.func(ctx)
            error = ""
        except Exception as exc:
            error = str(exc) or type(exc).__name__
        GLib.idle_add(self._func_done, error, priority=GLib.PRIORITY_DEFAULT)

    def _func_done(self, error: str) -> bool:
        if self.state is State.RUNNING:
            if error:
                self._fail(error)
            else:
                self._collect()
        return GLib.SOURCE_REMOVE

    # external commands -------------------------------------------------------------

    def _probe_duration(self) -> None:
        argv = [*self.caps.tool("ffprobe"), "-v", "error", "-show_entries", "format=duration",
                "-of", "default=nw=1:nk=1", str(self.inputs[0])]
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error:
            self._run_next()
            return

        def done(p, res):
            try:
                _, out, _ = p.communicate_utf8_finish(res)
                self._duration = float((out or "").strip() or 0)
            except (GLib.Error, ValueError):
                self._duration = 0.0
            if self.state is State.RUNNING:
                self._run_next()

        proc.communicate_utf8_async(None, self._cancellable, done)

    def _run_next(self) -> None:
        if self.state is not State.RUNNING:
            return
        if self._step >= len(self._commands):
            self._collect()
            return
        argv = self._commands[self._step]
        launcher = Gio.SubprocessLauncher.new(
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_MERGE
        )
        launcher.set_cwd(str(self.workdir))
        launcher.setenv("LC_ALL", "C.UTF-8", True)
        try:
            self._proc = launcher.spawnv(argv)
        except GLib.Error as exc:
            self._fail(f"Could not start {argv[0]}: {exc.message}")
            return
        self._buffer = b""
        self._read_chunk(self._proc.get_stdout_pipe())

    def _read_chunk(self, stream: Gio.InputStream) -> None:
        stream.read_bytes_async(8192, GLib.PRIORITY_DEFAULT, self._cancellable, self._on_chunk)

    def _on_chunk(self, stream, res) -> None:
        try:
            data = stream.read_bytes_finish(res).get_data() or b""
        except GLib.Error:
            data = b""
        if not data:  # EOF: the process is exiting
            if self._buffer:
                self._handle_output(self._buffer.decode("utf-8", "replace"))
            if self._proc and self.state is State.RUNNING:
                self._proc.wait_async(self._cancellable, self._on_exit)
            return
        *lines, self._buffer = (self._buffer + data).split(b"\n")
        for line in lines:
            self._handle_output(line.decode("utf-8", "replace"))
        self._read_chunk(stream)

    def _handle_output(self, line: str) -> None:
        if self.op.progress == "ffmpeg" and is_progress_line(line):
            frac = parse_ffmpeg_line(line, self._duration)
            if frac is not None:
                self._set_fraction((self._step + frac) / self._steps)
            return
        if line.strip():
            self._log.append(line.rstrip())

    def _on_exit(self, proc: Gio.Subprocess, res) -> None:
        try:
            proc.wait_finish(res)
        except GLib.Error:
            return  # cancelled
        if self.state is not State.RUNNING:
            return
        if not proc.get_if_exited() or proc.get_exit_status() != 0:
            tail = "\n".join(list(self._log)[-8:])
            self._fail(tail or f"{os.path.basename(self._commands[self._step][0])} failed")
            return
        self._step += 1
        if self._steps > 1:
            self._set_fraction(self._step / self._steps)
        self._run_next()

    # results -----------------------------------------------------------------

    def _collect(self) -> None:
        try:
            self.outputs = collect_outputs(self.op, self.inputs, self.workdir, self.outdir)
        except Exception as exc:
            self._fail(f"Could not save the result: {exc}")
            return
        if not self.outputs:
            self._fail("\n".join(list(self._log)[-8:]) or "The converter produced no output")
            return
        self._cleanup()
        self.state = State.DONE
        self._set_fraction(1.0)
        self.emit("finished")

    def _fail(self, message: str) -> None:
        self.state = State.FAILED
        self.error = message.strip()
        self._cleanup()
        self.emit("finished")

    def _cleanup(self) -> None:
        if self.workdir and self.workdir.exists():
            shutil.rmtree(self.workdir, ignore_errors=True)

    def _set_fraction(self, value: float) -> None:
        self.fraction = value
        self.emit("progress", value)


def collect_outputs(op: Operation, inputs: list[Path], workdir: Path, outdir: Path) -> list[Path]:
    """Move results out of *workdir* to non-clashing names in *outdir*."""
    produced = sorted(p for p in workdir.iterdir() if not p.name.startswith("."))
    if not produced:
        return []
    stem = stem_of(inputs[0])
    if op.multi and len(inputs) > 1 and op.category.value == "convert":
        stem = inputs[0].parent.name or "Archive"
    single = produced[0] if len(produced) == 1 else None
    if single is not None and not (op.collect == "folder" and single.is_file()):
        if single.is_dir():
            dest = unique_path(outdir / output_name(stem, None, op.suffix))
        else:
            ext = op.output_ext or split_name(single.name)[1] or kind_of(inputs[0])
            dest = unique_path(outdir / output_name(stem, ext, op.suffix))
        shutil.move(str(single), dest)
        return [dest]
    label = op.suffix if op.collect == "folder" else (op.suffix or op.label)
    folder = unique_path(outdir / output_name(stem, None, label))
    folder.mkdir()
    for item in produced:
        shutil.move(str(item), folder / item.name)
    return [folder]


class JobQueue(GObject.Object):
    """Runs jobs with bounded parallelism; ``exclusive`` keys serialise e.g. LibreOffice."""

    __gsignals__ = {
        "progress": (GObject.SignalFlags.RUN_FIRST, None, (float,)),
        "finished": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, max_parallel: int | None = None):
        super().__init__()
        self.max_parallel = max_parallel or max(1, min(4, (os.cpu_count() or 2) // 2))
        self.jobs: list[Job] = []
        self._pending: deque[Job] = deque()
        self._running: list[Job] = []

    @property
    def busy(self) -> bool:
        return bool(self._pending or self._running)

    def submit(self, op: Operation, paths: list[Path], caps: Capabilities, options: Options) -> list[Job]:
        if not self.busy:
            self.jobs = []
        new = [Job(op, inputs, caps, options) for inputs in make_jobs_inputs(op, paths)]
        for job in new:
            job.connect("progress", lambda *_: self._emit_progress())
            job.connect("finished", self._on_job_finished)
            self.jobs.append(job)
            self._pending.append(job)
        self._pump()
        return new

    def cancel_all(self) -> None:
        for job in list(self._pending) + list(self._running):
            job.cancel()

    def _pump(self) -> None:
        busy_keys = {j.op.exclusive for j in self._running if j.op.exclusive}
        for job in list(self._pending):
            if len(self._running) >= self.max_parallel:
                break
            if job.state is State.CANCELLED:
                self._pending.remove(job)
                continue
            if job.op.exclusive and job.op.exclusive in busy_keys:
                continue
            self._pending.remove(job)
            self._running.append(job)
            if job.op.exclusive:
                busy_keys.add(job.op.exclusive)
            job.start()

    def _on_job_finished(self, job: Job) -> None:
        if job in self._running:
            self._running.remove(job)
        elif job in self._pending:
            self._pending.remove(job)
        self._emit_progress()
        if self.busy:
            GLib.idle_add(lambda: self._pump() or GLib.SOURCE_REMOVE)
        else:
            self.emit("finished")

    def overall(self) -> float:
        """Fraction done across all jobs; -1 while nothing reports a fraction yet."""
        if not self.jobs:
            return -1.0
        total, known = 0.0, False
        for job in self.jobs:
            if job.state in (State.DONE, State.FAILED, State.CANCELLED):
                total += 1.0
                known = True
            elif job.fraction >= 0:
                total += job.fraction
                known = True
        return total / len(self.jobs) if known else -1.0

    def _emit_progress(self) -> None:
        self.emit("progress", self.overall())

    @property
    def outputs(self) -> list[Path]:
        return [p for j in self.jobs for p in j.outputs]

    @property
    def failed(self) -> list[Job]:
        return [j for j in self.jobs if j.state is State.FAILED]
